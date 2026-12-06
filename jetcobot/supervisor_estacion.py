"""Supervisor de estación PROVISIONAL para laboratorio: une el contrato MQTT del curso con `app_equipo`.

El supervisor oficial es del curso y en el repositorio del curso figura como «Pendiente» (`vendor/granprix/estacion/README.md`);
cuando lo publiquen, el equipo solo entrega `app_equipo/` y este módulo deja de usarse. Mientras tanto sirve para probar de punta
a punta el carrito con la estrategia del brazo (docs/arquitectura/02-jetcobot-estacion.md):

  carrito ──solicitud──► validar turno, dock, bandera, estado y pose (≤ 4 cm y 6°) ──► estrategia.cambiar(pose, pieza_trae)
          ◄──resultado── (ok, pieza_dejo, t_cambio, motivo)

No importa MQTT ni ROS: recibe mensajes ya decodificados y devuelve lo que hay que publicar `(tópico, mensaje, qos, retenido)`.
Seguridad: bandera roja, broker perdido más de 3 s o un cambio que supera el tiempo máximo cortan la maniobra
(`estrategia.interrumpir()`) y ordenan `detener()`. **Nunca suelta el torque**: no hay recuperación validada. `detener()` no
certifica la parada ni detiene la pinza; el paro físico manda. Un cambio cortado deja a la estrategia en «requiere revisión»:
las solicitudes siguientes se rechazan hasta reconciliar cuna, pinza y bandejas."""
import logging
import math
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from app_equipo.geometria import PoseDock

log = logging.getLogger(__name__)

LIBRE, ESPERANDO, CAMBIANDO, LISTA, OFFLINE = "LIBRE", "ESPERANDO", "CAMBIANDO", "LISTA", "OFFLINE"
FASES_CON_TURNO = ("calentamiento", "carrera")
SIN_BROKER_S = 3.


@dataclass(frozen=True)
class ConfigSupervisor:
    estacion: int
    equipo_por_defecto: int | None = None     # laboratorio: equipo aceptado si Race Control aún no publica turno
    tol_pos_m: float = .04
    tol_ang_deg: float = 6.
    t_max_cambio_s: float = 10.               # tiempo máximo de la maniobra (el pit completo es de 10 s)
    t_lista_s: float = 1.
    periodo_latido_s: float = 1.


class SupervisorEstacion:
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
    def base(self):
        return f"granprix/estacion/{self.cfg.estacion}"

    def suscripciones(self):
        return ["granprix/carrera/#", f"{self.base}/#"]

    def ultima_voluntad(self):
        """Mensaje que el broker publica si este cliente cae."""
        return f"{self.base}/estado", {"v": 1, "ts": 0, "estado": OFFLINE}

    # ------------------------------------------------------------- turno
    def equipo_con_turno(self):
        if self._turno_visto:
            return self.turno_estacion
        if self.fase in FASES_CON_TURNO and self.equipos:
            return list(self.equipos)
        return self.cfg.equipo_por_defecto

    def _tiene_turno(self, equipo):
        turno = self.equipo_con_turno()
        return equipo in turno if isinstance(turno, list) else turno is not None and equipo == turno

    # ------------------------------------------------------------- entrada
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

    def _cortar(self, motivo):
        log.warning("E%d: %s: corto la maniobra y ordeno detener()", self.cfg.estacion, motivo)
        self.congelado = True
        self.estrategia.interrumpir()
        self.detener()

    def _bandera(self, t, roja):
        if roja and not self.roja:
            self._cortar("bandera roja")
        elif not roja and self.roja:
            self.congelado = self._sin_broker_desde is not None
        self.roja = roja

    def _rechazar(self, t, equipo, motivo):
        log.info("E%d: solicitud rechazada (equipo %s): %s", self.cfg.estacion, equipo, motivo)
        self._publicar("resultado", {"v": 1, "ts": round(t, 3), "equipo": equipo, "ok": False, "motivo": motivo})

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

    def _reposo(self):
        return ESPERANDO if self.equipo_con_turno() not in (None, []) and not (self.roja or self.congelado) else LIBRE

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

    def _publicar_estado(self, t):
        self._t_latido = t
        self._salida.append((f"{self.base}/estado", {"v": 1, "ts": round(t, 3), "estado": self.estado}, 1, True))

    def _publicar(self, canal, msg):
        self._salida.append((f"{self.base}/{canal}", msg, 1, False))
