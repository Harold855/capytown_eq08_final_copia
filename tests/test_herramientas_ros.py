"""Partes puras de ver_tag y preflight, sin ROS."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from app_equipo.geometria import PoseDock
from roscar.herramientas import preflight, ver_tag


class VerTagTest(unittest.TestCase):
    def test_estadisticas_y_tolerancia(self):
        e = ver_tag.estadisticas([PoseDock(.01, 0, 1), PoseDock(.03, 0, 3), PoseDock(.10, 0, 0)])
        self.assertEqual((e["n"], e["en_tolerancia"]), (3, 2))
        e = ver_tag.estadisticas([PoseDock(.01, 0, 1), PoseDock(.03, 0, 3)])
        self.assertEqual(e["en_tolerancia"], 2)
        self.assertAlmostEqual(e["dx"], .02)
        self.assertAlmostEqual(e["sx"], .01)
        self.assertIn("2/2 dentro", ver_tag.formatear(e))
        with self.assertRaises(ValueError):
            ver_tag.estadisticas([])

    def test_el_angulo_cruza_180_sin_saltos(self):
        e = ver_tag.estadisticas([PoseDock(0, 0, 179), PoseDock(0, 0, -179)])
        self.assertAlmostEqual(e["sth"], 1.0)


class PreflightTest(unittest.TestCase):
    def test_frecuencia(self):
        self.assertAlmostEqual(preflight.frecuencia([0, .05, .1, .15]), 20.)
        self.assertIsNone(preflight.frecuencia([1.]))
        self.assertIsNone(preflight.frecuencia([1., 1.]))

    def test_marcos_de_la_odometria(self):
        marcos = {"mapa": "map", "odom": "odom", "base": "base_link"}
        self.assertEqual(preflight.marcos_odometria("odom", "base_link", marcos), [])
        self.assertEqual(preflight.marcos_odometria("/odom", "/base_link", marcos), [])
        self.assertEqual(len(preflight.marcos_odometria("map", "base_footprint", marcos)), 2)

    def test_veredicto_avisa_de_sellos_y_frecuencia(self):
        self.assertTrue(preflight.veredicto("odom", 20., .01, 15, .75).startswith("ok"))
        self.assertTrue(preflight.veredicto("odom", None, None, 15, .75).startswith("FALLA"))
        malo = preflight.veredicto("imagen", 2., 3.2, 5, .75)
        self.assertIn("frecuencia baja", malo)
        self.assertIn("llegada", malo)

    def test_intrinsecos_y_escritura_sin_pisar_medidas(self):
        msg = SimpleNamespace(k=[600., 0, 320, 0, 601., 240, 0, 0, 1], d=[.1, -.2, 0, 0, 0], width=640, height=480)
        datos = preflight.intrinsecos(msg)
        self.assertEqual(datos["K"][1][1], 601.)
        self.assertEqual(datos["tamano_px"], [640, 480])
        with TemporaryDirectory() as d:
            ruta = Path(d) / "v.json"
            ruta.write_text(json.dumps({"K": None, "dist": [0] * 5, "tamano_px": None, "lado_m": .1}))
            self.assertEqual(preflight.completar_vision(ruta, datos), ["K", "tamano_px"])
            guardado = json.loads(ruta.read_text())
            self.assertEqual(guardado["dist"], [0] * 5)
            self.assertEqual(guardado["lado_m"], .1)
            self.assertEqual(preflight.completar_vision(ruta, datos, forzar=True), ["K", "dist", "tamano_px"])


class ArranqueTest(unittest.TestCase):
    """Ejecuta main() de las herramientas contra un ROS sustituto para atrapar errores de cableado."""
    def conexion(self, d, mux="/mux/equipo"):
        ruta = Path(d) / "ros.json"
        ruta.write_text(json.dumps({"odom": "/odom", "imagen": "/camara", "entrada_mux": mux, "plazo_io_s": .75,
                                    "marcos": {"mapa": "map", "odom": "odom", "base": "base_link"}}))
        return ruta

    def test_preflight_con_odometria_y_sin_imagen(self):
        from contextlib import redirect_stdout
        import io
        from tests.ros_falso import Robot, ros_falso
        with TemporaryDirectory() as d, ros_falso(Robot()), redirect_stdout(io.StringIO()) as salida:
            codigo = preflight.main(["--conexion", str(self.conexion(d)), "--segundos", ".5"])
        texto = salida.getvalue()
        self.assertEqual(codigo, 1)
        self.assertIn("ok      odom /odom", texto)
        self.assertIn("FALLA  imagen /camara: no llegan mensajes", texto)
        self.assertIn("mux /mux/equipo: 1 suscriptores", texto)

    def test_abrir_vision_no_publica_tf_ni_mando(self):
        from unittest.mock import patch
        from roscar.herramientas import _nodo
        from tests.ros_falso import Robot, ros_falso
        creado = {}

        class FalsoIo:
            def __init__(self, nodo, equipo, conexion, vision, conectar):
                creado["conexion"] = conexion
        with ros_falso(Robot()), patch.dict("sys.modules", {"roscar.adaptador_ros.ros_del_curso": SimpleNamespace(RosDelCurso=FalsoIo)}):
            io, cerrar = _nodo.abrir_vision({}, {"entrada_mux": None, "odom": "/odom"}, "x")
            cerrar()
        self.assertEqual(creado["conexion"]["reset"], "puente")
        self.assertEqual(creado["conexion"]["entrada_mux"], "/herramienta/sin_mando")

    def test_caracterizar_exige_limites_y_los_respeta(self):
        from contextlib import redirect_stderr
        import io
        from roscar.herramientas import caracterizar
        with TemporaryDirectory() as d:
            base = ["--sesion", "s", "--velocidad", "1", "--giro-rad-s", "3", "--salida", str(Path(d) / "c.csv"),
                    "--conexion", str(self.conexion(d))]
            for extra in ([], ["--limite-lineal", ".5", "--limite-angular", "3.5"]):
                with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
                    caracterizar.main(base + extra)

    def test_caracterizar_ejecuta_una_sesion_completa(self):
        from contextlib import redirect_stdout
        import io
        from unittest.mock import patch
        from roscar.herramientas import caracterizar
        from tests.ros_falso import Robot, ros_falso
        respuestas = iter(["", "0,5", "", "90"])
        with TemporaryDirectory() as d, ros_falso(Robot()), redirect_stdout(io.StringIO()) as salida, \
                patch("builtins.input", lambda _="": next(respuestas)):
            csv_ruta = Path(d) / "c.csv"
            caracterizar.main(["--limite-lineal", "1.2", "--limite-angular", "3.5", "--sesion", "s1", "--n", "1", "--recta-m", ".5", "--giro-deg", "90",
                               "--velocidad", "1", "--giro-rad-s", "3", "--salida", str(csv_ruta),
                               "--conexion", str(self.conexion(d))])
            filas = csv_ruta.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(filas), 3)
        self.assertIn('"cd"', salida.getvalue())


if __name__ == "__main__":
    unittest.main()
