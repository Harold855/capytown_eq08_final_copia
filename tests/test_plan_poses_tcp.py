import json
from pathlib import Path
import unittest

from jetcobot import plan_poses_tcp as pl

RAIZ = Path(__file__).resolve().parents[1]
LIM = json.loads((RAIZ / "configuracion/jetcobot.json").read_text())["limites_articulares_deg"]
INICIO = [2.72, 0.08, -0.61, -1.14, -0.08, -44.2]


class PlanTest(unittest.TestCase):
    def test_estrella_completa_desde_la_pose_del_laboratorio(self):
        pasos, poses, avisos = pl.plan(INICIO, LIM)
        self.assertEqual((len(pasos), len(poses), avisos), (12, 13, []))
        for j in range(6):
            self.assertGreaterEqual(max(q[j] for q in poses) - min(q[j] for q in poses), 15)
        self.assertTrue(all("--amplio" in s["comando"] and "--zona-segura" in s["comando"] for s in pasos))
        self.assertEqual(len({s["nombre"] for s in pasos}), 12)

    def test_respeta_el_margen_y_avisa_si_no_alcanza(self):
        _, poses, avisos = pl.plan([0, 0, 0, 0, 150, 0], LIM)       # J5 a 150°: +18° queda fuera de 165° − 5°
        self.assertTrue(any("J5 +18" in a for a in avisos))
        for q in poses:
            for v, (a, b) in zip(q, LIM):
                self.assertTrue(a + 5 <= v <= b - 5)
        with self.assertRaises(ValueError):
            pl.plan([0, 0, 0, 0, 163, 0], LIM)
        for amp in (10, 31):
            with self.assertRaises(ValueError):
                pl.plan(INICIO, LIM, amp)
        _, _, a2 = pl.plan([0.] * 6, [[-20, 20]] * 6, 18)             # sin margen en ningún sentido
        self.assertTrue(a2)

    def test_cli_no_sobrescribe_y_devuelve_estado(self):
        import tempfile
        d = Path(tempfile.mkdtemp()) / "plan.json"
        args = ["--inicio", *map(str, INICIO), "--config", str(RAIZ / "configuracion/jetcobot.json"), "--salida", str(d)]
        self.assertEqual(pl.main(args), 0)
        self.assertEqual(len(json.loads(d.read_text())["pasos"]), 12)
        with self.assertRaises(FileExistsError):
            pl.main(args)


try:
    import numpy as np
    from scipy.optimize import least_squares  # noqa: F401
except ModuleNotFoundError:
    np = None


@unittest.skipIf(np is None, "Instalar numpy y scipy")
class IdentificabilidadTest(unittest.TestCase):
    def test_con_ruido_pequeno_el_ajuste_recupera_el_tcp(self):
        from tests.test_ajustar_tcp import AjusteTest
        t = AjusteTest("test_recupera_tcp_y_convencion_ros")
        t.setUp()
        _, poses, _ = pl.plan(INICIO, LIM)
        rng = np.random.default_rng(3)
        c = t.at.rotacion_firmware(-90., 0, -90., "zyx")
        muestras = []
        for q in poses:
            T = t.at.fk(t.cadena, np.array(q))
            pos = (T[:3, 3] + T[:3, :3] @ np.array([.017, 0, 0])) * 1000 + rng.normal(0, .1, 3)
            ang = np.array(t.descomponer(T[:3, :3] @ c, "zyx")) + rng.normal(0, .1, 3)
            muestras.append({"angulos_deg": (np.array(q) + rng.normal(0, .1, 6)).tolist(), "coords": [*pos.tolist(), *ang.tolist()]})
        r = t.at.ajustar(muestras, t.cadena)
        self.assertEqual(r["avisos"], [])
        np.testing.assert_allclose(r["posicion"]["tcp_y_base"]["tcp_en_enlace_mm"], [17, 0, 0], atol=2)
        self.assertEqual(r["convenciones"][0]["orden"], "zyx")


if __name__ == "__main__":
    unittest.main()
