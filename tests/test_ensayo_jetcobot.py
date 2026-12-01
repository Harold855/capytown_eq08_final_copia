import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock

from app_equipo.adaptador import PuertoConfirmado
from app_equipo.cronometro import Cronometro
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
