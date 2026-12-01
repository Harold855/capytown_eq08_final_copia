"""El verificador acepta una tanda completa y detecta cada hueco de evidencia."""
import csv
import shutil
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    import cv2
    import numpy as np
except ModuleNotFoundError:
    cv2 = None

from banco.tanda import Circuito
from roscar.herramientas import verificar_evidencia as ve
from roscar.registro import RegistroTanda


def escribir_video(ruta, segundos, ancho=640, alto=480, fps=15.):
    w = cv2.VideoWriter(str(ruta), cv2.VideoWriter_fourcc(*"mp4v"), fps, (ancho, alto))
    for _ in range(int(segundos * fps)):
        w.write(np.full((alto, ancho, 3), 60, np.uint8))
    w.release()


def escribir_bag(carpeta, cuentas, metadata=True):
    carpeta.mkdir(parents=True)
    con = sqlite3.connect(carpeta / "tanda_0.db3")
    con.execute("create table topics(id integer primary key, name text)")
    con.execute("create table messages(id integer primary key, topic_id integer, timestamp integer, data blob)")
    for i, (nombre, n) in enumerate(cuentas.items(), 1):
        con.execute("insert into topics values (?, ?)", (i, nombre))
        con.executemany("insert into messages(topic_id, timestamp, data) values (?, ?, x'00')", [(i, k) for k in range(n)])
    con.commit()
    con.close()
    if metadata:
        (carpeta / "metadata.yaml").write_text("ok")


@unittest.skipIf(cv2 is None, "Instalar numpy y opencv para probar la visión")
class VerificarEvidenciaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Una tanda del banco con vídeos, bag y sensores a 10 Hz; cada prueba trabaja sobre una copia."""
        cls.base = TemporaryDirectory()
        ruta = Path(cls.base.name) / "t"
        circuito = Circuito()
        reg = RegistroTanda(ruta, "banco", pared=lambda: 1_764_000_000., reloj=circuito.reloj)
        circuito.carrera(registro=reg).ejecutar(2)
        with open(ruta / "vueltas.csv", encoding="utf-8") as f:
            laps = list(csv.DictReader(f))
        (ruta / "videos").mkdir()
        for lap in laps:
            escribir_video(ruta / "videos" / f"lap{int(lap['vuelta']):02d}.mp4", float(lap["tiempo_s"]))
        t0, t1 = float(laps[0]["inicio_ts"]), float(laps[-1]["fin_ts"])
        for i in range(int((t1 - t0) * 10) + 1):
            reg.sensor(dict(ts=t0 + i / 10, x=0, y=0, th_deg=0, v=0, w=0))
        reg.mensaje("tx", "granprix/eq99/evento", {"tipo": "pit_ok"})
        escribir_bag(ruta / "bags" / "tanda", {t: 5 for t in ve.BAG_REQUERIDOS})
        cls.ruta = ruta

    @classmethod
    def tearDownClass(cls):
        cls.base.cleanup()

    def construir(self, d, vueltas=2):
        destino = Path(d) / "t"
        shutil.copytree(self.ruta, destino)
        return destino

    def test_tanda_completa_pasa(self):
        with TemporaryDirectory() as d:
            self.assertEqual(ve.revisar(self.construir(d)), [])

    def test_falta_un_video(self):
        with TemporaryDirectory() as d:
            ruta = self.construir(d)
            (ruta / "videos" / "lap02.mp4").unlink()
            errores = ve.revisar(ruta)
        self.assertEqual(errores, ["lap02.mp4: falta el video de la vuelta 2"])

    def test_video_de_baja_resolucion_corto_o_truncado(self):
        with TemporaryDirectory() as d:
            ruta = self.construir(d)
            escribir_video(ruta / "videos" / "lap01.mp4", 10, 320, 240, 10.)
            datos = (ruta / "videos" / "lap02.mp4").read_bytes()
            (ruta / "videos" / "lap02.mp4").write_bytes(datos[: len(datos) // 3])
            errores = " | ".join(ve.revisar(ruta))
        self.assertIn("lap01.mp4: 320x240", errores)
        self.assertIn("lap01.mp4: 10.0 fps", errores)
        self.assertIn("lap01.mp4: dura 10.0 s", errores)
        self.assertIn("lap02.mp4", errores)

    def test_bag_vacio_o_sin_cerrar(self):
        with TemporaryDirectory() as d:
            ruta = self.construir(d)
            shutil.rmtree(ruta / "bags")
            escribir_bag(ruta / "bags" / "tanda", {**{t: 5 for t in ve.BAG_REQUERIDOS}, "/imu": 0, "/odom": 3}, metadata=False)
            errores = ve.revisar(ruta)
        self.assertIn("bag: falta metadata.yaml (la grabación no se cerró)", errores)
        self.assertIn("bag: /imu tiene 0 mensajes", errores)
        self.assertEqual(len(errores), 2)
        with TemporaryDirectory() as d:
            ruta = self.construir(d)
            shutil.rmtree(ruta / "bags")
            escribir_bag(ruta / "bags" / "tanda", {"/odom": 3})
            self.assertIn("bag: /tf no está", ve.revisar(ruta))

    def test_csv_faltante_encabezado_malo_y_sensores_lentos(self):
        with TemporaryDirectory() as d:
            ruta = self.construir(d)
            (ruta / "mensajes.csv").unlink()
            (ruta / "intervenciones.csv").write_text("a,b\n")
            lineas = (ruta / "sensores.csv").read_text().splitlines()
            (ruta / "sensores.csv").write_text("\n".join(lineas[::3]) + "\n")  # un tercio de las filas
            errores = " | ".join(ve.revisar(ruta))
        self.assertIn("mensajes.csv: falta el archivo", errores)
        self.assertIn("intervenciones.csv: encabezado distinto", errores)
        self.assertIn("sensores.csv: ", errores)

    def test_cero_intervenciones_es_valido_pero_cero_pits_no(self):
        with TemporaryDirectory() as d:
            ruta = self.construir(d)
            cab = (ruta / "pits.csv").read_text().splitlines()[0]
            (ruta / "pits.csv").write_text(cab + "\n")
            errores = " | ".join(ve.revisar(ruta))
        self.assertIn("pits.csv: sin filas", errores)
        self.assertNotIn("intervenciones.csv: sin filas", errores)

    def test_linea_de_comandos(self):
        import io
        from contextlib import redirect_stdout
        with TemporaryDirectory() as d, redirect_stdout(io.StringIO()) as salida:
            ruta = self.construir(d)
            self.assertEqual(ve.main([str(ruta)]), 0)
            (ruta / "videos" / "lap01.mp4").unlink()
            self.assertEqual(ve.main([str(ruta)]), 1)
            self.assertEqual(ve.main([str(ruta), "--sin-video"]), 0)
        self.assertIn("evidencia completa", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
