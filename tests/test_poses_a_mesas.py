import json
import tempfile
import unittest
from pathlib import Path

from jetcobot import poses_a_mesas as pm


def mesas():
    return json.loads(Path("configuracion/mesas.json").read_text(encoding="utf-8"))


class PosesAMesas(unittest.TestCase):
    def test_plantilla_de_e1_no_pide_dock_ni_recepciones(self):
        n = list(pm.plantilla(1)["poses"])
        self.assertIn(pm.CUNA, n)
        self.assertIn("entrega4", n)
        self.assertNotIn("dock_en_base", n)
        self.assertNotIn("recepcion1", n)

    def test_importa_entrega_y_reposo_en_metros(self):
        d = mesas()
        poses = {"poses": {"entrega1": {"coords": [200, 50, 120, 0, 0, 10]}, "reposo": {"coords": [150, 0, 200, 0, 0, 0]},
                           "entrega2": {"coords": None}}}
        c, o = pm.importar(d, 1, poses)
        self.assertEqual(sorted(c), ["entrega1", "reposo"])
        self.assertEqual(o, [("entrega2", "sin enseñar")])
        self.assertAlmostEqual(d["E1"]["entregas"][0][0], 0.2, 5)
        self.assertAlmostEqual(d["E1"]["z_transito"], 0.2, 5)

    def test_la_cuna_exige_dock_y_confirmacion(self):
        d = mesas()
        poses = {"poses": {pm.CUNA: {"coords": [300, 0, 150, 0, 0, 0]}}}
        self.assertEqual(pm.importar(d, 1, poses)[0], [])
        self.assertIn("--dock-nominal", pm.importar(d, 1, poses)[1][0][1])
        self.assertIn("dock_en_base", pm.importar(d, 1, poses, True)[1][0][1])
        d["E1"]["dock_en_base"] = [0.25, 0.0, 0.0, 0.0, 0.0, 0.0]
        c, _ = pm.importar(d, 1, poses, True)
        self.assertEqual(c, ["cuna_en_carro"])
        self.assertAlmostEqual(d["E1"]["cuna_en_carro"][0], 0.05, 5)

    def test_no_sobrescribe_plantilla(self):
        with tempfile.TemporaryDirectory() as t:
            r = Path(t) / "p.json"
            self.assertEqual(pm.main(["plantilla", "1", str(r)]), 0)
            with self.assertRaises(SystemExit):
                pm.main(["plantilla", "1", str(r)])


if __name__ == "__main__":
    unittest.main()
