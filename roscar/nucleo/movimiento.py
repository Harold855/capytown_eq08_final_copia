"""Ejecutor giro–recta para la plantilla ROS. No abre nodos ni publica por sí solo."""
from dataclasses import dataclass
from math import copysign, radians
from time import monotonic, sleep

from app_equipo.geometria import finitos


@dataclass(frozen=True)
class Sintonizacion:
    velocidad_m_s: float
    giro_rad_s: float
    periodo_s: float
    ceros_parada: int = 3

    def __post_init__(self):
        valores = self.velocidad_m_s, self.giro_rad_s, self.periodo_s
        if (not finitos(*valores) or min(valores) <= 0
                or type(self.ceros_parada) is not int or self.ceros_parada < 2):
            raise ValueError("Falta sintonización del ROSCar 1")


@dataclass(frozen=True)
class Limites:
    """Velocidades máximas del ROSCar 1 que nunca se superan, ni siquiera por un mando erróneo."""
    lineal_max_m_s: float
    angular_max_rad_s: float

    def __post_init__(self):
        if not finitos(self.lineal_max_m_s, self.angular_max_rad_s) or min(self.lineal_max_m_s, self.angular_max_rad_s) <= 0:
            raise ValueError("Falta fijar los límites de velocidad del ROSCar 1")

    def validar(self, s):
        if s.velocidad_m_s > self.lineal_max_m_s or s.giro_rad_s > self.angular_max_rad_s:
            raise ValueError("La sintonización supera los límites de velocidad")


class Ejecutor:
    """La salida inyectada escribe exclusivamente a la entrada de equipo del mux."""
    def __init__(self, publicar, autorizado, sintonizacion, topico, entrada_mux_equipo,
                 reloj=monotonic, esperar=sleep, limites=None):
        if (not isinstance(topico, str) or not topico.startswith("/")
                or topico != entrada_mux_equipo or topico.rstrip("/") == "/cmd_vel"
                or topico.endswith("/") or "//" in topico):
            raise ValueError("Seleccionar la entrada resuelta y verificada del equipo en twist_mux")
        self.publicar, self.autorizado = publicar, autorizado
        self.s, self.reloj, self.esperar = sintonizacion, reloj, esperar
        self.topico = topico
        self.limites = limites
        if limites is not None:
            limites.validar(sintonizacion)
        self.ultimo_freno = None

    def _enviar(self, lineal, angular):
        lim = self.limites
        if lim is not None and (abs(lineal) > lim.lineal_max_m_s * (1 + 1e-9)
                                or abs(angular) > lim.angular_max_rad_s * (1 + 1e-9)):
            raise ValueError("Mando por encima del límite de velocidad")
        self.publicar(self.topico, lineal, angular)

    def detener(self):
        self.ultimo_freno = None
        for n in range(self.s.ceros_parada):
            if n:
                self.esperar(self.s.periodo_s)
            instante = self.reloj()
            try:
                self.publicar(self.topico, 0., 0.)
            except Exception as error:
                ultimo_error = error
            else:
                if self.ultimo_freno is None:
                    self.ultimo_freno = instante
        if self.ultimo_freno is None:
            raise RuntimeError("Fallaron todos los envíos de parada al mux") from ultimo_error

    def pasos(self, giro, distancia, giro_final=0.):
        if not finitos(giro, distancia, giro_final):
            raise ValueError("Orden de movimiento inválida")
        for cantidad, rapidez, angular in ((radians(giro), self.s.giro_rad_s, True),
                                          (distancia, self.s.velocidad_m_s, False),
                                          (radians(giro_final), self.s.giro_rad_s, True)):
            if cantidad == 0:
                continue
            velocidad = copysign(rapidez, cantidad)
            yield (0., velocidad) if angular else (velocidad, 0.), abs(cantidad) / rapidez

    def pulsos(self, giro, distancia, giro_final=0.):
        """Iterar hasta finalizar o cerrar para frenar. Ceder control tras cada mando."""
        try:
            for velocidades, duracion in self.pasos(giro, distancia, giro_final):
                fin = self.reloj() + duracion
                while self.reloj() < fin:
                    if self.autorizado() is not True:
                        raise RuntimeError("Movimiento inhibido")
                    self._enviar(*velocidades)
                    yield
                    pendiente = fin - self.reloj()
                    if pendiente > 0:
                        self.esperar(min(self.s.periodo_s, pendiente))
        finally:
            self.detener()
