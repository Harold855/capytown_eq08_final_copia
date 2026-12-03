import json
from pathlib import Path
import unittest

from jetcobot import presupuesto_pit as pp

RAIZ = Path(__file__).resolve().parents[1]
DATOS = json.loads((RAIZ / "plantillas/presupuesto_pit.json").read_text())


class PresupuestoTest(unittest.TestCase):
    def test_conteo_sale_de_la_estrategia_real(self):
        self.assertEqual(pp.operaciones(), {1: (7, 1, 1), 2: (13, 2, 2), 3: (13, 2, 2), 4: (7, 1, 1)})
        self.assertEqual(sum(c for _, c, _ in pp.operaciones().values()) * 4, 24)      # 24 manipulaciones en 4 vueltas

    def test_pinza_y_hueco_restante_con_lo_medido(self):
        f = {x["estacion"]: x for x in pp.presupuesto(DATOS)}
        self.assertAlmostEqual(f[2]["pinza_media_s"], 2 * 1.936 + 2 * 1.3384)
        self.assertAlmostEqual(f[2]["pinza_max_s"], 2 * 1.936 + 2 * 1.604)
        self.assertAlmostEqual(f[2]["queda_max_s"], 10 - f[2]["pinza_max_s"])
        self.assertIsNone(f[2]["mover_max_por_movimiento_s"])            # faltan los otros tiempos: no se inventan
        self.assertNotIn("total_s", f[2])
        self.assertTrue(all(x["cierre_medido_con"].startswith("vacío") for x in f.values()))

    def test_reserva_insuficiente_se_avisa_solo_donde_corresponde(self):
        f = {x["estacion"]: x for x in pp.presupuesto(DATOS, 4.0)}
        self.assertEqual(f[1]["avisos"], [])
        self.assertTrue(any("reserva_s" in a for a in f[2]["avisos"]))
        self.assertEqual(pp.main(["--reserva-moveit", "4"]), 1)
        self.assertEqual(pp.main(["--reserva-moveit", "8"]), 0)

    def test_con_todos_los_tiempos_da_el_total_y_el_maximo_por_movimiento(self):
        d = {**DATOS, "t_mover_s": 0.3, "otros_s": {"freno": .5, "acople": 1., "solicitud_y_respuesta": .5, "arranque": .3}}
        f = {x["estacion"]: x for x in pp.presupuesto(d)}
        self.assertAlmostEqual(f[2]["total_s"], f[2]["pinza_max_s"] + 13 * .3 + 2.3)
        self.assertTrue(any("total" in a for a in f[2]["avisos"]))           # 7,1 + 3,9 + 2,3 = 13,3 > 10
        self.assertAlmostEqual(f[2]["mover_max_por_movimiento_s"], (10 - f[2]["pinza_max_s"] - 2.3) / 13)
        self.assertEqual(f[1]["avisos"], [])

    def test_cierre_con_pieza_medido_sustituye_al_vacio(self):
        d = json.loads(json.dumps(DATOS))
        d["pinza"]["cerrar_con_pieza_s"] = {"media": 2.5, "max": 3.0, "fuente": "J11"}
        f = {x["estacion"]: x for x in pp.presupuesto(d)}
        self.assertEqual(f[1]["cierre_medido_con"], "pieza")
        self.assertAlmostEqual(f[1]["pinza_max_s"], 3.0 + 1.604)


if __name__ == "__main__":
    unittest.main()
