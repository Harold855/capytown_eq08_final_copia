"""ensayo_pinza: tiempo mecánico, barrido de velocidad y salvaguardas, con un brazo simulado."""
import csv
import io
import json
import os
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from banco.tanda import Reloj
from jetcobot import ensayo_pinza as ep
from jetcobot.brazo import BrazoPyMyCobot
from jetcobot.calibrar_pinza import plantilla
from tests.brazo_simulado import BrazoSimulado, McPinzaReal


def montar(hay_pieza=False):
    reloj = Reloj()
    sim = BrazoSimulado(reloj, hay_pieza=hay_pieza)
    return reloj, sim, BrazoPyMyCobot(McPinzaReal(sim))


class MedirTest(unittest.TestCase):
    def test_tiempo_mecanico_sin_esperas_fijas(self):
        reloj, sim, brazo = montar()
        r = ep.medir(brazo, 20, 50, reloj=reloj, esperar=reloj.paso)
        self.assertAlmostEqual(r["t_reposo_s"], 1.0, delta=.1)        # la pinza simulada tarda 1 s
        self.assertLess(r["t_confirmado_s"] - r["t_reposo_s"], .3)
        self.assertLess(r["t_inicio_mov_s"], .2)
        self.assertEqual(r["lectura_final"], 20.)

    def test_con_pieza_se_detiene_en_la_lectura_del_cubo(self):
        reloj, sim, brazo = montar(hay_pieza=True)
        self.assertEqual(ep.medir(brazo, 20, 50, reloj=reloj, esperar=reloj.paso)["lectura_final"], 30.)

    def test_sin_cambio_de_lectura_o_sin_estabilizar_falla(self):
        reloj, sim, brazo = montar()
        with self.assertRaisesRegex(RuntimeError, "no confirmado"):
            ep.medir(brazo, 100, 50, reloj=reloj, esperar=reloj.paso)   # ya estaba abierta
        reloj, sim, brazo = montar()
        sim.pinza_en_movimiento = lambda: True
        brazo = BrazoPyMyCobot(McPinzaReal(sim))
        with self.assertRaisesRegex(RuntimeError, "Pinza en movimiento"):
            ep.medir(brazo, 20, 50, reloj=reloj, esperar=reloj.paso)

    def test_lectura_invalida(self):
        reloj, sim, brazo = montar()
        sim.sin_lectura = True
        with self.assertRaises(RuntimeError):
            ep.medir(brazo, 20, 50, reloj=reloj, esperar=reloj.paso)


class BarridoTest(unittest.TestCase):
    def test_cierra_y_abre_por_velocidad_y_resume(self):
        reloj, sim, brazo = montar()
        filas = []
        medir = lambda b, c, v: ep.medir(b, c, v, reloj=reloj, esperar=reloj.paso)
        ep.barrido(brazo, [10, 50], 100, 20, 2, filas.append, medir_=medir)
        self.assertEqual([(f["accion"], f["velocidad"]) for f in filas[:4]],
                         [("cerrar", 10), ("abrir", 10), ("cerrar", 10), ("abrir", 10)])
        self.assertEqual(len(filas), 8)
        resumen = ep.resumir_barrido([{k: str(v) for k, v in f.items()} for f in filas])
        self.assertEqual(sorted(resumen), ["abrir@10", "abrir@50", "cerrar@10", "cerrar@50"])
        self.assertEqual(resumen["cerrar@50"]["n"], 2)


class LineaDeComandosTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.antes = os.getcwd()
        os.chdir(self.tmp.name)
        Path("configuracion").mkdir()
        Path("configuracion/jetcobot.json").write_text(json.dumps({"velocidad_max": 60}))
        self.reloj, self.sim, self.brazo = montar()
        ep_medir = ep.medir
        self.parche = lambda *a, **k: ep_medir(*a, **{**k, "reloj": self.reloj, "esperar": self.reloj.paso})

    def tearDown(self):
        os.chdir(self.antes)
        self.tmp.cleanup()

    def ejecutar(self, *args, respuestas=("SI", "SI")):
        r = iter(respuestas)
        from unittest.mock import patch
        with patch.object(ep, "medir", self.parche), redirect_stdout(io.StringIO()) as s, redirect_stderr(io.StringIO()):
            try:
                codigo = ep.main(list(args), pedir=lambda _: next(r), abrir=lambda d: self.brazo)
            except SystemExit as e:
                codigo = e.code
        return codigo, s.getvalue()

    def test_guarda_el_tiempo_mecanico_en_la_plantilla(self):
        plantilla(Path("experimentos/jetcobot/J09_J11_pinza.csv"))
        codigo, _ = self.ejecutar("--estado", "vacia", "--rep", "1", "--consigna", "20", "--velocidad", "10",
                                  "--guardar", "--zona-segura")
        self.assertEqual(codigo, 0)
        fila = next(f for f in csv.DictReader(open("experimentos/jetcobot/J09_J11_pinza.csv")) if f["estado"] == "vacia")
        self.assertAlmostEqual(float(fila["duracion_s"]), 1.0, delta=.1)
        self.assertEqual(fila["observacion_confirmada"], "si")
        self.assertTrue(self.brazo.mc.cerrado)

    def test_velocidad_por_encima_de_10_exige_autorizacion_y_respeta_velocidad_max(self):
        self.assertNotEqual(self.ejecutar("--estado", "vacia", "--consigna", "20", "--velocidad", "30", "--zona-segura")[0], 0)
        self.assertEqual(self.ejecutar("--estado", "vacia", "--consigna", "20", "--velocidad", "30", "--permitir-hasta", "50",
                                       "--zona-segura")[0], 0)
        self.assertNotEqual(self.ejecutar("--barrido", "10", "--orden-abrir", "100", "--orden-cerrar", "20",
                                          "--permitir-hasta", "80", "--zona-segura")[0], 0)   # velocidad_max = 60

    def test_barrido_escribe_csv_nuevo_y_no_lo_pisa(self):
        args = ("--barrido", "10", "50", "--orden-abrir", "100", "--orden-cerrar", "20", "--repeticiones", "2",
                "--permitir-hasta", "50", "--zona-segura")
        codigo, texto = self.ejecutar(*args, respuestas=("SI",))
        self.assertEqual(codigo, 0)
        self.assertIn("cerrar@50", texto)
        self.assertEqual(len(list(csv.DictReader(open("experimentos/jetcobot/J11b_pinza_velocidad.csv")))), 8)
        self.assertNotEqual(self.ejecutar(*args, respuestas=("SI",))[0], 0)

    def test_sin_zona_segura_o_cancelado(self):
        self.assertNotEqual(self.ejecutar("--estado", "vacia", "--consigna", "20")[0], 0)
        with self.assertRaisesRegex(RuntimeError, "cancelado"):
            ep.main(["--estado", "vacia", "--consigna", "20", "--zona-segura"], pedir=lambda _: "no", abrir=lambda d: self.brazo)
        self.assertEqual(self.sim.comandos, [])   # nada se envió


if __name__ == "__main__":
    unittest.main()
