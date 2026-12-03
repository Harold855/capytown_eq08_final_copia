"""Brazo de bajo nivel simulado con tiempo virtual: movimiento gradual, pinza con pieza y fallos inyectables."""
import math
from math import hypot


class BrazoSimulado:
    def __init__(self, reloj, velocidad_mm_s=100., pinza_con_pieza=30., pinza_vacia=0., hay_pieza=True):
        self.reloj, self.v = reloj, velocidad_mm_s
        self.coords = [0., 0., 150., -180., 0., 0.]
        self._origen, self._destino, self._t0, self._dur = list(self.coords), list(self.coords), 0., 0.
        self.pinza, self._pinza_destino, self._tp = 100., 100., -10.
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


class McFalso:
    """Objeto con los nombres de pymycobot sobre un BrazoSimulado: -1 cuando no hay lectura."""
    def __init__(self, sim, con_limites=True, faltan=()):
        self.sim, self._faltan = sim, set(faltan)
        if con_limites:
            self.limites = [(-168., 168.), (-135., 135.), (-150., 150.), (-145., 145.), (-165., 165.), (-180., 180.)]
            self.get_joint_min_angle = lambda i: self.limites[i - 1][0]
            self.get_joint_max_angle = lambda i: self.limites[i - 1][1]

    def __getattr__(self, nombre):
        tabla = {
            "get_coords": lambda: self.sim.leer_coords() or -1, "get_angles": lambda: self.sim.leer_angulos() or -1,
            "send_coords": lambda c, v, m: self.sim.enviar_coords(c, v), "send_angles": lambda a, v: None,
            "is_moving": lambda: -1 if self.sim.en_movimiento() is None else int(self.sim.en_movimiento()),
            "stop": self.sim.detener,
            "get_gripper_value": lambda: -1 if self.sim.leer_pinza() is None else int(self.sim.leer_pinza()),
            "set_gripper_value": lambda v, s: self.sim.enviar_pinza(v, s),
            "is_gripper_moving": lambda: -1 if self.sim.pinza_en_movimiento() is None else int(self.sim.pinza_en_movimiento()),
            "release_all_servos": lambda: None, "focus_all_servos": lambda: None}
        if nombre in tabla and nombre not in self._faltan:
            return tabla[nombre]
        raise AttributeError(nombre)


class McPinzaReal(McFalso):
    """McFalso con lo que usan los scripts de laboratorio: servos, close y lectura con retardo de puerto."""
    def __init__(self, sim, retardo_s=.037, **kw):
        super().__init__(sim, **kw)
        self.retardo, self.cerrado = retardo_s, False

    def __getattr__(self, nombre):
        if nombre == "is_all_servo_enable":
            return lambda: 1
        if nombre == "close":
            return lambda: setattr(self, "cerrado", True)
        if nombre == "send_angle":
            return lambda j, a, v: self.sim.enviar_angulo(j, a, v)
        base = super().__getattr__(nombre)
        if nombre.startswith(("get_", "is_")):
            def leer(*a):
                self.sim.reloj.paso(self.retardo)
                return base(*a)
            return leer
        return base


class McArticular:
    """Brazo con nombres de pymycobot movido por send_angle: velocidad en °/s = 3 × velocidad, zona muerta fija
    (se queda corto) y latencia de puerto en cada lectura. Las coordenadas son una función simple de los ángulos."""
    def __init__(self, reloj, q=(0., 0., 0., 0., 0., 0.), zona_muerta=.8, latencia=.037, pinza=100.):
        self.reloj, self.q, self.zm, self.lat, self.pinza = reloj, list(q), zona_muerta, latencia, pinza
        self._mov = None   # (joint, desde, hasta, t0, duración)
        self.paradas, self.ordenes, self.cerrado, self.otro_se_mueve = 0, [], False, False

    def _estado(self):
        if self._mov is None:
            return
        j, desde, hasta, t0, d = self._mov
        f = min(1., (self.reloj() - t0) / d) if d > 0 else 1.
        self.q[j] = desde + (hasta - desde) * f
        if self.otro_se_mueve:
            self.q[(j + 1) % 6] += .5
        if f >= 1.:
            self._mov = None

    def _leer(self, v):
        self.reloj.paso(self.lat)
        self._estado()
        return v() if callable(v) else v

    def send_angle(self, joint, angulo, velocidad):
        self._estado()
        self.ordenes.append((joint, angulo, velocidad))
        j, desde = joint - 1, self.q[joint - 1]
        delta = angulo - desde
        hasta = angulo - math.copysign(min(self.zm, abs(delta)), delta)
        self._mov = (j, desde, hasta, self.reloj(), abs(hasta - desde) / (3. * velocidad))

    def get_angles(self):
        return self._leer(lambda: [round(v, 2) for v in self.q])

    def get_coords(self):
        return self._leer(lambda: [round(100 * math.cos(math.radians(self.q[0])), 1), round(100 * math.sin(math.radians(self.q[0])), 1),
                                   300., -180., 0., round(self.q[5], 2)])

    def is_moving(self):
        return self._leer(lambda: int(self._mov is not None))

    def is_gripper_moving(self):
        return self._leer(0)

    def get_gripper_value(self):
        return self._leer(self.pinza)

    def is_all_servo_enable(self):
        return self._leer(1)

    def stop(self):
        self._estado()
        self._mov = None
        self.paradas += 1

    def close(self):
        self.cerrado = True
