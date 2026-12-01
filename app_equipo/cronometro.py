"""Cronómetro con vueltas y puerto que mide cada operación del brazo."""
from contextlib import contextmanager
from time import monotonic

from .puerto import aceptados


class Cronometro:
    """Mide en el reloj inyectado. `vuelta` registra el tiempo desde la vuelta anterior y el acumulado."""
    def __init__(self, reloj=monotonic):
        self.reloj = reloj
        self.vueltas = []
        self._inicio = self._ultima = None

    def iniciar(self):
        self._inicio = self._ultima = self.reloj()
        self.vueltas = []

    def vuelta(self, nombre):
        if self._inicio is None:
            raise RuntimeError("Cronómetro sin iniciar")
        ahora = self.reloj()
        self.vueltas.append({"nombre": nombre, "duracion_s": ahora - self._ultima, "acumulado_s": ahora - self._inicio})
        self._ultima = ahora
        return self.vueltas[-1]["duracion_s"]

    @property
    def total_s(self):
        return 0. if self._inicio is None else self._ultima - self._inicio

    @contextmanager
    def medir(self, nombre):
        """Mide un bloque: se registra aunque el bloque lance una excepción."""
        if self._inicio is None:
            self.iniciar()
        self._ultima = self.reloj()
        try:
            yield
        finally:
            self.vuelta(nombre)

    def tabla(self, plazo_s=None):
        """Filas legibles; con `plazo_s` añade el margen restante en cada vuelta."""
        filas = []
        for v in self.vueltas:
            fila = dict(v)
            if plazo_s is not None:
                fila["margen_s"] = plazo_s - v["acumulado_s"]
            filas.append(fila)
        return filas


class PuertoCronometrado:
    """Envuelve un puerto y cronometra validar_recorrido, mover, abrir y cerrar sin cambiar su comportamiento."""
    def __init__(self, puerto, cronometro):
        self.puerto, self.cronometro = puerto, cronometro
        self.cronometro.iniciar()

    def _llamar(self, nombre, etiqueta, *args, **opciones):
        funcion = getattr(self.puerto, nombre)
        with self.cronometro.medir(etiqueta):
            return funcion(*args, **aceptados(funcion, **opciones))

    def validar_recorrido(self, puntos, **opciones):
        return self._llamar("validar_recorrido", "validar", puntos, **opciones)

    def mover(self, punto, **opciones):
        return self._llamar("mover", "mover", punto, **opciones)

    def abrir(self, **opciones):
        return self._llamar("abrir", "abrir", **opciones)

    def cerrar(self, **opciones):
        return self._llamar("cerrar", "cerrar", **opciones)

    def __getattr__(self, nombre):
        return getattr(self.puerto, nombre)
