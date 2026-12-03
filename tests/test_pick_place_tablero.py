import json
import sys
import unittest
from pathlib import Path

from jetcobot import pick_place_tablero as pp

RAIZ = Path(__file__).resolve().parents[1]
LIM = json.loads((RAIZ / "configuracion/jetcobot.json").read_text())["limites_articulares_deg"]


def datos(**cambios):
    q = lambda *d: [10. + x for x in d] + [0.] * (6 - len(d))
    poses = {n: {"angulos_deg": q(i * 5, i * 3), "coords": [200., 0., 150. - i * 10, -180, 0, 0]} for i, n in enumerate(pp.ORDEN)}
    return {"origen": "R", "destino": "2", "cubo_mm": 25, "velocidad_deg_s": 20., "poses": poses, **cambios}


class Dry(unittest.TestCase):
    def test_la_plantilla_sin_rellenar_solo_tiene_pendientes(self):
        d = json.loads((RAIZ / "plantillas/j12_poses.json").read_text())
        errores, pendientes, pasos, estimado = pp.revisar(d, LIM)
        self.assertEqual(errores, [])
        self.assertGreaterEqual(len(pendientes), 8)
        self.assertIsNone(estimado)
        self.assertEqual(pp.main([str(RAIZ / "plantillas/j12_poses.json")]), 0)

    def test_secuencia_correcta_y_estimacion(self):
        e, p, pasos, est = pp.revisar(datos(), LIM)
        self.assertEqual((e, p), ([], []))
        self.assertEqual([s["detalle"] for s in pasos if s["tipo"] == "pinza"], ["abrir", "cerrar", "abrir"])
        self.assertGreater(est, 0)

    def test_errores(self):
        d = datos()
        d["poses"]["P3_aprox_destino"]["angulos_deg"][0] = 170       # fuera de margen y salto grande
        textos = " ".join(pp.revisar(d, LIM)[0])
        self.assertIn("fuera del margen", textos)
        self.assertIn("salto", textos)
        d = datos()
        d["poses"]["P2_agarre"]["coords"][0] = 230.                  # bajada con X distinto
        self.assertIn("vertical", " ".join(pp.revisar(d, LIM)[0]))
        d = datos()
        del d["poses"]["P4_deposito"]
        self.assertIn("falta la pose", " ".join(pp.revisar(d, LIM)[0]))
        self.assertTrue(pp.revisar(datos(velocidad_deg_s=-1), LIM)[0])

    def test_no_toca_el_hardware(self):
        self.assertNotIn("pymycobot", sys.modules)
        self.assertFalse(hasattr(pp, "abrir_brazo"))


if __name__ == "__main__":
    unittest.main()
