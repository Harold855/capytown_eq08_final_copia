"""Marcos planos, metros y grados. El TCP mantiene la inclinación enseñada."""
from dataclasses import dataclass
from math import cos, hypot, isfinite, radians, sin

TOLERANCIA_M = 0.04
TOLERANCIA_DEG = 6.


def finitos(*valores):
    return all(type(v) in (int, float) and isfinite(v) for v in valores)


def angulo(grados):
    return (grados + 180) % 360 - 180


def rotar(x, y, grados):
    a = radians(grados)
    return x * cos(a) - y * sin(a), x * sin(a) + y * cos(a)


@dataclass(frozen=True)
class PoseDock:
    dx: float
    dy: float
    dth: float

    def en_tolerancia(self, distancia_m=TOLERANCIA_M, angulo_deg=TOLERANCIA_DEG):
        return (finitos(self.dx, self.dy, self.dth)
                and hypot(self.dx, self.dy) <= distancia_m and abs(self.dth) <= angulo_deg)


@dataclass(frozen=True)
class Punto:
    x: float
    y: float
    z: float
    yaw: float

    def __post_init__(self):
        if not finitos(self.x, self.y, self.z, self.yaw):
            raise ValueError("Punto sin medir o no finito")

    def elevado(self, z):
        return Punto(self.x, self.y, z, self.yaw)


@dataclass(frozen=True)
class Mesa:
    # Origen ideal del carro en la base del brazo, y cuna en el marco del carro.
    dock_en_base: Punto
    cuna_en_carro: Punto
    reposo: Punto
    z_transito: float
    entregas: tuple
    recepciones: tuple

    def __post_init__(self):
        if not finitos(self.z_transito) or self.reposo.z != self.z_transito:
            raise ValueError("Enseñar el reposo en el plano de tránsito")

    def cuna(self, pose):
        dock, cuna = self.dock_en_base, self.cuna_en_carro
        cx, cy = rotar(cuna.x, cuna.y, pose.dth)
        bx, by = rotar(cx + pose.dx, cy + pose.dy, dock.yaw)
        return Punto(dock.x + bx, dock.y + by, dock.z + cuna.z,
                     angulo(dock.yaw + pose.dth + cuna.yaw))


def cargar_mesa(datos, estacion):
    """Construye una mesa solo después de enseñar las cuatro ranuras de cada rol."""
    if estacion not in (1, 2, 3, 4):
        raise ValueError("Estación fuera de E1–E4")
    def punto(valor):
        if not isinstance(valor, (list, tuple)) or len(valor) != 4:
            raise ValueError("Falta una pose [x_m, y_m, z_m, yaw_deg]")
        return Punto(*valor)
    def bandeja(clave, cantidad):
        filas = datos[clave]
        if not isinstance(filas, list) or len(filas) != cantidad:
            raise ValueError(f"Completar {cantidad} posiciones en {clave}")
        puntos = tuple(map(punto, filas))
        if len({(p.x, p.y) for p in puntos}) != cantidad:
            raise ValueError("Las ranuras deben ser distintas")
        return puntos
    return Mesa(punto(datos["dock_en_base"]), punto(datos["cuna_en_carro"]),
                punto(datos["reposo"]), datos["z_transito"],
                bandeja("entregas", 4 if estacion < 4 else 0),
                bandeja("recepciones", 4 if estacion > 1 else 0))
