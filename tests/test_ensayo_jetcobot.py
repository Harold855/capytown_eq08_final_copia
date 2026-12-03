import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock

from app_equipo.adaptador import PuertoConfirmado
from app_equipo.cronometro import Cronometro
from app_equipo.geometria import PoseDock
from app_equipo.puerto import Interrumpido
from jetcobot.diagnostico import probar_movimiento
from jetcobot.ensayo_intercambio import main
from tests.test_editor_mesas import CFG, Punto


class EnsayoTest(unittest.TestCase):
    def test_diagnostico_corta_antes_de_volver_o_mover_pinza(self):
        puerto = Mock()
        puerto.mover.side_effect = TimeoutError("simulado")
        brazo = Mock()
        brazo.leer_coords.return_value = [10., 20., 30., -180., 0., 0.]
        filas, residual = probar_movimiento(puerto, brazo, Cronometro(), pinza=True)
        self.assertEqual(len(filas), 1)
        self.assertFalse(filas[0]["ok"])
        self.assertIsNone(residual)
        puerto.mover.assert_called_once()
        puerto.abrir.assert_not_called()

    def test_configuracion_limita_velocidad_y_pinza(self):
        for cambio in ({"velocidad": 101}, {"velocidad_max": 20}, {"pinza_abierta": 101},
                       {"pinza_vacia": -1}, {"pinza_con_pieza": 101}):
            with self.subTest(cambio=cambio), self.assertRaises(ValueError):
                replace(CFG, **cambio)

    def test_cancelacion_y_plazo_impiden_enviar(self):
        brazo = Mock()
        puerto = PuertoConfirmado(brazo, CFG)
        cancelar = Event()
        cancelar.set()
        with self.assertRaises(Interrumpido):
            puerto.mover(Punto(0., 0., 0., 0.), cancelar=cancelar)
        with self.assertRaises(TimeoutError):
            puerto.cerrar(plazo_s=0.)
        brazo.enviar_coords.assert_not_called()
        brazo.enviar_pinza.assert_not_called()

    def test_cli_genera_cronometraje_y_bloquea_intercambio_parcial(self):
        with TemporaryDirectory() as t:
            for plazo, codigo in (("6", 0), ("1", 1)):
                destino = Path(t)/plazo
                self.assertEqual(main(["2", "--plazo-s", plazo, "--salida", str(destino)]), codigo)
                datos = json.loads((destino/"intercambio.json").read_text(encoding="utf-8"))
                self.assertEqual(datos["origen"], "banco")
                self.assertEqual(datos["resultado"]["ok"], codigo == 0)
                self.assertEqual(datos["requiere_revision"], codigo == 1)
                self.assertTrue((destino/"operaciones.csv").is_file())


class EnsayoFisicoTest(unittest.TestCase):
    """Rutas físicas del ensayo con un brazo simulado y las compuertas de seguridad."""
    def preparar(self, tmp):
        from tests.test_diagnostico_jetcobot import CONFIG
        from tests.test_editor_mesas import datos_completos
        (tmp / "m.json").write_text(json.dumps(datos_completos()))
        (tmp / "c.json").write_text(json.dumps(CONFIG))
        return ["2", "--plazo-s", "120", "--mesas", str(tmp / "m.json"), "--config", str(tmp / "c.json"),
                "--pose", "0.01", "0", "1", "--salida", str(tmp / "salida")]

    def test_brazo_directo_exige_zona_segura_y_pose(self):
        with TemporaryDirectory() as t:
            tmp = Path(t)
            base = self.preparar(tmp)
            for extra in (["--brazo-directo"],):
                with self.assertRaises(SystemExit):
                    main(base + extra)
            sin_pose = [a for i, a in enumerate(base) if a not in ("--pose", "0.01", "0", "1")]
            with self.assertRaises(SystemExit):
                main(sin_pose + ["--brazo-directo", "--zona-segura"])
            with self.assertRaises(SystemExit):
                main(base + ["--brazo-directo", "--zona-segura", "--puerto-supervisor", "x"])

    def test_brazo_directo_ejecuta_el_intercambio_con_el_brazo_simulado(self):
        from unittest.mock import patch
        from banco.tanda import Reloj
        from jetcobot import ensayo_intercambio as ei
        from jetcobot.brazo import BrazoPyMyCobot
        from tests.brazo_simulado import BrazoSimulado, McFalso
        with TemporaryDirectory() as t:
            tmp = Path(t)
            args = self.preparar(tmp)
            reloj = Reloj()
            sim = BrazoSimulado(reloj, velocidad_mm_s=300.)
            brazo = BrazoPyMyCobot(McFalso(sim))
            with patch.object(ei, "abrir_brazo", lambda *a: brazo), patch.object(ei, "monotonic", reloj), \
                    patch.object(ei, "PuertoConfirmado", lambda b, c: PuertoConfirmado(b, c, reloj, reloj.paso)):
                codigo = main(args + ["--brazo-directo", "--zona-segura"], pedir=lambda _: "SI")
            datos = json.loads((tmp / "salida" / "intercambio.json").read_text())
        self.assertEqual(codigo, 0)
        self.assertEqual(datos["origen"], "laboratorio_directo")
        self.assertTrue(datos["resultado"]["ok"])
        self.assertIsNone(datos["duracion_estimada_s"])
        nombres = [o["nombre"] for o in datos["operaciones"]]
        self.assertEqual(nombres[0], "validar")
        self.assertIn("cerrar", nombres)

    def test_el_puerto_de_supervisor_exige_el_modelo_comprobado(self):
        with TemporaryDirectory() as t:
            tmp = Path(t)
            args = self.preparar(tmp) + ["--modelo", str(tmp / "no_existe.json"), "--puerto-supervisor", "modulo_inexistente"]
            with self.assertRaises(SystemExit):
                main(args)
            self.assertFalse((tmp / "salida").exists())

    def test_avisa_si_validar_consume_mucho_del_plazo(self):
        from app_equipo.estrategia import EstrategiaDeCambio
        from banco.tanda import BrazoBanco, Reloj, mesa_ficticia
        from jetcobot.ensayo_intercambio import ensayar
        reloj = Reloj()

        class Lento(BrazoBanco):
            def validar_recorrido(self, puntos):
                self.reloj.paso(3.)
                return super().validar_recorrido(puntos)
        informe = ensayar(2, 0, PoseDock(0, 0, 0), mesa_ficticia(), Lento(reloj, .1), 10., reloj)
        self.assertAlmostEqual(informe["validacion_s"], 3.)
        self.assertTrue(informe["avisos"])
        self.assertIn("30%", informe["avisos"][0])
