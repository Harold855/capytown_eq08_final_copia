"""Supervisor de estación PROVISIONAL (sin MQTT): valida solicitudes del carrito y llama a la estrategia; corta ante bandera roja, broker caído o tiempo máximo."""
import logging  # registro de eventos del supervisor
import math
from concurrent.futures import ThreadPoolExecutor  # ejecuta cambiar() en un hilo para poder vigilar el tiempo
from dataclasses import dataclass  # ConfigSupervisor inmutable

from app_equipo.geometria import PoseDock  # pose (dx, dy, dth) en m y grados

log = logging.getLogger(__name__)

# Estados que publica la estación en estacion/<n>/estado.
LIBRE, ESPERANDO, CAMBIANDO, LISTA, OFFLINE = "LIBRE", "ESPERANDO", "CAMBIANDO", "LISTA", "OFFLINE"
# Fases de la tanda en las que los equipos de Race Control pueden pedir pit.
FASES_CON_TURNO = ("calentamiento", "carrera")
# Tras 3 s sin broker se congela el brazo (reglamento).
SIN_BROKER_S = 3.


@dataclass(frozen=True)
# Parámetros: estación, equipo aceptado en laboratorio, tolerancias (4 cm, 6°) y tiempo máximo del cambio.
class ConfigSupervisor:
    estacion: int
    equipo_por_defecto: int | None = None     # laboratorio: equipo aceptado si Race Control aún no publica turno
    tol_pos_m: float = .04
    tol_ang_deg: float = 6.
    t_max_cambio_s: float = 10.               # tiempo máximo de la maniobra (el pit completo es de 10 s)
    t_lista_s: float = 1.
    periodo_latido_s: float = 1.


