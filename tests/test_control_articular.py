"""control_articular (J05–J08) con un brazo simulado con zona muerta y latencia de puerto."""
import csv
import io
import json
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from banco.tanda import Reloj
from jetcobot import control_articular as ca
from jetcobot.brazo import BrazoPyMyCobot
from tests.brazo_simulado import McArticular

LIMITES = [[-168, 168], [-135, 135], [-150, 150], [-145, 145], [-165, 165], [-180, 180]]


def montar(**kw):
    reloj = Reloj()
    mc = McArticular(reloj, **kw)
    return reloj, mc, BrazoPyMyCobot(mc)


class McLecturasVacias(McArticular):
    """Tras cada send_angle, las `vacias` primeras lecturas de ángulos y de movimiento salen vacías (como el firmware real)."""
    def __init__(self, *a, vacias=2, **k):
        super().__init__(*a, **k)
        self.vacias, self._pendientes = vacias, 0

    def send_angle(self, *a):
        super().send_angle(*a)
        self._pendientes = self.vacias

    def get_angles(self):
        if self._pendientes:
            self._pendientes -= 1
            return None
        return super().get_angles()

    def is_moving(self):
        return -1 if self._pendientes else super().is_moving()


class MoverTest(unittest.TestCase):
    def test_lecturas_vacias_tras_la_orden_se_reintentan(self):
        reloj = Reloj()
        mc = McLecturasVacias(reloj, vacias=3)
        r = ca.mover(BrazoPyMyCobot(mc), 1, 5., 10, mc.get_angles(), reloj=reloj, esperar=reloj.paso)
        self.assertAlmostEqual(r["angulos"][0], 4.2, delta=.05)
        self.assertEqual(mc.paradas, 0)             # llegó sin ordenar stop()

    def test_lectura_vacia_persistente_detiene(self):
        reloj = Reloj()
        mc = McLecturasVacias(reloj, vacias=50)
        with self.assertRaisesRegex(RuntimeError, "Lectura incompleta"):
            ca.mover(BrazoPyMyCobot(mc), 1, 5., 10, [0.] * 6, reloj=reloj, esperar=reloj.paso)
        self.assertEqual(mc.paradas, 1)

    def test_corta_al_detenerse_y_mide_el_tiempo_mecanico(self):
        reloj, mc, brazo = montar()
        r = ca.mover(brazo, 1, 20., 10, mc.get_angles(), reloj=reloj, esperar=reloj.paso)
        self.assertAlmostEqual(r["angulos"][0], 19.2, delta=.01)        # zona muerta de 0,8°
        self.assertAlmostEqual(r["t_reposo_s"], 19.2 / 30, delta=.15)    # 30 °/s; resolución ≈ una lectura (~74 ms)
        self.assertAlmostEqual(r["resolucion_s"], .074, delta=.01)
        self.assertLess(reloj(), 1.5)                                    # no espera un plazo fijo
        self.assertIsNotNone(r["t_inicio_mov_s"])

    def test_movimiento_de_otra_articulacion_detiene(self):
        reloj, mc, brazo = montar()
        mc.otro_se_mueve = True
        with self.assertRaisesRegex(RuntimeError, "otras articulaciones"):
            ca.mover(brazo, 1, 20., 10, mc.get_angles(), reloj=reloj, esperar=reloj.paso)
        self.assertEqual(mc.paradas, 1)

    def test_plazo_vencido_detiene(self):
        reloj, mc, brazo = montar()
        with self.assertRaisesRegex(RuntimeError, "plazo"):
            ca.mover(brazo, 1, 30., 1, mc.get_angles(), plazo=1., reloj=reloj, esperar=reloj.paso)   # 3 °/s
        self.assertEqual(mc.paradas, 1)


