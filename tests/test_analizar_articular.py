import csv
import tempfile
from pathlib import Path
import unittest

from jetcobot import analizar_articular as an
from jetcobot.control_articular import CAMPOS


def fila(joint, v, sentido, inicial, objetivo, final, ti=.2, tr=1.2, otros=.1, llegada=True):
    return {"ciclo": 1, "joint": joint, "velocidad": v, "sentido": sentido, "inicial_deg": inicial, "objetivo_deg": objetivo,
            "final_deg": final, "delta_solicitado_deg": objetivo - inicial, "delta_real_deg": round(final - inicial, 3),
            "error_deg": round(final - objetivo, 3), "t_inicio_mov_s": ti, "t_reposo_s": tr, "resolucion_s": .07,
            "llegada": llegada, "otros_max_deg": otros, "angulos_finales": "[]", "coords_finales": "[]"}


def csv_de(filas):
    ruta = Path(tempfile.mkdtemp()) / "j.csv"
    with ruta.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        w.writerows(filas)
    return ruta


def ida_vuelta(j, v, n, delta=10., sesgo=.8, tr=1.2):
    out = []
    for _ in range(n):
        out.append(fila(j, v, "ida", 0., delta, delta - sesgo, tr=tr))
        out.append(fila(j, v, "vuelta", delta - sesgo, 0., -sesgo, tr=tr))
    return out


class AnalizarTest(unittest.TestCase):
    def test_estadisticas_por_articulacion_y_velocidad(self):
        r = an.analizar(an.leer([csv_de(ida_vuelta(1, 5, 6) + ida_vuelta(1, 10, 6, tr=.7) + ida_vuelta(2, 5, 2))]))
        j1 = r["articulaciones"][1]
        self.assertEqual(j1["movimientos"], 24)
        self.assertAlmostEqual(j1["error_max_abs_deg"], .8)
        self.assertEqual(j1["tolerancia_candidata_deg"], .8)
        self.assertAlmostEqual(j1["velocidades_api"][5]["sesgo_ida_deg"], -.8)
        self.assertAlmostEqual(j1["velocidades_api"][5]["sesgo_vuelta_deg"], -.8)
        self.assertAlmostEqual(j1["velocidades_api"][5]["velocidad_mediana_deg_s"], 9.6)   # mediana de 9,2 (ida) y 10 (vuelta) °/s
        self.assertGreater(j1["velocidades_api"][10]["velocidad_mediana_deg_s"], j1["velocidades_api"][5]["velocidad_mediana_deg_s"])
        self.assertAlmostEqual(j1["velocidades_api"][5]["velocidad_mediana_rad_s"], 9.6 * 3.141592653589793 / 180)

    def test_con_pocos_movimientos_no_se_propone_tolerancia(self):
        j2 = an.analizar(an.leer([csv_de(ida_vuelta(2, 5, 2))]))["articulaciones"][2]
        self.assertIsNone(j2["tolerancia_candidata_deg"])
        self.assertIn("insuficiente", j2["nota_tolerancia"])

    def test_la_tolerancia_cubre_el_peor_error_sin_aflojar(self):
        filas = ida_vuelta(3, 5, 6) + [fila(3, 5, "ida", 0, 10, 8.93)]       # error -1,07
        self.assertEqual(an.analizar(an.leer([csv_de(filas)]))["articulaciones"][3]["tolerancia_candidata_deg"], 1.1)

    def test_avisos_de_acople_y_de_no_llegada(self):
        filas = [fila(1, 5, "ida", 0, 10, 9, otros=2.5, llegada=False) for _ in range(12)]
        avisos = " ".join(an.analizar(an.leer([csv_de(filas)]))["avisos"])
        self.assertIn("otras articulaciones", avisos)
        self.assertIn("ningún movimiento llegó", avisos)

    def test_rechaza_csv_ajenos_y_vacios(self):
        ruta = Path(tempfile.mkdtemp()) / "x.csv"
        ruta.write_text("a,b\n1,2\n")
        with self.assertRaises(ValueError):
            an.leer([ruta])
        with self.assertRaises(ValueError):
            an.leer([csv_de([])])

    def test_cli_y_salida_json(self):
        salida = Path(tempfile.mkdtemp()) / "a.json"
        self.assertEqual(an.main([str(csv_de(ida_vuelta(1, 5, 6))), "--salida", str(salida)]), 0)
        self.assertTrue(salida.is_file())
        with self.assertRaises(FileExistsError):
            an.main([str(csv_de(ida_vuelta(1, 5, 6))), "--salida", str(salida)])


if __name__ == "__main__":
    unittest.main()
