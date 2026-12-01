"""Una tanda. Los tiempos son confirmaciones en un mismo reloj monotónico local."""
from enum import Enum, auto
from math import hypot
from time import monotonic, sleep

from app_equipo.geometria import TOLERANCIA_DEG, TOLERANCIA_M, finitos
from .navegacion import Escalas, corregir
from .pit import FASES_PIT, Pit
from .tipos import FalloDeCarrera, PuertoCarro


class Fase(Enum):
    ESPERA = auto()
    PIT = auto()
    NAVEGANDO = auto()
    META = auto()
    FIN = auto()
    FALLA = auto()


class Carrera:
    TRANSICIONES = {
        (Fase.ESPERA, "freno_confirmado"): Fase.PIT,
        (Fase.PIT, "salida_confirmada"): Fase.NAVEGANDO,
        (Fase.NAVEGANDO, "freno_confirmado"): Fase.PIT,
        (Fase.NAVEGANDO, "freno_en_meta"): Fase.META,
        (Fase.META, "tanda_finalizada"): Fase.FIN,
    }

    def __init__(self, puerto: PuertoCarro, equipo, docks, escalas: Escalas,
                 ganancia, edad_tag_s, captura_m, captura_deg, giro_acople_max_deg, reloj=monotonic,
                 *, objetivo_m=.035, objetivo_deg=5., max_correcciones=3,
                 espera_estacion_s=3., espera_sin_estado_s=.25, permitir_sin_estado=False,
                 reserva_s=None, esperar=sleep, registro=None, pit_s=10., presupuesto_fases_s=None):
        if (type(equipo) is not int or equipo <= 0 or set(docks) != {1, 2, 3, 4}
                or not finitos(ganancia, edad_tag_s, captura_m, captura_deg, giro_acople_max_deg)
                or not 0 < ganancia <= 1 or edad_tag_s <= 0
                or captura_m < TOLERANCIA_M or not TOLERANCIA_DEG <= captura_deg <= 180
                or not 0 < giro_acople_max_deg <= 180
                or not finitos(objetivo_m, objetivo_deg, espera_estacion_s, espera_sin_estado_s)
                or not 0 < objetivo_m < TOLERANCIA_M or not 0 < objetivo_deg < TOLERANCIA_DEG
                or not 0 <= espera_sin_estado_s <= espera_estacion_s or espera_estacion_s <= 0
                or type(permitir_sin_estado) is not bool or type(max_correcciones) is not int
                or not 1 <= max_correcciones <= 3):
            raise ValueError("Completar identidad, cuatro marcos y parámetros de visión/acople")
        self.puerto, self.equipo, self.docks = puerto, equipo, dict(docks)
        self.escalas, self.ganancia, self.edad, self.reloj = escalas, ganancia, edad_tag_s, reloj
        self.pits, self.cierres = [], []
        self.iniciada = False
        self.captura_m, self.captura_deg = captura_m, captura_deg
        self.giro_acople_max_deg = giro_acople_max_deg
        self.objetivo_m, self.objetivo_deg = objetivo_m, objetivo_deg
        self.max_correcciones = max_correcciones
        self.espera_estacion_s, self.esperar = espera_estacion_s, esperar
        self.espera_sin_estado_s, self.permitir_sin_estado = espera_sin_estado_s, permitir_sin_estado
        self.pit_s = pit_s
        self.reserva_s = {int(n): v for n, v in (reserva_s or {}).items()}
        if not finitos(pit_s) or pit_s <= 0 or any(
                n not in docks or not finitos(v) or not 0 <= v < pit_s for n, v in self.reserva_s.items()):
            raise ValueError("Reserva por estación fuera del presupuesto de pit")
        # Tope por fase; las fases sin medir (null) no se vigilan.
        self.fases_s = {k: v for k, v in (presupuesto_fases_s or {}).items() if v is not None}
        if (not set(self.fases_s) <= set(FASES_PIT) or not finitos(*self.fases_s.values())
                or any(v <= 0 for v in self.fases_s.values()) or sum(self.fases_s.values()) > pit_s):
            raise ValueError("Los topes por fase deben ser positivos y sumar a lo sumo el presupuesto del pit")
        self.registro, self.fase = registro, Fase.ESPERA
        self.pieza = None

    def evento(self, nombre, **datos):
        if self.registro is not None:
            self.registro(dict(evento=nombre, instante=self.reloj(), **datos))

    def despachar(self, evento, **datos):
        self.fase = (Fase.FALLA if evento == "tanda_en_falla"
                     else self.TRANSICIONES[self.fase, evento])
        self.evento(evento, fase=self.fase.name, **datos)

    def permiso(self):
        if self.puerto.autorizado() is not True:
            raise FalloDeCarrera("Falta permiso vigente de carrera, bandera, turno o enlace")

    def marca(self, valor, desde, posterior=False):
        if (not finitos(valor) or valor > self.reloj() or valor < desde
                or (posterior and valor == desde)):
            raise FalloDeCarrera("Confirmación ausente, anterior o fuera del reloj local")
        return valor

    def medir(self, estacion, desde):
        self.permiso()
        lectura = self.puerto.leer_tag(estacion, desde)
        self.permiso()
        self.marca(lectura.instante, desde, posterior=True)
        p = lectura.pose
        if (lectura.estacion != estacion or self.reloj() - lectura.instante > self.edad
                or not finitos(p.dx, p.dy, p.dth)):
            raise FalloDeCarrera("Observación caducada, inválida o de otro dock")
        return p

    def ejecutar(self, vueltas=4):
        if self.iniciada or type(vueltas) is not int or not 1 <= vueltas <= 4:
            raise ValueError("Usar una instancia nueva con inventario reconciliado por tanda")
        self.iniciada = True
        anterior = None
        vuelta, estacion = 1, 1
        try:
            self.permiso()
            inicio = self.reloj()
            freno = self.marca(self.puerto.confirmar_freno(), inicio)
            self.despachar("freno_confirmado", vuelta=vuelta, estacion=estacion)
            while self.fase in (Fase.PIT, Fase.NAVEGANDO):
                if self.fase is Fase.PIT:
                    siguiente = estacion % 4 + 1
                    anterior = self.pit(vuelta, estacion, siguiente, freno, anterior)
                    salida = self.pits[-1]["salida"]
                    self.despachar("salida_confirmada", vuelta=vuelta, estacion=estacion)
                else:
                    self.permiso()
                    freno = self.marca(self.puerto.esperar_llegada_y_frenar(siguiente), salida, True)
                    estacion = siguiente
                    if estacion == 1:
                        if vuelta == vueltas:
                            self.despachar("freno_en_meta")
                            continue
                        vuelta += 1
                    self.despachar("freno_confirmado", vuelta=vuelta, estacion=estacion)
            llegada = self.medir(1, freno)
            self.acoplar(1, llegada, {"correcciones": 0, "reintentos": 0},
                         TOLERANCIA_M, TOLERANCIA_DEG)
            self.cerrar_vuelta(vueltas)
            self.despachar("tanda_finalizada")
            return self.pits
        except Exception as fallo:
            self.despachar("tanda_en_falla", error=str(fallo), vuelta=vuelta, estacion=estacion)
            raise
        finally:
            self.puerto.detener()

    def cerrar_vuelta(self, vuelta):
        self.cierres.append((vuelta, self.reloj()))
        self.evento("retorno_confirmado", vuelta=vuelta, estacion=1)

    def acoplar(self, estacion, pose, fila, objetivo_m, objetivo_deg):
        while not pose.en_tolerancia(objetivo_m, objetivo_deg):
            if hypot(pose.dx, pose.dy) > self.captura_m or abs(pose.dth) > self.captura_deg:
                raise FalloDeCarrera("Fuera de la zona de captura enseñada")
            if fila["correcciones"] == self.max_correcciones:
                raise FalloDeCarrera("Acople agotado")
            if "freno" in fila and self.reloj() >= fila["freno"] + self.pit_s:
                raise FalloDeCarrera("Presupuesto del pit agotado durante el acople")
            self.permiso()
            orden = corregir(pose, self.escalas, self.ganancia, objetivo_m)
            if max(abs(orden.giro_inicial_deg), abs(orden.giro_final_deg)) > self.giro_acople_max_deg:
                raise FalloDeCarrera("El ajuste exige un giro mayor al validado en la mesa")
            fila["correcciones"] += 1
            fila["reintentos"] = fila["correcciones"] - 1
            self.puerto.ajustar(orden)
            pose = self.medir_en_pit(estacion, self.reloj(), fila)
        return pose

    def pose_lista_para_solicitar(self, estacion, pose, fila):
        inicio = self.reloj()
        limite = min(inicio + self.espera_estacion_s,
                     fila["freno"] + self.pit_s - self.reserva_s.get(estacion, 0.))
        fila["etapa"] = "esperando estación"
        refrescar = False
        hubo_estado = False
        while True:
            self.permiso()
            estado = self.puerto.estado_estacion(estacion)
            ahora = self.reloj()
            hubo_estado |= estado is not None
            if ahora >= limite:
                raise FalloDeCarrera(f"E{estacion} no quedó en ESPERANDO dentro del presupuesto")
            sin_estado = (estado is None and not hubo_estado and self.permitir_sin_estado
                          and fila["solicitudes"] == 0 and ahora - inicio >= self.espera_sin_estado_s)
            if estado == "ESPERANDO" or sin_estado:
                if not refrescar:
                    fila["estado_al_pedir"] = estado
                    return pose
                pose = self.medir_en_pit(estacion, ahora, fila)
                pose = self.acoplar(estacion, pose, fila, self.objetivo_m, self.objetivo_deg)
                refrescar = False
                continue
            self.esperar(min(.05, limite - ahora))
            fila["espera_estacion_s"] += self.reloj() - ahora
            refrescar = True

    def medir_en_pit(self, estacion, desde, fila):
        inicio = self.reloj()
        try:
            return self.medir(estacion, desde)
        finally:
            if "mediciones_s" in fila:
                fila["mediciones_s"] += self.reloj() - inicio

    def pit(self, vuelta, estacion, siguiente, freno, anterior):
        pit = Pit(self, vuelta, estacion, siguiente, freno, anterior)
        self.pits.append(pit.fila)
        try:
            return pit.ejecutar()
        except Exception as fallo:
            pit.fila.update(error=str(fallo), en_10s=None, tiempo_hasta_fallo_s=self.reloj() - freno)
            self.evento("pit_en_falla", pit=pit.fila)
            raise
