"""Grabación de la tanda: un video MP4 por vuelta y un rosbag2 de toda la tanda."""
import json
from pathlib import Path
import signal
import subprocess
from threading import Lock
from time import monotonic

import cv2


class GrabadorVideo:
    """Escribe videos/lapNN.mp4 con la vuelta y el tiempo superpuestos, a `fps` constantes."""
    def __init__(self, carpeta, fps=15., reloj=monotonic):
        if not fps > 0:
            raise ValueError("fps debe ser positivo")
        self.carpeta, self.fps, self.reloj = Path(carpeta) / "videos", fps, reloj
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self._candado, self._escritor, self.vuelta = Lock(), None, None
        self._inicio = self._ultimo = None
        self.cuadros = {}
        self.fallos = []

    def nueva_vuelta(self, n):
        with self._candado:
            self._cerrar()
            self.vuelta, self._inicio, self._ultimo = n, self.reloj(), None
            self.cuadros.setdefault(n, 0)

    def cuadro(self, imagen, t=None):
        """Imagen BGR. Descarta cuadros para no pasar de `fps` y abre el archivo con el primero."""
        t = self.reloj() if t is None else t
        with self._candado:
            if self.vuelta is None or (self._ultimo is not None and t - self._ultimo < 1. / self.fps - 1e-6):
                return
            if self._escritor is None:
                alto, ancho = imagen.shape[:2]
                ruta = self.carpeta / f"lap{self.vuelta:02d}.mp4"
                self._escritor = cv2.VideoWriter(str(ruta), cv2.VideoWriter_fourcc(*"mp4v"), self.fps, (ancho, alto))
                if not self._escritor.isOpened():
                    self._escritor = None
                    self.fallos.append(f"no se pudo abrir {ruta}")
                    return
            self._ultimo = t
            texto = f"Vuelta {self.vuelta}  t={t - self._inicio:7.2f} s"
            marco = imagen.copy()
            cv2.putText(marco, texto, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, .8, (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(marco, texto, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, .8, (255, 255, 255), 2, cv2.LINE_AA)
            self._escritor.write(marco)
            self.cuadros[self.vuelta] += 1

    def _cerrar(self):
        if self._escritor is not None:
            self._escritor.release()
            self._escritor = None

    def cerrar(self):
        with self._candado:
            self._cerrar()
            self.vuelta = None

    def escuchar(self, evento):
        """Sumidero de eventos: cada llegada a E1 abre una vuelta; el fin de la tanda cierra el archivo."""
        nombre = evento.get("evento")
        if nombre == "freno_confirmado" and evento.get("estacion") == 1:
            self.nueva_vuelta(evento["vuelta"])
        elif nombre in ("tanda_finalizada", "tanda_en_falla"):
            self.cerrar()


class GrabadorBag:
    """`ros2 bag record` de toda la tanda en <carpeta>/bags/tanda; se detiene con SIGINT para cerrar metadata.yaml."""
    def __init__(self, carpeta, topicos, opcionales=(), comando=("ros2",), listar=None):
        self.destino = Path(carpeta) / "bags" / "tanda"
        self.topicos, self.opcionales, self.comando = list(topicos), list(opcionales), list(comando)
        self.listar = listar or self._listar_ros
        self.proceso, self.faltan, self.grabados = None, [], []

    def _listar_ros(self):
        salida = subprocess.run([*self.comando, "topic", "list"], capture_output=True, text=True, timeout=10).stdout
        return set(salida.split())

    def iniciar(self):
        """Devuelve los tópicos requeridos que no existen (se graban igual: aparecen al publicarse)."""
        existentes = self.listar()
        self.faltan = [t for t in self.topicos if t not in existentes]
        self.grabados = self.topicos + [t for t in self.opcionales if t in existentes]
        self.destino.parent.mkdir(parents=True, exist_ok=True)
        self.proceso = subprocess.Popen([*self.comando, "bag", "record", "-o", str(self.destino), *self.grabados],
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return self.faltan

    def detener(self, espera_s=10.):
        if self.proceso is None or self.proceso.poll() is not None:
            return self.proceso is not None and self.proceso.returncode in (0, -signal.SIGINT)
        self.proceso.send_signal(signal.SIGINT)
        try:
            self.proceso.wait(timeout=espera_s)
        except subprocess.TimeoutExpired:
            self.proceso.terminate()
            return False
        return True
