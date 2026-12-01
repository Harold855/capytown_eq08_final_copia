"""Brazo de bajo nivel simulado con tiempo virtual: movimiento gradual, pinza con pieza y fallos inyectables."""
from math import hypot


class BrazoSimulado:
    def __init__(self, reloj, velocidad_mm_s=100., pinza_con_pieza=30., pinza_vacia=0., hay_pieza=True):
        self.reloj, self.v = reloj, velocidad_mm_s
        self.coords = [0., 0., 150., -180., 0., 0.]
        self._origen, self._destino, self._t0, self._dur = list(self.coords), list(self.coords), 0., 0.
        self.pinza, self._pinza_destino, self._tp = 100., 100., 0.
        self.pinza_con_pieza, self.pinza_vacia, self.hay_pieza = pinza_con_pieza, pinza_vacia, hay_pieza
        self.atascado = False          # el brazo no avanza
        self.sin_lectura = False       # las lecturas devuelven None
        self.detenciones, self.comandos = 0, []

    def _avance(self):
        if self._dur <= 0 or self.atascado:
            return 1. if self._dur <= 0 else min(1., 0.)
        return min(1., (self.reloj() - self._t0) / self._dur)

    def enviar_coords(self, coords, velocidad):
        self.coords = self._posicion()
        self._origen, self._destino, self._t0 = list(self.coords), list(coords), self.reloj()
        d = hypot(*(coords[i] - self._origen[i] for i in range(3)))
        self._dur = d / self.v + (0.2 if d == 0 else 0.)
        self.comandos.append(("coords", list(coords)))

    def _posicion(self):
        f = self._avance() if not self.atascado else 0.
        return [o + (d - o) * f for o, d in zip(self._origen, self._destino)]

    def leer_coords(self):
        return None if self.sin_lectura else self._posicion()

    def leer_angulos(self):
        return None if self.sin_lectura else [c / 10 for c in self._posicion()]

    def en_movimiento(self):
        if self.sin_lectura:
            return None
        return self.atascado or self.reloj() - self._t0 < self._dur

    def enviar_pinza(self, valor, velocidad):
        self._pinza_origen = self.leer_pinza() if not self.sin_lectura else self.pinza
        destino = valor
        if valor < self.pinza and self.hay_pieza:
            destino = max(valor, self.pinza_con_pieza)   # la pieza frena el cierre
        self._pinza_destino, self._tp = destino, self.reloj()
        self.comandos.append(("pinza", valor))

    def pinza_en_movimiento(self):
        return None if self.sin_lectura else self.reloj() - self._tp < 1.0

    def leer_pinza(self):
        if self.sin_lectura:
            return None
        f = min(1., (self.reloj() - self._tp) / 1.0)
        base = getattr(self, "_pinza_origen", self.pinza)
        self.pinza = base + (self._pinza_destino - base) * f if f < 1 else self._pinza_destino
        return self.pinza

    def detener(self):
        self.detenciones += 1
        self._destino = self._posicion()
        self._origen, self._dur = list(self._destino), 0.
