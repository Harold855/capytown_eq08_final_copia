"""Mensajes del carrito para Race Control (evento, vuelta, telemetría) con la forma del contrato oficial."""
from time import monotonic, time

from app_equipo.geometria import finitos

TIPOS_INTERVENCION = ("fisica", "web", "teleoperacion", "software")


def topico(equipo, canal):
    return f"granprix/eq{equipo:02d}/{canal}"


class Comunicador:
    """Traduce los eventos de la carrera a mensajes y los entrega a `publicar(canal, carga)`.

    La hora de los mensajes es la del reloj de pared (la que compara Race Control);
    los eventos de la carrera usan el reloj monotónico y se convierten con un desfase fijo.
    """
    def __init__(self, equipo, publicar, pared=time, reloj=monotonic):
        if type(equipo) is not int or equipo <= 0:
            raise ValueError("Número de equipo inválido")
        self.equipo, self._entregar, self.reloj = equipo, publicar, reloj
        self.fallos = []  # (canal, error): un fallo del puente no detiene la carrera
        self._desfase = pared() - reloj()
        self._inicio, self._recorrido = {}, {}

    def publicar(self, canal, carga):
        try:
            self._entregar(canal, carga)
        except Exception as error:
            self.fallos.append((canal, str(error)))

    def pared(self, instante=None):
        return (self.reloj() if instante is None else instante) + self._desfase

    def _base(self, instante=None):
        return {"v": 1, "ts": self.pared(instante), "equipo": self.equipo}

    def evento(self, tipo, instante=None, **extra):
        self.publicar("evento", {**self._base(instante), "tipo": tipo, **extra})

    def intervencion(self, subtipo, declarada=True):
        if subtipo not in TIPOS_INTERVENCION:
            raise ValueError(f"Subtipo de intervención desconocido: {subtipo}")
        self.evento("intervencion", subtipo=subtipo, declarada=declarada)

    def telemetria(self, pose, bateria=None, velocidad=None):
        if not finitos(*pose.values()) or any(v is not None and not finitos(v) for v in (bateria, velocidad)):
            raise ValueError("Telemetría con valores no finitos")
        carga = {**self._base(), "pose": pose}
        if bateria is not None:
            carga["bateria"] = bateria
        if velocidad is not None:
            carga["velocidad"] = velocidad
        self.publicar("telemetria", carga)

    def escuchar(self, e):
        """Sumidero de los eventos de Carrera (se usa como registro o dentro de uno)."""
        if e.get("evento") != "pit_registrado":
            return
        pit = e["pit"]
        n, vuelta = pit["estacion"], pit["vuelta"]
        for _ in range(pit["reintentos"] + pit["rechazos_previos"]):
            self.evento("reintento", e["instante"], estacion=n)
        self.evento("pit_ok", e["instante"], estacion=n)
        if n == 1:
            self._inicio[vuelta] = self.pared(pit["freno"])
        self._recorrido.setdefault(vuelta, []).append(n)
        if n == 4 and vuelta in self._inicio:
            self.publicar("vuelta", {**self._base(pit["salida"]), "numero": vuelta,
                                     "t_inicio": self._inicio[vuelta], "t_fin": self.pared(pit["salida"]),
                                     "estaciones": self._recorrido[vuelta]})


def combinar(*sumideros):
    """Un solo callback de registro que alimenta a todos."""
    def registro(evento):
        for s in sumideros:
            s(evento)
    return registro
