"""Resumen de pits.csv."""
import contextlib
import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from banco.tanda import Circuito
from roscar.herramientas import resumen
from roscar.registro import RegistroTanda


class ResumenTest(unittest.TestCase):
    def tanda(self, carpeta):
        b = Circuito()
        b.carrera(registro=RegistroTanda(Path(carpeta) / "t", "banco")).ejecutar(2)
        return Path(carpeta) / "t" / "pits.csv"

    def test_resume_una_tanda_del_banco(self):
        with TemporaryDirectory() as d:
            r = resumen.resumir(resumen.leer([self.tanda(d)]))
        self.assertEqual(r["pits"], 8)
        self.assertEqual(r["fallidos"], [])
        self.assertEqual(sorted(r["estaciones"]), [1, 2, 3, 4])
        e2 = r["estaciones"][2]
        self.assertEqual((e2["pits"], e2["fuera_de_10s"], e2["sin_reset"]), (2, 0, 0))
        self.assertGreater(e2["reserva_s_sugerida"], e2["fases"]["intercambiar_s"]["max"])
        self.assertLess(e2["reserva_s_sugerida"], 10)

    def test_presupuesto_sugerido_suma_y_avisa_si_no_cabe(self):
        filas = [{"acoplar_s": "2", "esperar_s": "1", "intercambiar_s": "5", "confirmar_s": ".5", "salir_s": ".2"}]
        r = resumen.presupuesto_sugerido(filas)
        self.assertEqual(r["presupuesto_fases_s"]["intercambiar"], 5.75)
        self.assertEqual(r["suma_s"], 10.0)
        self.assertTrue(r["cabe"])
        self.assertFalse(resumen.presupuesto_sugerido(filas, margen=1.5)["cabe"])
        self.assertEqual(resumen.presupuesto_sugerido([{"acoplar_s": ""}])["presupuesto_fases_s"], {})

    def test_percentil_con_pocos_datos_es_el_maximo(self):
        self.assertEqual(resumen.percentil([1, 5, 3], 95), 5)
        self.assertIsNone(resumen.percentil([], 95))

    def test_pit_fallido_y_datos_vacios(self):
        filas = [{"_tanda": "x", "vuelta": "1", "estacion": "2", "duracion_s": "", "error": "Acople agotado",
                  "intercambiar_s": "", "confirmar_s": "", "salir_s": "", "reset_confirmado": "", "rechazos_previos": "1"},
                 {"_tanda": "x", "vuelta": "2", "estacion": "2", "duracion_s": "10.4", "error": "",
                  "intercambiar_s": "5", "confirmar_s": ".1", "salir_s": ".1", "reset_confirmado": "False",
                  "rechazos_previos": "0"}]
        r = resumen.resumir(filas)
        e = r["estaciones"][2]
        self.assertEqual((e["pits"], e["medidos"], e["fuera_de_10s"], e["sin_reset"], e["rechazos"]), (2, 1, 1, 1, 1))
        self.assertEqual(r["fallidos"][0]["error"], "Acople agotado")
        with contextlib.redirect_stdout(io.StringIO()) as salida:
            resumen.imprimir(r)
        self.assertIn("FALLO vuelta 1 E2", salida.getvalue())


if __name__ == "__main__":
    unittest.main()
