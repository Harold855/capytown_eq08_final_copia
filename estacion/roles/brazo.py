"""Brazo de la estación: el real (pymycobot) y uno simulado con cubos, para probar sin hardware."""
import threading
import time


class Abortado(Exception):
    """Se cortó el movimiento (bandera roja o parada pedida)."""


class NoLlego(Exception):
    """El brazo no confirmó la llegada a la pose dentro del plazo."""


class BrazoReal:
    """pymycobot: send_angles, is_moving, set_gripper_value. Cada movimiento espera la confirmación."""

    def __init__(self, puerto="/dev/ttyUSB0", baudios=1_000_000, abortar=None, clase="MyCobot"):
        import pymycobot  # solo en la Jetson
        self.mc = getattr(pymycobot, clase)(puerto, baudios)
        self.abortar = abortar or threading.Event()

    def _leer(self, f, n=None, intentos=5):
        for _ in range(intentos):
            v = f()
            if isinstance(v, (list, tuple)) and (n is None or len(v) == n):
                return [float(x) for x in v]
            time.sleep(0.05)
        return None

    def angulos(self):
        return self._leer(self.mc.get_angles, 6)

    def _quieto(self, f, plazo, minimo=0.15):
        """Espera a que f() (is_moving) dé falso dos veces seguidas. Falso si vence el plazo."""
        t0 = time.monotonic()
        time.sleep(minimo)
        quietas = 0
        while time.monotonic() - t0 < plazo:
            if self.abortar.is_set():
                raise Abortado("parada pedida")
            quietas = quietas + 1 if not f() else 0
            if quietas >= 2:
                return True
            time.sleep(0.02)
        return False

    def ir(self, angulos, vel, plazo=10.0):
        if self.abortar.is_set():
            raise Abortado("parada pedida")
        self.mc.send_angles(list(angulos), int(vel))
        if not self._quieto(self.mc.is_moving, plazo):
            raise NoLlego(f"sin confirmar llegada a {list(angulos)}")

    def pinza(self, valor, vel, esperar=True, plazo=4.0):
        self.mc.set_gripper_value(int(valor), int(vel))
        if esperar:
            self._quieto(self.mc.is_gripper_moving, plazo, minimo=0.2)

    def pinza_valor(self):
        v = self.mc.get_gripper_value()
        return None if v in (None, -1) else float(v)

    def parar(self):
        try:
            self.mc.stop()
        except Exception:  # noqa: BLE001 - parar no debe lanzar
            pass


class BrazoSimulado:
    """Mundo de cubos: lugares con una pieza o vacíos. Cerrar sobre una pose de contacto con cubo lo agarra.
    Abrir sobre una pose de contacto vacía lo suelta. Cualquier otra cosa lo deja caer."""

    def __init__(self, datos, mundo=None, t_mov=0.0, abortar=None, dormir=time.sleep):
        self.datos, self.t_mov, self.dormir = datos, t_mov, dormir
        self.abortar = abortar or threading.Event()
        self.lugares = {}  # pose de contacto -> nombre del lugar
        for nombre, lugar in self._contactos(datos):
            self.lugares[tuple(lugar["pose"])] = nombre
        self.mundo = mundo if mundo is not None else {n: None for n in self.lugares.values()}
        self.actual = list(datos["reposo"])
        self.sostiene = None
        self.cerrada = False
        self.caidos = []
        self.registro = []  # (accion, argumento) de todo lo que se mandó

    @staticmethod
    def _contactos(d):
        yield "cuna", d["cuna"]
        for i, l in enumerate(d.get("almacen") or []):
            yield f"almacen{i + 1}", l
        for i, l in enumerate(d.get("recepcion") or []):
            yield f"recepcion{i + 1}", l

    def sincronizar_cuna(self, pieza):
        """En simulación contra un carro real, la cuna tiene lo que el carro dice que trae."""
        self.mundo["cuna"] = pieza

    def angulos(self):
        return list(self.actual)

    def ir(self, angulos, vel, plazo=10.0):
        if self.abortar.is_set():
            raise Abortado("parada pedida")
        self.registro.append(("ir", list(angulos)))
        self.dormir(self.t_mov)
        self.actual = [float(x) for x in angulos]

    def pinza(self, valor, vel, esperar=True, plazo=4.0):
        p = self.datos["pinza"]
        self.registro.append(("pinza", valor))
        cerrando = valor <= (p["abrir"] + p["cerrar"]) / 2
        lugar = self.lugares.get(tuple(self.actual))
        if cerrando and not self.cerrada:
            if lugar and self.mundo.get(lugar) is not None and self.sostiene is None:
                self.sostiene, self.mundo[lugar] = self.mundo[lugar], None
        elif not cerrando and self.cerrada and self.sostiene is not None:
            if lugar and self.mundo.get(lugar) is None:
                self.mundo[lugar], self.sostiene = self.sostiene, None
            else:
                self.caidos.append(self.sostiene)
                self.sostiene = None
        self.cerrada = cerrando

    def pinza_valor(self):
        p = self.datos["pinza"]
        if not self.cerrada:
            return float(p["abrir"])
        return float(p["con_pieza"] if self.sostiene else p["vacia"])

    def parar(self):
        pass
