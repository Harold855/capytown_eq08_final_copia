"""Los cinco CSV del reto, el estado del tablero y la agregación por vuelta."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from banco.tanda import Circuito
from roscar.registro import ARCHIVOS, RegistroTanda


def leer(ruta):
    with open(ruta, encoding="utf-8", newline="") as archivo:
        return list(csv.DictReader(archivo))


class EvidenciaCsvTest(unittest.TestCase):
    def tanda(self, d, vueltas=2):
        ruta = Path(d) / "t"
        circuito = Circuito()
        reg = RegistroTanda(ruta, "banco", pared=lambda: 1_764_000_000., reloj=circuito.reloj)
        circuito.carrera(registro=reg).ejecutar(vueltas)
        return ruta, reg

    def test_los_cinco_csv_existen_con_su_encabezado(self):
        with TemporaryDirectory() as d:
            ruta, _ = self.tanda(d)
            for nombre, campos in ARCHIVOS.items():
                with open(ruta / nombre, encoding="utf-8") as archivo:
                    self.assertEqual(next(csv.reader(archivo)), list(campos), nombre)
        self.assertEqual(len(ARCHIVOS), 5)

    def test_pits_incluye_pieza_errores_y_marcas_de_pared(self):
        with TemporaryDirectory() as d:
            ruta, _ = self.tanda(d, 1)
            filas = leer(ruta / "pits.csv")
        self.assertEqual([(f["pieza_trae"], f["pieza_dejo"]) for f in filas], [("", "A"), ("A", "B"), ("B", "C"), ("C", "")])
        self.assertGreater(float(filas[1]["error_antes_m"]), 0)
        self.assertLess(float(filas[1]["error_despues_m"]), float(filas[1]["error_antes_m"]))
        self.assertGreaterEqual(float(filas[0]["llegada_ts"]), 1_764_000_000.)
        self.assertGreater(float(filas[0]["salida_ts"]), float(filas[0]["llegada_ts"]))

    def test_vueltas_tiene_cuatro_sectores_que_suman_la_vuelta(self):
        with TemporaryDirectory() as d:
            ruta, _ = self.tanda(d, 2)
            filas = leer(ruta / "vueltas.csv")
        self.assertEqual([f["vuelta"] for f in filas], ["1", "2"])
        for f in filas:
            sectores = [float(f[f"s{i}_s"]) for i in range(1, 5)]
            self.assertAlmostEqual(sum(sectores), float(f["tiempo_s"]), places=6)
            self.assertAlmostEqual(float(f["fin_ts"]) - float(f["inicio_ts"]), float(f["tiempo_s"]), places=6)
            self.assertEqual((f["valida"], f["intervenciones"]), ("True", "0"))

    def test_intervenciones_se_cuentan_en_su_vuelta(self):
        with TemporaryDirectory() as d:
            reg = RegistroTanda(Path(d) / "t", "banco", pared=lambda: 100.)
            reg.intervencion("software", "web", "reinicio de nodo", ts=130.)
            self.assertEqual(leer(Path(d) / "t" / "intervenciones.csv")[0]["origen"], "web")
            with self.assertRaises(ValueError):
                reg.intervencion("fisica", "otro", "x")
            self.assertEqual(json.loads((Path(d) / "t" / "estado.json").read_text())["intervenciones"], 1)

    def test_intervencion_declarada_por_otra_herramienta_cuenta_en_la_vuelta(self):
        from roscar.herramientas import declarar_intervencion as di
        with TemporaryDirectory() as d:
            circuito = Circuito()
            ruta = Path(d) / "t"
            reg = RegistroTanda(ruta, "banco", pared=lambda: 1_764_000_000., reloj=circuito.reloj)
            di.declarar(ruta, "software", "web", "reinicié el nodo de visión", ts=1_764_000_010.)
            di.declarar(ruta, "fisica", "juez", "tocaron el carro", ts=1_764_000_020.)
            circuito.carrera(registro=reg).ejecutar(1)
            fila = leer(ruta / "vueltas.csv")[0]
            estado = json.loads((ruta / "estado.json").read_text())
            with self.assertRaises(ValueError):
                di.declarar(ruta, "magia", "web", "x")
            with self.assertRaises(FileNotFoundError):
                di.declarar(Path(d) / "no_existe", "web", "web", "x")
        self.assertEqual(fila["intervenciones"], "2")

    def test_mensajes_se_guardan_y_alimentan_el_estado(self):
        with TemporaryDirectory() as d:
            ruta = Path(d) / "t"
            reg = RegistroTanda(ruta, "banco")
            reg.mensaje("rx", "granprix/carrera/bandera", {"bandera": "roja"})
            reg.mensaje("rx", "granprix/eq08/turno", {"autorizado": True})
            reg.mensaje("rx", "granprix/estacion/2/estado", {"estado": "ESPERANDO"})
            reg.mensaje("tx", "granprix/eq08/telemetria", {"pose": {"x": 1.}, "velocidad": .1})
            with self.assertRaises(ValueError):
                reg.mensaje("xx", "t", {})
            filas = leer(ruta / "mensajes.csv")
            estado = json.loads((ruta / "estado.json").read_text())
        self.assertEqual([f["direccion"] for f in filas], ["rx", "rx", "rx", "tx"])
        self.assertEqual(json.loads(filas[0]["carga"]), {"bandera": "roja"})
        self.assertEqual((estado["bandera"], estado["autorizado"], estado["estaciones"]["2"]["estado"]),
                         ("roja", True, "ESPERANDO"))
        self.assertEqual(estado["telemetria"]["velocidad"], .1)

    def test_estado_refleja_la_ultima_pieza_y_las_escalas(self):
        with TemporaryDirectory() as d:
            ruta, _ = self.tanda(d, 1)
            estado = json.loads((ruta / "estado.json").read_text())
        self.assertEqual(estado["fase"], "FIN")
        self.assertEqual(estado["vueltas_cerradas"], 1)
        self.assertIn("cd", estado)
        self.assertEqual(estado["estaciones"]["2"]["pit_s"] > 0, True)

    def test_sensores_aceptan_filas_parciales(self):
        with TemporaryDirectory() as d:
            reg = RegistroTanda(Path(d) / "t", "banco")
            reg.sensor(dict(ts=1., x=0., y=0., th_deg=0., v=.1, w=0.))
            fila = leer(Path(d) / "t" / "sensores.csv")[0]
        self.assertEqual((fila["v"], fila["ax"], fila["bateria"]), ("0.1", "", ""))


if __name__ == "__main__":
    unittest.main()
