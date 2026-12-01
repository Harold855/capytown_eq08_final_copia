"""Criterio de convergencia física de la rúbrica."""
import io
from contextlib import redirect_stdout
import unittest

from banco.tanda import Circuito
from roscar.herramientas import convergencia as cv


def fila(v, e, antes, despues, cd, ca, origen="laboratorio"):
    return dict(origen=origen, vuelta=str(v), estacion=str(e), antes_dx=str(antes[0]), antes_dy=str(antes[1]), antes_dth=str(antes[2]),
                despues_dx=str(despues[0]), despues_dy=str(despues[1]), despues_dth=str(despues[2]), cd=str(cd), ca=str(ca))


def tanda(n=8, mejora=True, cd=None, ca=None):
    cd = cd or [1.05 + .1 / (i + 1) ** 3 for i in range(n)]
    ca = ca or [.95 - .1 / (i + 1) ** 3 for i in range(n)]
    return [fila(1 + i // 4, 1 + i % 4, (.06, .02, 8), (.01, .005, 1) if mejora else (.09, .03, 10), cd[i], ca[i]) for i in range(n)]


class ConvergenciaTest(unittest.TestCase):
    def test_cumple_con_mejora_y_escalas_estables(self):
        r = cv.analizar(tanda(n=10))
        self.assertTrue(r["cumple"], r)
        self.assertEqual(r["mejora"]["fraccion"], 1.0)
        self.assertEqual(r["cd"]["estado"], "converge")

    def test_no_cumple_si_el_error_no_baja(self):
        r = cv.analizar(tanda(n=10, mejora=False))
        self.assertFalse(r["cumple_mejora"])
        self.assertFalse(r["cumple"])

    def test_escalas_que_oscilan_no_convergen(self):
        r = cv.analizar(tanda(n=10, cd=[1., 1.1, 1.0, 1.1, 1.0, 1.1, 1.0, 1.1, 1.0, 1.1], ca=[.95] * 10))
        self.assertEqual(r["cd"]["estado"], "no converge")
        self.assertTrue(r["cumple_mejora"])
        self.assertFalse(r["cumple"])

    def test_pocos_puntos_son_insuficientes(self):
        self.assertEqual(cv.analizar(tanda(n=3))["cd"]["estado"], "insuficiente")

    def test_70_por_ciento_es_el_minimo(self):
        filas = tanda(n=10)
        for f in filas[:4]:  # 4 de 10 empeoran → 60 %
            f.update(despues_dx="0.12", despues_dy="0.0")
        r = cv.analizar(filas)
        self.assertAlmostEqual(r["mejora"]["fraccion"], .6)
        self.assertFalse(r["cumple_mejora"])

    def test_paradas_ya_dentro_se_cuentan_aparte(self):
        filas = tanda(n=10)
        for f in filas[:5]:
            f.update(antes_dx="0.005", antes_dy="0", antes_dth="0.5", despues_dx="0.006")
        m = cv.analizar(filas)["mejora"]
        self.assertEqual(m["paradas_fuera_de_tolerancia"], 5)
        self.assertEqual(m["fraccion_solo_fuera"], 1.0)
        self.assertEqual(m["fraccion"], .5)

    def test_los_datos_del_banco_no_prueban_convergencia_fisica(self):
        filas = tanda(n=10)
        filas[0]["origen"] = "banco"
        with self.assertRaisesRegex(ValueError, "banco"):
            cv.analizar(filas)
        cv.analizar(filas, incluir_banco=True)

    def test_sin_mediciones_se_rechaza(self):
        with self.assertRaises(ValueError):
            cv.analizar([{"origen": "laboratorio", "vuelta": "1", "estacion": "1"}])

    def test_imprime_resultado(self):
        with redirect_stdout(io.StringIO()) as s:
            cv.imprimir(cv.analizar(tanda(n=10)))
        self.assertIn("RESULTADO: cumple", s.getvalue())


if __name__ == "__main__":
    unittest.main()