class SerieTest(unittest.TestCase):
    def serie(self, **kw):
        reloj, mc, brazo = montar(**kw)
        filas = []
        mover = lambda *a: ca.mover(*a, reloj=reloj, esperar=reloj.paso)
        return mc, ca.serie(brazo, 2, 10., [10, 20], 3, 1.0, LIMITES, filas.append, mover_=mover)

    def test_ida_y_vuelta_por_velocidad_y_repeticion(self):
        mc, filas = self.serie()
        self.assertEqual(len(filas), 2 * 2 * 3)
        self.assertEqual([f["sentido"] for f in filas[:2]], ["ida", "vuelta"])
        self.assertTrue(all(abs(f["error_deg"] + .8) < .05 if f["sentido"] == "ida" else abs(f["error_deg"] - .8) < .05
                            for f in filas))
        self.assertEqual(len(json.loads(filas[0]["angulos_finales"])), 6)
        self.assertEqual(len(json.loads(filas[0]["coords_finales"])), 6)

    def test_resumen_sesgo_repetibilidad_y_velocidad(self):
        mc, filas = self.serie()
        r = ca.resumir([{k: str(v) for k, v in f.items()} for f in filas], 1.0)
        g = r["grupos"]["v10_ida"]
        self.assertAlmostEqual(g["error_medio_deg"], -.8, delta=.05)
        self.assertLess(g["repetibilidad_deg"], .05)
        # 9,2° a 30 °/s duran 0,31 s: la resolución de ~74 ms subestima la velocidad (por eso se informa)
        self.assertTrue(18 < g["velocidad_media_deg_s"] <= 31, g["velocidad_media_deg_s"])
        self.assertGreater(r["grupos"]["v20_ida"]["velocidad_media_deg_s"], g["velocidad_media_deg_s"])
        self.assertAlmostEqual(g["resolucion_s"], .074, delta=.01)
        self.assertEqual(g["llegadas"], 3)
        self.assertAlmostEqual(r["tolerancia_minima_observada_deg"], .8, delta=.05)

    def test_objetivo_cerca_del_limite_se_rechaza_antes_de_mover(self):
        reloj, mc, brazo = montar(q=(0., 128., 0., 0., 0., 0.))
        with self.assertRaisesRegex(RuntimeError, "articulación 2"):
            ca.serie(brazo, 2, 5., [10], 1, 1., LIMITES, lambda f: None)
        self.assertEqual(mc.ordenes, [])


class LineaDeComandosTest(unittest.TestCase):
    def ejecutar(self, tmp, *args, respuestas=("SI", "SI"), **kw):
        reloj, mc, brazo = montar(**kw)
        (tmp / "j.json").write_text(json.dumps({"velocidad_max": 40, "limites_articulares_deg": LIMITES}))
        r = iter(respuestas)
        mover = ca.mover
        with patch.object(ca, "mover", lambda *a, **k: mover(*a, **{**k, "reloj": reloj, "esperar": reloj.paso})), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            try:
                codigo = ca.main(["--config", str(tmp / "j.json"), *args], pedir=lambda _: next(r), abrir=lambda d: brazo)
            except SystemExit as e:
                codigo = e.code
            except RuntimeError:
                codigo = 1
        return codigo, mc

    def test_j06_j07_escribe_csv_y_resumen(self):
        with TemporaryDirectory() as d:
            tmp = Path(d)
            codigo, mc = self.ejecutar(tmp, "--joint", "1", "--delta", "10", "--amplio", "--velocidades", "10", "30",
                                       "--permitir-hasta", "30", "--repeticiones", "2", "--zona-segura",
                                       "--salida", str(tmp / "J06.json"))
            self.assertEqual(codigo, 0)
            resumen = json.loads((tmp / "J06.json").read_text())
            self.assertEqual(len(list(csv.DictReader(open(tmp / "J06.csv")))), 8)
            self.assertTrue(mc.cerrado)
        self.assertIn("v30_vuelta", resumen["grupos"])

    def test_salvaguardas(self):
        with TemporaryDirectory() as d:
            tmp = Path(d)
            casos = [("--joint", "1", "--delta", "10", "--zona-segura"),                       # sin --amplio
                     ("--joint", "1", "--delta", "2", "--velocidad", "20", "--zona-segura"),    # sin --permitir-hasta
                     ("--joint", "1", "--delta", "2", "--permitir-hasta", "50", "--zona-segura"),  # > velocidad_max
                     ("--joint", "1", "--delta", "2")]                                          # sin zona segura
            for args in casos:
                codigo, mc = self.ejecutar(tmp, *args, "--salida", str(tmp / "x.json"))
                self.assertNotEqual(codigo, 0, args)
                self.assertEqual(mc.ordenes, [], args)
            codigo, mc = self.ejecutar(tmp, "--joint", "1", "--delta", "2", "--zona-segura", "--salida", str(tmp / "x.json"),
                                       respuestas=("no",))
            self.assertNotEqual(codigo, 0)
            self.assertEqual(mc.ordenes, [])
            codigo, mc = self.ejecutar(tmp, "--joint", "1", "--delta", "2", "--zona-segura", "--salida", str(tmp / "x.json"),
                                       pinza=60.)
            self.assertNotEqual(codigo, 0)   # pinza no abierta
            self.assertEqual(mc.ordenes, [])

    def test_no_sobrescribe(self):
        with TemporaryDirectory() as d:
            tmp = Path(d)
            args = ("--joint", "1", "--delta", "2", "--zona-segura", "--salida", str(tmp / "a.json"))
            self.assertEqual(self.ejecutar(tmp, *args)[0], 0)
            codigo, mc = self.ejecutar(tmp, *args)
            self.assertNotEqual(codigo, 0)
            self.assertEqual(mc.ordenes, [])


if __name__ == "__main__":
    unittest.main()
