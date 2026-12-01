"""Submáquina del pit: acople, espera, intercambio, confirmación y salida."""
from app_equipo.estrategia import INTERCAMBIOS
from .tipos import FalloDeCarrera, SolicitudNoEnviada


FASES_PIT = ("acoplar", "esperar", "intercambiar", "confirmar", "salir")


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
                tope = self.c.fases_s.get(estado)
                if tope is not None and tiempos[estado] > tope:
                    self.fila.setdefault("excesos_s", {})[estado] = tiempos[estado] - tope
                    self.c.evento("fase_excedida", estado_pit=estado, vuelta=self.vuelta,
                                  estacion=self.estacion, exceso_s=tiempos[estado] - tope)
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
        if envio >= self.freno + c.pit_s - c.reserva_s.get(estacion, 0.):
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
        fila.update(salida=salida_real, duracion_s=duracion, en_10s=duracion <= c.pit_s,
                    completo=reset, etapa="en marcha" if reset else "en marcha sin reset")
        return "movimiento_observado"
