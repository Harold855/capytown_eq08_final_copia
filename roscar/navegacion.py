"""Geometría en planta y órdenes de giro–recta en metros y grados."""
from dataclasses import dataclass
from math import atan2, degrees, hypot

from app_equipo.geometria import PoseDock, TOLERANCIA_M, angulo, finitos, rotar


@dataclass(frozen=True)
class Marco:
    x: float
    y: float
    rumbo: float

    def __post_init__(self):
        if not finitos(self.x, self.y, self.rumbo):
            raise ValueError("Marco sin medir")

    def aplicar(self, pose):
        x, y = rotar(pose.dx, pose.dy, self.rumbo)
        return Marco(self.x + x, self.y + y, angulo(self.rumbo + pose.dth))


@dataclass(frozen=True)
class Tramo:
    origen: Marco
    giro_deg: float
    distancia_m: float


@dataclass(frozen=True)
class Escalas:
    cd: float
    ca: float
    alpha: float
    paso_max: float

    def __post_init__(self):
        if (not finitos(self.cd, self.ca, self.alpha, self.paso_max)
                or min(self.cd, self.ca, self.paso_max) <= 0 or not 0 < self.alpha <= 1):
            raise ValueError("Revisar escalas y parámetros de actualización")

    def hacia(self, origen, destino):
        dx, dy = destino.x - origen.x, destino.y - origen.y
        distancia = hypot(dx, dy)
        if distancia == 0:
            raise ValueError("Los docks del sector coinciden")
        giro = angulo(degrees(atan2(dy, dx)) - origen.rumbo)
        return Tramo(origen, giro / self.ca, distancia / self.cd)

    def observar(self, tramo, llegada):
        def actualizar(anterior, medido, orden, minimo):
            if abs(orden) < minimo or medido / orden <= 0:
                return anterior
            cambio = self.alpha * (medido / orden - anterior)
            return anterior + max(-self.paso_max, min(self.paso_max, cambio))
        origen = tramo.origen
        distancia = hypot(llegada.x - origen.x, llegada.y - origen.y)
        giro = angulo(llegada.rumbo - origen.rumbo)
        return Escalas(actualizar(self.cd, distancia, tramo.distancia_m, 0.02),
                       actualizar(self.ca, giro, tramo.giro_deg, 2.0),
                       self.alpha, self.paso_max)


@dataclass(frozen=True)
class Ajuste:
    giro_inicial_deg: float
    recta_m: float
    giro_final_deg: float


def corregir(pose: PoseDock, escalas, ganancia, objetivo_m=TOLERANCIA_M):
    """Base diferencial. Escoge avance o retroceso para reducir el giro inicial."""
    if not finitos(ganancia) or not 0 < ganancia <= 1:
        raise ValueError("Ganancia de acople inválida")
    distancia = hypot(pose.dx, pose.dy)
    giro = desplazamiento = 0.
    if distancia > objetivo_m:
        direccion = angulo(degrees(atan2(-pose.dy, -pose.dx)) - pose.dth)
        sentido = 1 if abs(direccion) <= 90 else -1
        giro = direccion if sentido == 1 else angulo(direccion + 180)
        desplazamiento = sentido * ganancia * distancia
    final = angulo(-ganancia * pose.dth - giro)
    return Ajuste(giro / escalas.ca, desplazamiento / escalas.cd, final / escalas.ca)
