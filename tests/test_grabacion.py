"""Grabación de video por vuelta y de rosbag2 de la tanda."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import textwrap
import unittest

try:
    import cv2
    import numpy as np
except ModuleNotFoundError:
    cv2 = None

if cv2 is not None:
    from roscar.grabacion import GrabadorBag, GrabadorVideo

FALSO_ROS2 = textwrap.dedent('''
    import os, signal, sqlite3, sys, time
    if sys.argv[1:3] == ["topic", "list"]:
        print("\\n".join(["/odom", "/cmd_vel", "/scan"])); raise SystemExit
    destino = sys.argv[sys.argv.index("-o") + 1]
    def cerrar(*_):
        con = sqlite3.connect(destino + "/tanda_0.db3")
        con.execute("create table topics(id integer primary key, name text)")
        con.execute("insert into topics values (1, '/odom')")
        con.commit(); con.close()
        open(destino + "/metadata.yaml", "w").write("ok")
        raise SystemExit(0)
    os.makedirs(destino, exist_ok=True)
    signal.signal(signal.SIGINT, cerrar)
    print("grabando", flush=True)
    while True: time.sleep(.05)
''')


@unittest.skipIf(cv2 is None, "Instalar numpy y opencv para probar la visión")
class VideoTest(unittest.TestCase):
    def imagen(self):
        return np.full((480, 640, 3), 90, np.uint8)

    def leer(self, ruta):
        c = cv2.VideoCapture(str(ruta))
        datos = (int(c.get(cv2.CAP_PROP_FRAME_COUNT)), c.get(cv2.CAP_PROP_FPS), int(c.get(cv2.CAP_PROP_FRAME_WIDTH)),
                 int(c.get(cv2.CAP_PROP_FRAME_HEIGHT)), c.read()[0])
        c.release()
        return datos

    def test_un_archivo_por_vuelta_a_15_fps_aunque_la_camara_de_30(self):
        with TemporaryDirectory() as d:
            g = GrabadorVideo(d, 15.)
            for vuelta in (1, 2):
                g.escuchar({"evento": "freno_confirmado", "vuelta": vuelta, "estacion": 1})
                for i in range(60):  # 2 s a 30 Hz
                    g.cuadro(self.imagen(), 100. * vuelta + i / 30.)
            g.escuchar({"evento": "tanda_finalizada"})
            archivos = sorted(p.name for p in (Path(d) / "videos").iterdir())
            cuadros, fps, ancho, alto, ok = self.leer(Path(d) / "videos" / "lap01.mp4")
        self.assertEqual(archivos, ["lap01.mp4", "lap02.mp4"])
        self.assertEqual((fps, ancho, alto, ok), (15., 640, 480, True))
        self.assertAlmostEqual(cuadros, 30, delta=1)
        self.assertEqual(g.fallos, [])

    def test_sin_vuelta_abierta_no_se_escribe_y_otros_eventos_no_abren(self):
        with TemporaryDirectory() as d:
            g = GrabadorVideo(d)
            g.cuadro(self.imagen(), 0.)
            g.escuchar({"evento": "freno_confirmado", "vuelta": 1, "estacion": 2})
            g.cuadro(self.imagen(), 1.)
            self.assertEqual(list((Path(d) / "videos").iterdir()), [])
        with self.assertRaises(ValueError):
            GrabadorVideo(".", 0)


class BagTest(unittest.TestCase):
    def test_graba_con_sigint_y_deja_metadata_y_base(self):
        with TemporaryDirectory() as d:
            falso = Path(d) / "ros2_falso.py"
            falso.write_text(FALSO_ROS2)
            g = GrabadorBag(d, ["/odom", "/cmd_vel", "/imu"], ["/scan", "/otro"], comando=(sys.executable, str(falso)),
                            listar=lambda: {"/odom", "/cmd_vel", "/scan"})
            faltan = g.iniciar()
            import time
            time.sleep(.5)  # el falso ya instaló su manejador de SIGINT
            self.assertTrue(g.detener())
            destino = Path(d) / "bags" / "tanda"
            self.assertTrue((destino / "metadata.yaml").is_file())
            self.assertTrue((destino / "tanda_0.db3").is_file())
        self.assertEqual(faltan, ["/imu"])
        self.assertEqual(g.grabados, ["/odom", "/cmd_vel", "/imu", "/scan"])

    def test_detener_sin_iniciar_no_falla(self):
        self.assertFalse(GrabadorBag(".", ["/odom"]).detener())


if __name__ == "__main__":
    unittest.main()
