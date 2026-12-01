import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from banco.tanda import Circuito
from roscar.nucleo.tipos import FalloDeCarrera
from roscar.registro import RegistroTanda


class RegistroTest(unittest.TestCase):
    def test_registra_pits_cierres_y_fases(self):
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            ruta = Path(tmp) / "tanda"
            b = Circuito()
            b.carrera(registro=RegistroTanda(ruta, "banco")).ejecutar(1)
            eventos = [json.loads(linea) for linea in (ruta/"eventos.jsonl").read_text().splitlines()]
            self.assertIn("retorno_confirmado", [e["evento"] for e in eventos])
            self.assertEqual(eventos[-1]["fase"], "FIN")
            with (ruta/"pits.csv").open(newline="") as archivo:
                filas = list(csv.DictReader(archivo))
            self.assertEqual(len(filas), 4)
            self.assertEqual(filas[0]["en_10s"], "True")
            self.assertEqual(filas[0]["origen"], "banco")
            self.assertAlmostEqual(float(filas[0]["mediciones_s"]), .12)
            self.assertGreater(float(filas[0]["intercambiar_s"]), 1)
            self.assertTrue((ruta/"index.html").is_file())
            for nombre in ("vueltas.csv", "intervenciones.csv", "mensajes.csv", "sensores.csv", "estado.json"):
                self.assertTrue((ruta/nombre).is_file(), nombre)

    def test_registra_pit_frustrado_sin_tiempo_de_salida(self):
        with TemporaryDirectory(dir=Path.cwd()) as tmp:
            ruta = Path(tmp) / "tanda"
            b = Circuito()
            c = b.carrera(registro=RegistroTanda(ruta, "laboratorio"))
            with patch.object(b, "estado_estacion", return_value="OFFLINE"), self.assertRaises(FalloDeCarrera):
                c.ejecutar(1)
            self.assertTrue(b.frenado)
            with (ruta/"pits.csv").open(newline="") as archivo:
                fila = next(csv.DictReader(archivo))
            self.assertEqual(fila["origen"], "laboratorio")
            self.assertFalse(fila["duracion_s"])
            self.assertFalse(fila["en_10s"])
            self.assertIn("ESPERANDO", fila["error"])
