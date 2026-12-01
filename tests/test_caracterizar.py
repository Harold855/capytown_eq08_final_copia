"""Sesión guiada de caracterización con un robot ideal simulado."""
import csv
from math import cos, degrees, radians, sin
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from banco.tanda import Reloj
from roscar.herramientas import caracterizar
from roscar.nucleo.movimiento import Ejecutor, Sintonizacion


class RobotIdeal:
    """Cumple las órdenes con escalas reales cd y ca; guarda x, y, yaw."""
    def __init__(self, reloj, cd=1.05, ca=.96):
        self.reloj, self.cd, self.ca = reloj, cd, ca
        self.x = self.y = self.yaw = 0.
        self.t = reloj()

    def avanzar(self):
        dt, self.t = self.reloj() - self.t, self.reloj()
        lineal, angular = getattr(self, "pendiente", (0., 0.))
        self.yaw += degrees(angular * dt) * self.ca
        self.x += lineal * dt * self.cd * cos(radians(self.yaw))
        self.y += lineal * dt * self.cd * sin(radians(self.yaw))

    def pose(self):
        self.avanzar()
        return (self.x, self.y, self.yaw)


class CaracterizarTest(unittest.TestCase):
    def montar(self, cd=1.05, ca=.96):
        reloj = Reloj()
        robot = RobotIdeal(reloj, cd, ca)

        def publicar(_, lineal, angular):
            robot.avanzar()
            robot.pendiente = (lineal, angular)
        ejecutor = Ejecutor(publicar, lambda: True, Sintonizacion(.1, .5, .05), "/mux/equipo", "/mux/equipo",
                            reloj, reloj.paso)
        return reloj, robot, ejecutor

    def test_plan_alterna_sentidos_y_limita(self):
        self.assertEqual(caracterizar.plan(2, .5, 90),
                         [("recta_m", .5), ("giro_deg", 90), ("recta_m", -.5), ("giro_deg", -90)])
        with self.assertRaises(ValueError):
            caracterizar.plan(1, 3., 90)

    def test_la_odometria_del_ensayo_refleja_la_escala_real(self):
        reloj, robot, ejecutor = self.montar()
        recta = caracterizar.ensayo(ejecutor, robot.pose, "recta_m", .5, reloj.paso)
        giro = caracterizar.ensayo(ejecutor, robot.pose, "giro_deg", 90, reloj.paso)
        self.assertAlmostEqual(recta, .5 * 1.05, delta=.01)
        self.assertAlmostEqual(giro, 90 * .96, delta=1.)

    def test_sesion_completa_estima_las_escalas(self):
        reloj, robot, ejecutor = self.montar()
        salida = {}

        def pedir(texto):
            if texto.startswith("Marca"):
                salida["antes"] = robot.pose()
                salida["tipo"] = "giro_deg" if "giro_deg" in texto else "recta_m"
                return ""
            # medición manual simulada: el cambio real de la pose
            return f"{caracterizar.cambio_odom(salida['tipo'], salida['antes'], robot.pose()):.4f}".replace(".", ",")
        with TemporaryDirectory() as d:
            ruta = Path(d) / "c.csv"
            caracterizar.sesion(ejecutor, robot.pose, pedir, caracterizar.escritor_csv(ruta), "s1",
                                caracterizar.plan(2, .5, 90), reloj.paso)
            r = caracterizar.resultado(ruta, "s1")
            filas = list(csv.DictReader(open(ruta, encoding="utf-8")))
        self.assertEqual(len(filas), 4)
        self.assertAlmostEqual(r["total"]["cd"]["mediana"], 1.05, delta=.03)
        self.assertAlmostEqual(r["total"]["ca"]["mediana"], .96, delta=.03)
        self.assertEqual(sorted(r), ["negativo", "positivo", "total"])

    def test_q_termina_y_un_texto_invalido_se_repite(self):
        reloj, robot, ejecutor = self.montar()
        textos = iter(["", "x", "0,52", "q"])
        with TemporaryDirectory() as d:
            ruta = Path(d) / "c.csv"
            caracterizar.sesion(ejecutor, robot.pose, lambda _: next(textos), caracterizar.escritor_csv(ruta), "s",
                                [("recta_m", .5), ("giro_deg", 90)], reloj.paso)
            filas = list(csv.DictReader(open(ruta, encoding="utf-8")))
        self.assertEqual([f["medido"] for f in filas], ["0.52"])


if __name__ == "__main__":
    unittest.main()
