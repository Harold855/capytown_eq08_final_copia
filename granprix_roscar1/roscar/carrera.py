"""Una tanda. Los tiempos son confirmaciones en un mismo reloj monotónico local."""
from dataclasses import dataclass
from enum import Enum, auto
from math import hypot
from time import monotonic, sleep
from typing import Protocol

from app_equipo.estrategia import INTERCAMBIOS
from app_equipo.geometria import PoseDock, TOLERANCIA_DEG, TOLERANCIA_M, finitos
from .navegacion import Ajuste, Escalas, Marco, Tramo, corregir


@dataclass(frozen=True)
class Lectura:
    estacion: int
    instante: float
    pose: PoseDock


@dataclass(frozen=True)
class Respuesta:
    estacion: int
    equipo: int
    instante: float  # recepción local, posterior al envío de esta solicitud
    ok: bool
    pieza_dejo: str | None
    rechazo_previo_verificado: bool = False


class PuertoCarro(Protocol):
    def autorizado(self) -> bool: ...
    def detener(self) -> None: ...
    def confirmar_freno(self) -> float: ...
    def leer_tag(self, estacion: int, posterior_a: float) -> Lectura: ...
    def ajustar(self, orden: Ajuste) -> None: ...
    def estado_estacion(self, estacion: int) -> str | None: ...
    def intercambiar(self, estacion: int, pose: PoseDock, trae: str | None) -> Respuesta: ...
    def reset_confirmado(self, pose_mapa: Marco) -> bool | None: ...
    def iniciar_tramo(self, tramo: Tramo) -> float: ...
    def esperar_llegada_y_frenar(self, estacion: int) -> float: ...


class FalloDeCarrera(RuntimeError):
    pass


class SolicitudNoEnviada(FalloDeCarrera):
    """El puerto confirma que no publicó la solicitud."""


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
                 reserva_s=None, esperar=sleep, registro=None):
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
        self.reserva_s = {int(n): v for n, v in (reserva_s or {}).items()}
        if any(n not in docks or not finitos(v) or not 0 <= v < 10 for n, v in self.reserva_s.items()):
            raise ValueError("Reserva por estación fuera del presupuesto de pit")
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
                     fila["freno"] + 10 - self.reserva_s.get(estacion, 0.))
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


