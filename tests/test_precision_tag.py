"""Precisión de la pose del tag frente a cinta."""
import csv
import io
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app_equipo.geometria import PoseDock
from roscar.herramientas import precision_tag as pt


def filas(errores_mm=(2, 3, 1), err_deg=.5, condiciones=("luz", "ventana"), n=12):
    out = []
    for i in range(n):
        e = errores_mm[i % len(errores_mm)]
        out.append(dict(estacion="2", condicion=condiciones[i % len(condiciones)], ref_dx_mm=str(10 * i), ref_dy_mm="0",
                        ref_dth_deg="0", med_dx_mm=str(10 * i + e), med_dy_mm="0", med_dth_deg=str(err_deg),
                        n="10", sx_mm=".5", sy_mm=".4", sth_deg=".1"))
    return out


class PrecisionTest(unittest.TestCase):
    def test_pose_buena_es_suficiente_y_sin_avisos(self):
        r = pt.analizar(filas())
        self.assertTrue(r["suficiente"])
        self.assertAlmostEqual(r["sesgo_dx_mm"], 2.0, delta=.3)
        self.assertAlmostEqual(r["pos_max_mm"], 3.0)
        self.assertEqual(pt.avisos(r), [])

    def test_error_grande_o_pocas_poses_avisan(self):
        r = pt.analizar(filas(errores_mm=(15,), condiciones=("luz",), n=4))
        self.assertFalse(r["suficiente"])
        texto = " ".join(pt.avisos(r))
        self.assertIn("una condición", texto)
        self.assertIn("solo 4 poses", texto)
        self.assertIn("error p95", texto)

    def test_el_angulo_cruza_180(self):
        f = filas(n=10)
        for x in f:
            x["ref_dth_deg"], x["med_dth_deg"] = "179", "-179"
        self.assertAlmostEqual(pt.analizar(f)["ang_max_deg"], 2.0)

    def test_sesion_pide_referencia_y_guarda_la_media(self):
        textos = iter(["mal", "12 -5 1,5", "q"])
        with TemporaryDirectory() as d, redirect_stdout(io.StringIO()):
            ruta = Path(d) / "p.csv"
            pt.sesion(lambda n: [PoseDock(.012, -.005, 1.5)] * n, lambda _: next(textos), pt.escritor(ruta), 2, "luz", 5)
            leidas = list(csv.DictReader(open(ruta, encoding="utf-8")))
        self.assertEqual(len(leidas), 1)
        self.assertEqual((leidas[0]["med_dx_mm"], leidas[0]["ref_dy_mm"], leidas[0]["n"]), ("12.0", "-5.0", "5"))

    def test_analizar_desde_la_linea_de_comandos(self):
        with TemporaryDirectory() as d, redirect_stdout(io.StringIO()) as salida:
            ruta = Path(d) / "p.csv"
            with open(ruta, "w", encoding="utf-8", newline="") as archivo:
                w = csv.DictWriter(archivo, fieldnames=pt.CAMPOS)
                w.writeheader()
                for f in filas():
                    w.writerow({**{c: "" for c in pt.CAMPOS}, **f})
            codigo = pt.main(["analizar", str(ruta)])
        self.assertEqual(codigo, 0)
        self.assertIn("12 poses", salida.getvalue())

    def test_sin_poses_se_rechaza(self):
        with self.assertRaises(ValueError):
            pt.analizar([])


if __name__ == "__main__":
    unittest.main()
