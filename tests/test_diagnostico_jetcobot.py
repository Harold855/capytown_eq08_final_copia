"""Diagnóstico del JetCobot con un brazo simulado que habla como pymycobot."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app_equipo.adaptador import PuertoConfirmado
from app_equipo.cronometro import Cronometro
from banco.tanda import Reloj
from jetcobot import diagnostico as dg
from jetcobot.brazo import BrazoPyMyCobot, abrir_brazo, cargar_config, lectura
from tests.brazo_simulado import BrazoSimulado, McFalso

CONFIG = {"puerto_serie": "/dev/ttyTHS1", "baudios": 1000000, "clase": "MyCobot280", "modo_coords": 1,
          "velocidad": 30, "tolerancia_pos_mm": 2., "tolerancia_ang_deg": 2.,
          "pinza": {"abierta": 100., "vacia": 0., "con_pieza": 30., "tolerancia": 5., "plazo_s": 3.},
          "area_m": [[-.3, .3], [-.3, .3], [-.2, .25]], "inclinacion_deg": [-180., 0.], "limites_articulares_deg": None}


class BrazoPyTest(unittest.TestCase):
    def test_lecturas_invalidas_son_none(self):
        for malo in (-1, None, [], 0):
            self.assertIsNone(lectura(malo, 6))
        self.assertIsNone(lectura([1, 2, 3], 6))
        self.assertEqual(lectura([1, 2, 3, 4, 5, 6], 6), [1., 2., 3., 4., 5., 6.])

    def test_traduce_los_codigos_de_pymycobot(self):
        reloj = Reloj()
        sim = BrazoSimulado(reloj)
        b = BrazoPyMyCobot(McFalso(sim))
        self.assertEqual(b.leer_coords()[2], 150.)
        self.assertFalse(b.en_movimiento())
        sim.sin_lectura = True
        self.assertIsNone(b.leer_coords())
        self.assertIsNone(b.en_movimiento())
        self.assertIsNone(b.leer_pinza())

    def test_informa_la_api_que_falta(self):
        b = BrazoPyMyCobot(McFalso(BrazoSimulado(Reloj()), faltan=("stop", "get_gripper_value")))
        self.assertEqual(set(b.faltan()), {"stop", "get_gripper_value"})
        self.assertIn("get_servo_temps", b.faltan(opcional=True))

    def test_config_incompleta_se_rechaza_diciendo_que_falta(self):
        with TemporaryDirectory() as d:
            ruta = Path(d) / "j.json"
            ruta.write_text(json.dumps({**CONFIG, "velocidad": None, "pinza": {**CONFIG["pinza"], "con_pieza": None}}))
            with self.assertRaisesRegex(ValueError, "velocidad.*pinza.con_pieza"):
                cargar_config(ruta)
            ruta.write_text(json.dumps(CONFIG))
            cfg, _ = cargar_config(ruta)
        self.assertEqual(cfg.pinza_con_pieza, 30.)

    def test_abrir_brazo_exige_puerto_y_baudios(self):
        with self.assertRaisesRegex(ValueError, "puerto"):
            abrir_brazo({"puerto_serie": None, "baudios": None})


class DiagnosticoTest(unittest.TestCase):
    def brazo(self, **kw):
        reloj = Reloj()
        return reloj, BrazoSimulado(reloj, **kw)

    def test_diagnostico_sano(self):
        reloj, sim = self.brazo()
        informe, criticos = dg.diagnosticar(BrazoPyMyCobot(McFalso(sim)), n=10, reloj=reloj)
        self.assertEqual(criticos, [])
        self.assertEqual(informe["coords"]["fallos"], 0)
        self.assertEqual(informe["pose"]["[x, y, z, rx, ry, rz]"], [0., 0., 150., -180., 0., 0.])
        self.assertIn("[0.0, 0.0, 150.0, -180.0, 0.0, 0.0]", informe["pose"]["texto"])
        self.assertEqual(informe["limites_articulares_deg"][0], (-168., 168.))
        self.assertEqual(informe["cerca_de_limites"], [])
        self.assertEqual([v["nombre"] for v in informe["cronometro"]], ["api", "leer_coords", "leer_angulos", "pinza_y_limites"])

    def test_sin_lecturas_es_critico(self):
        reloj, sim = self.brazo()
        sim.sin_lectura = True
        informe, criticos = dg.diagnosticar(BrazoPyMyCobot(McFalso(sim)), n=5, reloj=reloj)
        texto = " | ".join(criticos)
        self.assertIn("No se pudo leer coords", texto)
        self.assertIn("No se pudo leer la pinza", texto)
        self.assertIsNone(informe["pose"])

    def test_articulacion_cerca_de_su_limite(self):
        self.assertEqual(dg.cerca_de_limites([0, 100, 168, 0, 0, -179], [(-168, 168)] * 2 + [(-168, 168)] * 4), [3, 6])
        reloj, sim = self.brazo()
        sim.coords = [0., 0., 150., -180., 0., 0.]
        mc = McFalso(sim)
        mc.limites[0] = (-2., 168.)   # la lectura simulada del ángulo 1 es 0: a 2° del límite
        informe, criticos = dg.diagnosticar(BrazoPyMyCobot(mc), n=3, reloj=reloj)
        self.assertEqual(informe["cerca_de_limites"], [1])
        self.assertTrue(any("límite" in c for c in criticos))

    def test_api_faltante_es_critica(self):
        reloj, sim = self.brazo()
        _, criticos = dg.diagnosticar(BrazoPyMyCobot(McFalso(sim, faltan=("stop",))), n=3, reloj=reloj)
        self.assertTrue(any("stop" in c for c in criticos))

    def test_ruido_y_latencia(self):
        stats, valores = dg.latencia(lambda: 1.0, 5, reloj=iter([0, .1, 1, 1.3, 2, 2.2, 3, 3.1, 4, 4.4]).__next__)
        self.assertEqual((stats["n"], stats["fallos"]), (5, 0))
        self.assertAlmostEqual(stats["max_s"], .4)
        self.assertIsNone(dg.dispersion([[1.]]))
        self.assertAlmostEqual(dg.dispersion([[1, 2], [3, 2]])[0], 1.0)

    def test_prueba_de_movimiento_cronometra_cada_operacion(self):
        reloj, sim = self.brazo(hay_pieza=False)
        from app_equipo.adaptador import ConfigBrazo
        cfg = ConfigBrazo(velocidad=30, tolerancia_pos_mm=2., tolerancia_ang_deg=2., pinza_abierta=100., pinza_vacia=0.,
                          pinza_con_pieza=30., tolerancia_pinza=5., area_m=((-.3, .3), (-.3, .3), (-.2, .25)),
                          inclinacion_deg=(-180., 0.))
        brazo = BrazoPyMyCobot(McFalso(sim))
        cro = Cronometro(reloj)
        cro.iniciar()
        filas, residual = dg.probar_movimiento(PuertoConfirmado(brazo, cfg, reloj, reloj.paso), brazo, cro, pinza=True)
        self.assertEqual([f["operacion"] for f in filas], ["mover +10 mm en z", "volver", "abrir pinza", "cerrar pinza (vacía)"])
        self.assertTrue(all(f["ok"] for f in filas))
        self.assertLess(residual, 2.)
        self.assertTrue(all(f["duracion_s"] > 0 for f in filas))

    def test_pinza_que_no_cierra_del_todo_se_informa(self):
        reloj, sim = self.brazo(hay_pieza=True)   # algo bloquea los dedos
        from app_equipo.adaptador import ConfigBrazo
        cfg = ConfigBrazo(velocidad=30, tolerancia_pos_mm=2., tolerancia_ang_deg=2., pinza_abierta=100., pinza_vacia=0.,
                          pinza_con_pieza=30., tolerancia_pinza=5., area_m=((-.3, .3), (-.3, .3), (-.2, .25)),
                          inclinacion_deg=(-180., 0.))
        brazo = BrazoPyMyCobot(McFalso(sim))
        cro = Cronometro(reloj)
        cro.iniciar()
        filas, _ = dg.probar_movimiento(PuertoConfirmado(brazo, cfg, reloj, reloj.paso), brazo, cro, pinza=True)
        self.assertFalse(filas[-1]["ok"])

    def test_linea_de_comandos_escribe_el_informe_y_exige_zona_segura(self):
        reloj, sim = self.brazo()
        with TemporaryDirectory() as d, patch.object(dg, "abrir_brazo", lambda *a: BrazoPyMyCobot(McFalso(sim))):
            conf = Path(d) / "j.json"
            conf.write_text(json.dumps(CONFIG))
            salida = Path(d) / "out" / "d.json"
            with redirect_stdout(io.StringIO()) as texto:
                codigo = dg.main(["--config", str(conf), "-n", "3", "--salida", str(salida)])
            guardado = json.loads(salida.read_text())
            with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()):
                dg.main(["--config", str(conf), "--mover", "--salida", str(salida)])
        self.assertEqual(codigo, 0)
        self.assertEqual(guardado["fallos"], [])
        self.assertIn("diagnóstico: sin fallos", texto.getvalue())


if __name__ == "__main__":
    unittest.main()


class ConfigNuevaTest(unittest.TestCase):
    def test_lee_ordenes_de_pinza_velocidad_y_tiempos_de_confirmacion(self):
        from jetcobot.brazo import config_desde_datos
        datos = {**CONFIG, "estable_s": .08, "periodo_s": 0.,
                 "pinza": {**CONFIG["pinza"], "orden_abrir": 100., "orden_cerrar": 20., "velocidad": 50., "abierta": 99.,
                           "vacia": 20., "tolerancia": 2.}}
        cfg = config_desde_datos(datos)
        self.assertEqual((cfg.consigna_abrir, cfg.consigna_cerrar, cfg.rapidez_pinza), (100., 20., 50.))
        self.assertEqual((cfg.estable_s, cfg.periodo_s), (.08, 0.))