# Máquina de estados LIBRE -> ESPERANDO -> CAMBIANDO -> LISTA; recibe mensajes y devuelve publicaciones.
class SupervisorEstacion:
    # detener: función que envía stop() al brazo; ejecutor: hilo (o falso en pruebas).
    def __init__(self, cfg, estrategia, detener, ejecutor=None):
        """`estrategia`: objeto con `cambiar(pose, pieza_trae)` e `interrumpir()`; `detener`: callable sin argumentos."""
        self.cfg, self.estrategia, self.detener = cfg, estrategia, detener
        self.ejecutor = ejecutor or ThreadPoolExecutor(max_workers=1)
        self.estado, self.fase, self.equipos = LIBRE, "pendiente", []
        self.turno_estacion, self._turno_visto = None, False
        self.roja, self.congelado, self._sin_broker_desde = False, False, None
        self._tarea, self._equipo, self._t_inicio, self._t_lista, self._t_latido = None, None, 0., 0., -1e9
        self._salida = []

    # ------------------------------------------------------------- tópicos
    @property
    # Prefijo de tópicos: granprix/estacion/<n>.
    def base(self):
        return f"granprix/estacion/{self.cfg.estacion}"

    # Tópicos que debe leer esta estación.
    def suscripciones(self):
        return ["granprix/carrera/#", f"{self.base}/#"]

    def ultima_voluntad(self):
        """Mensaje que el broker publica si este cliente cae."""
        return f"{self.base}/estado", {"v": 1, "ts": 0, "estado": OFFLINE}

    # ------------------------------------------------------------- turno
    # Quién puede pedir pit: el turno de la estación, la tanda en curso o el equipo de laboratorio.
    def equipo_con_turno(self):
        if self._turno_visto:
            return self.turno_estacion
        if self.fase in FASES_CON_TURNO and self.equipos:
            return list(self.equipos)
        return self.cfg.equipo_por_defecto

    # ¿Puede este equipo pedir pit ahora?
    def _tiene_turno(self, equipo):
        turno = self.equipo_con_turno()
        return equipo in turno if isinstance(turno, list) else turno is not None and equipo == turno

    # ------------------------------------------------------------- entrada
    # Entrada de mensajes MQTT ya decodificados (estado de carrera, bandera, turno, solicitud).
    def recibir(self, t, topico, msg):
        if topico == "granprix/carrera/estado":
            self.fase = str(msg.get("fase", self.fase))
            self.equipos = [int(e) for e in msg.get("equipos", []) if isinstance(e, (int, float))]
            self._bandera(t, self.fase == "roja")
        elif topico == "granprix/carrera/bandera":
            self._bandera(t, msg.get("bandera") == "roja")
        elif topico == f"{self.base}/turno":
            self._turno_visto = True
            equipo = msg.get("equipo")
            self.turno_estacion = int(equipo) if isinstance(equipo, (int, float)) else None
        elif topico == f"{self.base}/solicitud":
            self._solicitud(t, msg)

    def enlace(self, t, conectado):
        """El corredor MQTT avisa de que el broker se cayó o volvió."""
        if conectado:
            self._sin_broker_desde = None
            self.congelado = self.roja
        elif self._sin_broker_desde is None:
            self._sin_broker_desde = t

    # Interrumpe la estrategia y ordena detener(); nunca suelta el torque.
    def _cortar(self, motivo):
        log.warning("E%d: %s: corto la maniobra y ordeno detener()", self.cfg.estacion, motivo)
        self.congelado = True
        self.estrategia.interrumpir()
        self.detener()

    # Bandera roja corta la maniobra; la verde levanta el bloqueo si hay broker.
    def _bandera(self, t, roja):
        if roja and not self.roja:
            self._cortar("bandera roja")
        elif not roja and self.roja:
            self.congelado = self._sin_broker_desde is not None
        self.roja = roja

    # Publica resultado ok=false con el motivo (el carrito reintenta, hasta 2 veces).
    def _rechazar(self, t, equipo, motivo):
        log.info("E%d: solicitud rechazada (equipo %s): %s", self.cfg.estacion, equipo, motivo)
        self._publicar("resultado", {"v": 1, "ts": round(t, 3), "equipo": equipo, "ok": False, "motivo": motivo})

    # Valida y lanza cambiar(): formato, dock, turno, bandera, estado ESPERANDO y pose dentro de tolerancia.
    def _solicitud(self, t, msg):
        equipo = msg.get("equipo")
        try:
            p = msg["pose"]
            pose = PoseDock(float(p["dx"]), float(p["dy"]), float(p["dth"]))
            equipo = int(equipo)
            if not all(math.isfinite(v) for v in (pose.dx, pose.dy, pose.dth)):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            return self._rechazar(t, equipo, "solicitud mal formada")
        if msg.get("dock") not in (None, self.cfg.estacion):
            return self._rechazar(t, equipo, "dock no coincide con la estación")
        if not self._tiene_turno(equipo):
            return self._rechazar(t, equipo, "el equipo no tiene el turno")
        if self.roja or self.congelado:
            return self._rechazar(t, equipo, "bandera roja" if self.roja else "brazo congelado")
        if self.estado != ESPERANDO:
            return self._rechazar(t, equipo, f"estación en {self.estado}")
        if math.hypot(pose.dx, pose.dy) > self.cfg.tol_pos_m or abs(pose.dth) > self.cfg.tol_ang_deg:
            return self._rechazar(t, equipo, "pose fuera de tolerancia")
        self._equipo, self._t_inicio = equipo, t
        self._tarea = self.ejecutor.submit(self.estrategia.cambiar, pose, msg.get("pieza_trae"))
        self._cambiar(t, CAMBIANDO)

    # ------------------------------------------------------------- reloj del supervisor
    # Se llama a ~10 Hz: vigila tiempos, actualiza estado y devuelve lo que hay que publicar.
    def paso(self, t):
        """Llamar a ~10 Hz con la hora actual. Devuelve las publicaciones pendientes."""
        if self._sin_broker_desde is not None and t - self._sin_broker_desde > SIN_BROKER_S and not self.congelado:
            self._cortar("sin broker")
        if self.estado == CAMBIANDO:
            self._vigilar(t)
        elif self.estado == LISTA and t - self._t_lista >= self.cfg.t_lista_s:
            self._cambiar(t, self._reposo())
        elif self.estado in (LIBRE, ESPERANDO) and self._reposo() != self.estado:
            self._cambiar(t, self._reposo())
        if t - self._t_latido >= self.cfg.periodo_latido_s:
            self._publicar_estado(t)
        salida, self._salida = self._salida, []
        return salida

    # ESPERANDO si hay turno y no hay bloqueo; si no, LIBRE.
    def _reposo(self):
        return ESPERANDO if self.equipo_con_turno() not in (None, []) and not (self.roja or self.congelado) else LIBRE

    # Recoge el resultado de la estrategia, o corta si supera el tiempo máximo o hay bloqueo.
    def _vigilar(self, t):
        if self._tarea.done():
            try:
                r = self._tarea.result()
                ok, pieza, t_cambio, motivo = r.ok, r.pieza_dejo, r.t_cambio, r.error
            except Exception as e:      # un error de la estrategia no tumba al supervisor
                log.exception("error en la estrategia")
                self.detener()
                ok, pieza, t_cambio, motivo = False, None, round(t - self._t_inicio, 2), f"{type(e).__name__}: {e}"
            self._terminar(t, ok, pieza, t_cambio, motivo)
        elif t - self._t_inicio > self.cfg.t_max_cambio_s:
            self._cortar("la maniobra superó el tiempo máximo")
            self._terminar(t, False, None, round(t - self._t_inicio, 2), "tiempo máximo del cambio")
        elif self.congelado:           # bandera roja o broker perdido durante la maniobra
            self._terminar(t, False, None, round(t - self._t_inicio, 2), "maniobra interrumpida")

    # Publica el resultado (ok, pieza_dejo, t_cambio, motivo) y pasa a LISTA.
    def _terminar(self, t, ok, pieza, t_cambio, motivo):
        msg = {"v": 1, "ts": round(t, 3), "equipo": self._equipo, "ok": bool(ok), "pieza_dejo": pieza,
               "t_cambio": None if t_cambio is None else round(t_cambio, 3)}
        if motivo:
            msg["motivo"] = motivo
        self._publicar("resultado", msg)
        self._tarea, self._t_lista = None, t
        self._cambiar(t, LISTA)

    # ------------------------------------------------------------- publicar
    def _cambiar(self, t, estado):
        if estado != self.estado:
            log.info("E%d: %s → %s", self.cfg.estacion, self.estado, estado)
            self.estado = estado
            self._publicar_estado(t)

    # Estado retenido (QoS 1) que sirve también de latido.
    def _publicar_estado(self, t):
        self._t_latido = t
        self._salida.append((f"{self.base}/estado", {"v": 1, "ts": round(t, 3), "estado": self.estado}, 1, True))

    # Encola (tópico, mensaje, qos, retenido) para el corredor MQTT.
    def _publicar(self, canal, msg):
        self._salida.append((f"{self.base}/{canal}", msg, 1, False))
