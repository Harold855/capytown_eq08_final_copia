"""ensenar_poses: enseñanza por pasos articulares con un brazo simulado."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from banco.tanda import Reloj
from jetcobot import control_articular as ca
from jetcobot import ensenar_poses as ep
from jetcobot.brazo import BrazoPyMyCobot
from tests.brazo_simulado import McArticular

MOVER_REAL = ca.mover
LIMITES = [[-168, 168], [-135, 135], [-150, 150], [-145, 145], [-165, 165], [-180, 180]]
CONFIG = {"puerto_serie": "x", "baudios": 1, "velocidad_max": 100, "limites_articulares_deg": LIMITES}
POSES = {"_aviso": "x", "poses": {"P0_reposo": {"angulos_deg": None, "coords": None},
                                    "P2_agarre": {"angulos_deg": None, "coords": None}}}


def entradas(*lineas):
    it = iter(lineas)
    return lambda _="": next(it)


class Base(unittest.TestCase):
    def setUp(self):
        self.reloj = Reloj()
        self.mc = McArticular(self.reloj)
        self.brazo = BrazoPyMyCobot(self.mc)
        self.dir = Path(tempfile.mkdtemp())
        self.salida = self.dir / "poses.json"
        self.datos = json.loads(json.dumps(POSES))
        self.mensajes = []
        self.mover = lambda *a, **k: MOVER_REAL(*a, reloj=self.reloj, esperar=self.reloj.paso)

    def correr(self, *lineas, paso_max=5.):
        ep.escribir(self.salida, self.datos)
        ep.sesion(self.brazo, LIMITES, self.datos, self.salida, 5, paso_max, entradas(*lineas), mover_=self.mover,
                  imprimir=lambda *a: self.mensajes.append(" ".join(map(str, a))))


class SesionTest(Base):
    def test_mueve_una_articulacion_y_guarda_lo_leido(self):
        self.correr("j 1 5", "guardar P2_agarre", "pendientes", "fin")
        self.assertEqual(len(self.mc.ordenes), 1)
        self.assertEqual(self.mc.ordenes[0][:2], (1, 5.0))
        guardado = json.loads(self.salida.read_text())["poses"]["P2_agarre"]
        self.assertAlmostEqual(guardado["angulos_deg"][0], 4.2, delta=.05)       # la zona muerta del brazo simulado
        self.assertEqual(len(guardado["coords"]), 6)
        self.assertIn("P0_reposo", self.mensajes[-1])
        self.assertNotIn("P2_agarre", self.mensajes[-1])

    def test_ordenes_invalidas_no_mueven(self):
        self.correr("j 7 2", "j 1 6", "j 1 0", "j 1 x", "j", "guardar P9", "salta", "", "fin")
        self.assertEqual(self.mc.ordenes, [])
        self.assertEqual(self.mc.paradas, 0)

    def test_margen_a_los_limites_detiene_antes_de_enviar(self):
        self.mc.q[0] = 166.
        with self.assertRaisesRegex(RuntimeError, "Margen"):
            self.correr("j 1 -2")
        self.assertEqual(self.mc.ordenes, [])

    def test_pinza_no_abierta_o_brazo_en_movimiento_bloquea(self):
        self.mc.pinza = 20.
        with self.assertRaisesRegex(RuntimeError, "Pinza abierta"):
            self.correr("j 1 2")
        self.assertEqual(self.mc.ordenes, [])

    def test_otra_articulacion_en_movimiento_detiene_y_termina(self):
        self.mc.otro_se_mueve = True
        with self.assertRaisesRegex(RuntimeError, "otras articulaciones"):
            self.correr("j 1 5")
        self.assertEqual(self.mc.paradas, 1)

    def test_reemplazar_una_pose_se_avisa(self):
        self.correr("guardar P0_reposo", "j 2 4", "guardar P0_reposo", "fin")
        self.assertTrue(any("reemplazada" in m for m in self.mensajes))


class MainTest(Base):
    def main(self, argv, *lineas):
        con = Path(self.dir / "c.json")
        con.write_text(json.dumps(CONFIG))
        pos = Path(self.dir / "p.json")
        pos.write_text(json.dumps(POSES))
        abrir = lambda *_: self.brazo
        base = ["--config", str(con), "--poses", str(pos)]
        with patch.object(ca, "mover", self.mover), redirect_stdout(io.StringIO()):
            return ep.main(argv + base, pedir=entradas(*lineas), abrir=abrir)

    def test_sin_confirmar_la_zona_no_se_mueve_y_se_cierra_la_conexion(self):
        with self.assertRaisesRegex(RuntimeError, "cancelada"):
            self.main(["--velocidad", "5", "--zona-segura", "--salida", str(self.salida)], "no")
        self.assertEqual(self.mc.ordenes, [])
        self.assertTrue(self.mc.cerrado)
        self.assertFalse(self.salida.exists())

    def test_sesion_completa_y_cierra(self):
        r = self.main(["--velocidad", "5", "--zona-segura", "--salida", str(self.salida)], "SI", "j 3 5", "guardar P0_reposo", "fin")
        self.assertEqual(r, 0)
        self.assertTrue(self.mc.cerrado)
        self.assertEqual(self.mc.paradas, 0)
        self.assertTrue(json.loads(self.salida.read_text())["poses"]["P0_reposo"]["angulos_deg"])

    def test_error_en_la_sesion_ordena_parar(self):
        self.mc.otro_se_mueve = True
        with self.assertRaises(RuntimeError):
            self.main(["--velocidad", "5", "--zona-segura", "--salida", str(self.salida)], "SI", "j 1 5")
        self.assertGreaterEqual(self.mc.paradas, 1)
        self.assertTrue(self.mc.cerrado)

    def test_argumentos_peligrosos_se_rechazan(self):
        for extra in (["--velocidad", "11"], ["--velocidad", "5", "--paso-max", "11"], ["--velocidad", "5"]):
            with self.subTest(extra=extra), self.assertRaises(SystemExit), redirect_stdout(io.StringIO()), \
                    patch("sys.stderr", io.StringIO()):
                ep.main(extra + ["--zona-segura", "--salida", str(self.salida)], pedir=entradas("SI"), abrir=lambda *_: self.brazo) \
                    if extra != ["--velocidad", "5"] else ep.main(["--velocidad", "5", "--salida", str(self.salida)])
        self.assertEqual(self.mc.ordenes, [])

    def test_no_sobrescribe_una_salida_existente(self):
        self.salida.write_text("{}")
        with self.assertRaises(SystemExit), patch("sys.stderr", io.StringIO()):
            ep.main(["--velocidad", "5", "--zona-segura", "--salida", str(self.salida)])
        self.assertEqual(self.salida.read_text(), "{}")


if __name__ == "__main__":
    unittest.main()