class Pit:
    """Submáquina de Fase.PIT. Cada acción produce el evento que habilita la siguiente."""
    TRANSICIONES = {
        "acoplar": {"acople_validado": "esperar"},
        "esperar": {"ventana_lista": "intercambiar"},
        "intercambiar": {"rechazo_previo": "esperar", "envio_inhibido": "esperar",
                         "intercambio_confirmado": "confirmar"},
        "confirmar": {"pose_confirmada": "salir"},
        "salir": {"movimiento_observado": None},
    }

    def __init__(self, carrera, vuelta, estacion, siguiente, freno, anterior):
        self.c, self.vuelta, self.estacion = carrera, vuelta, estacion
        self.siguiente, self.freno, self.anterior = siguiente, freno, anterior
        self.fila = dict(vuelta=vuelta, estacion=estacion, freno=freno, correcciones=0, reintentos=0,
                         solicitudes=0, rechazos_previos=0, espera_estacion_s=0.,
                         mediciones_s=0., completo=False, etapa="medición inicial", fases_s={})

    def ejecutar(self):
        estado = "acoplar"
        while estado is not None:
            inicio = self.c.reloj()
            try:
                evento = getattr(self, estado)()
            finally:
                tiempos = self.fila["fases_s"]
                tiempos[estado] = tiempos.get(estado, 0.) + (self.c.reloj() - inicio)
            self.c.evento(evento, estado_pit=estado, vuelta=self.vuelta, estacion=self.estacion)
            estado = self.TRANSICIONES[estado][evento]
        self.c.evento("pit_registrado", pit=self.fila)
        return self.tramo

    def acoplar(self):
        c, fila, estacion = self.c, self.fila, self.estacion
        entrada, _ = INTERCAMBIOS[estacion]
        if c.pieza != entrada:
            raise FalloDeCarrera("Inventario del carro incompatible")
        pose = c.medir_en_pit(estacion, self.freno, fila)
        fila["antes"] = pose
        self.llegada = c.docks[estacion].aplicar(pose)
        self.pose = c.acoplar(estacion, pose, fila, c.objetivo_m, c.objetivo_deg)
        if estacion == 1 and self.vuelta > 1:
            c.cerrar_vuelta(self.vuelta - 1)
        return "acople_validado"

    def esperar(self):
        self.pose = self.c.pose_lista_para_solicitar(self.estacion, self.pose, self.fila)
        return "ventana_lista"

    def intercambiar(self):
        c, fila, estacion = self.c, self.fila, self.estacion
        c.permiso()
        fila["etapa"] = "intercambio solicitado"
        envio = c.reloj()
        if envio >= self.freno + 10 - c.reserva_s.get(estacion, 0.):
            raise FalloDeCarrera("Presupuesto insuficiente para iniciar el intercambio")
        entrada, salida = INTERCAMBIOS[estacion]
        fila["solicitudes"] += 1
        try:
            respuesta = c.puerto.intercambiar(estacion, self.pose, entrada)
        except SolicitudNoEnviada:
            fila["solicitudes"] -= 1
            # La carrera puede cambiar el estado entre la observación y la publicación.
            c.esperar(.05)
            self.refrescar_pose(envio)
            return "envio_inhibido"
        c.marca(respuesta.instante, envio, True)
        if respuesta.estacion == estacion and respuesta.equipo == c.equipo:
            if (respuesta.ok is False and respuesta.pieza_dejo is None
                    and respuesta.rechazo_previo_verificado is True
                    and fila["estado_al_pedir"] == "ESPERANDO"):
                fila["rechazos_previos"] += 1
                if fila["rechazos_previos"] > 2:
                    raise FalloDeCarrera("Se agotaron los dos reintentos de intercambio")
                self.refrescar_pose(respuesta.instante)
                return "rechazo_previo"
            if respuesta.ok is True and respuesta.pieza_dejo == salida:
                c.pieza, self.respuesta = salida, respuesta
                return "intercambio_confirmado"
        raise FalloDeCarrera("Intercambio sin confirmar. Reconciliar las piezas")

    def refrescar_pose(self, desde):
        c = self.c
        pose = c.medir_en_pit(self.estacion, desde, self.fila)
        self.pose = c.acoplar(self.estacion, pose, self.fila, c.objetivo_m, c.objetivo_deg)

    def confirmar(self):
        c, fila, estacion = self.c, self.fila, self.estacion
        fila["etapa"] = "intercambio confirmado"
        despues = c.medir_en_pit(estacion, self.respuesta.instante, fila)
        fila["despues"] = despues
        if not despues.en_tolerancia():
            raise FalloDeCarrera("El carro se desplazó durante el intercambio")
        self.origen = c.docks[estacion].aplicar(despues)
        c.permiso()
        inicio_reset = c.reloj()
        try:
            reset = c.puerto.reset_confirmado(self.origen) is True
            detalle = None if reset else "Servicio no disponible o reset no confirmado"
        except TimeoutError:
            reset, detalle = False, "Plazo de confirmación del reset vencido"
        finally:
            fila["reset_s"] = c.reloj() - inicio_reset
        fila.update(reset_confirmado=reset, detalle_reset=detalle,
                    etapa="reset confirmado" if reset else "salida relativa desde AprilTag")
        return "pose_confirmada"

    def salir(self):
        c, fila = self.c, self.fila
        reset = fila["reset_confirmado"]
        if self.anterior is not None:
            c.escalas = c.escalas.observar(self.anterior, self.llegada)
        fila["cd"], fila["ca"] = c.escalas.cd, c.escalas.ca
        self.tramo = c.escalas.hacia(self.origen, c.docks[self.siguiente])
        c.permiso()
        orden = c.reloj()
        salida_real = c.marca(c.puerto.iniciar_tramo(self.tramo), orden)
        duracion = salida_real - self.freno
        fila.update(salida=salida_real, duracion_s=duracion, en_10s=duracion <= 10,
                    completo=reset, etapa="en marcha" if reset else "en marcha sin reset")
        return "movimiento_observado"
