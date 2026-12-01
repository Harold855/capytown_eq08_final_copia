"""Prueba de parada: la latencia se mide con la odometría y un robot que no frena se declara fallido."""
import csv
import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from roscar.herramientas import prueba_seguridad as ps
from tests.ros_falso import Robot, ros_falso


class LatenciaTest(unittest.TestCase):
    def test_latencia_hasta_reposo_sostenido(self):
        m = [(0., .1, 0.), (1., .1, 0.), (1.2, .05, 0.), (1.4, .0, 0.), (1.5, .0, 0.), (1.7, .0, 0.)]
        self.assertAlmostEqual(ps.latencia_parada(m, 1., .01, .03), .4)

    def test_un_rebote_reinicia_la_espera_y_sin_reposo_es_none(self):
        m = [(1.1, 0., 0.), (1.2, .1, 0.), (1.5, 0., 0.), (1.6, 0., 0.)]
        self.assertIsNone(ps.latencia_parada(m, 1., .01, .03))
        self.assertIsNone(ps.latencia_parada([(1., .1, 0.), (2., .1, 0.)], 1., .01, .03))
        self.assertIsNone(ps.latencia_parada([], 1., .01, .03))

    def test_el_giro_tambien_cuenta(self):
        m = [(1.0, 0., .5), (1.3, 0., 0.), (1.6, 0., 0.)]
        self.assertAlmostEqual(ps.latencia_parada(m, 1., .01, .03), .3)


class ArranqueTest(unittest.TestCase):
    def ejecutar(self, robot, *args, entradas=()):
        with TemporaryDirectory() as d, ros_falso(robot), redirect_stdout(io.StringIO()) as salida:
            ruta = Path(d)
            (ruta / "r.json").write_text(json.dumps({"limites": {"lineal_max_m_s": .3, "angular_max_rad_s": 1.}}))
            (ruta / "c.json").write_text(json.dumps({"odom": "/odom", "entrada_mux": "/mux/equipo",
                                                     "lineal_quieto_m_s": .01, "angular_quieto_rad_s": .03}))
            entradas = iter(entradas)
            with patch("builtins.input", lambda _="": next(entradas)):
                codigo = ps.main([*args, "--roscar", str(ruta / "r.json"), "--conexion", str(ruta / "c.json"),
                                  "--salida", str(ruta / "s.csv"), "--zona-segura"])
            return codigo, salida.getvalue(), list(csv.DictReader(open(ruta / "s.csv", encoding="utf-8")))

    def test_caducidad_con_robot_que_frena(self):
        codigo, texto, filas = self.ejecutar(Robot(timeout_s=.3), "caducidad", "--duracion-s", ".6", "--limite-s", "1")
        self.assertEqual(codigo, 0, texto)
        self.assertEqual(filas[0]["resultado"], "ok")
        self.assertLess(float(filas[0]["latencia_s"]), 1.)

    def test_robot_que_conserva_la_ultima_orden_falla(self):
        # el firmware del ROSCar conserva la última orden: sin timeout en el mux nunca se detiene
        import roscar.herramientas.prueba_seguridad as modulo
        original = modulo.correr
        with patch.object(modulo, "correr", lambda *a, **k: original(*a, **{**k, "max_s": 1.})):
            codigo, texto, filas = self.ejecutar(Robot(), "caducidad", "--duracion-s", ".3")
        self.assertEqual(codigo, 1)
        self.assertEqual(filas[0]["resultado"], "FALLA")
        self.assertEqual(filas[0]["latencia_s"], "")

    def test_velocidad_sobre_el_limite_se_rechaza(self):
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()):
            self.ejecutar(Robot(), "caducidad", "--velocidad", ".5")


if __name__ == "__main__":
    unittest.main()
