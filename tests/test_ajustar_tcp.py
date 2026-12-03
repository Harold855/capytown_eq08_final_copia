"""Ajuste offline del TCP y la convención de ángulos con el URDF local y datos sintéticos."""
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    import numpy as np
except ModuleNotFoundError:
    np = None

RAIZ = Path(__file__).resolve().parents[1]
URDF = RAIZ / "modelo_jetcobot/jetcobot_description/urdf/jetcobot.urdf"


@unittest.skipIf(np is None, "Instalar numpy")
class AjusteTest(unittest.TestCase):
    def setUp(self):
        from jetcobot import ajustar_tcp as at
        from jetcobot.alcance_nominal import Cadena
        self.at, self.cadena = at, Cadena(URDF, "base_link", "6_Link")

    def sinteticas(self, n=10, p=(17., 0., 0.), b=(0., 0., 0.), c_rpy=(-90., 0., -90.), orden="zyx", semilla=1):
        """Lo que leería el firmware si su punto está en p (mm, marco 6_Link) y sus ejes son 6_Link·C."""
        rng = np.random.default_rng(semilla)
        c = self.at.rotacion_firmware(*c_rpy, "zyx")
        muestras = []
        for _ in range(n):
            q = rng.uniform(-60, 60, 6)
            t = self.at.fk(self.cadena, q)
            pos = (t[:3, 3] + t[:3, :3] @ (np.array(p) / 1000)) * 1000 + np.array(b)
            r = t[:3, :3] @ c
            angulos = self.descomponer(r, orden)
            muestras.append({"angulos_deg": q.round(3).tolist(), "coords": [*pos.round(3).tolist(), *angulos]})
        return muestras

    def descomponer(self, r, orden):
        """Ángulos (rx, ry, rz) tales que rotacion_firmware(rx, ry, rz, orden) = r (búsqueda numérica sencilla)."""
        try:
            from scipy.optimize import least_squares
        except ModuleNotFoundError:
            self.skipTest("Instalar scipy para generar datos sintéticos")
        f = lambda x: (self.at.rotacion_firmware(*x, orden) - r).ravel()
        mejor = min((least_squares(f, x0) for x0 in ([0, 0, 0], [90, 0, 90], [-90, 0, -90], [180, 0, 0])), key=lambda s: s.cost)
        return [float(v) for v in mejor.x]

    def test_recupera_tcp_y_convencion_ros(self):
        r = self.at.ajustar(self.sinteticas(), self.cadena)
        pos = r["posicion"]["tcp_y_base"]
        self.assertTrue(r["ok"], r["avisos"])
        np.testing.assert_allclose(pos["tcp_en_enlace_mm"], [17., 0., 0.], atol=.05)
        np.testing.assert_allclose(pos["desfase_base_mm"], [0, 0, 0], atol=.05)
        self.assertEqual(r["convenciones"][0]["orden"], "zyx")
        np.testing.assert_allclose(r["convenciones"][0]["C_rpy_deg"], [-90, 0, -90], atol=.1)
        self.assertGreater(r["convenciones"][1]["dispersion_deg"], 5)

    def test_fragmento_urdf_del_enlace_fijo(self):
        r = self.at.ajustar(self.sinteticas(), self.cadena)
        texto = self.at.fragmento_urdf(r["enlace_fijo"], "6_Link")
        self.assertIn('<parent link="6_Link"/>', texto)
        self.assertIn('<origin xyz="0.01700 0.00000 0.00000" rpy="-1.57080 0.00000 -1.57080"/>', texto)
        import xml.etree.ElementTree as ET
        ET.fromstring(f"<robot>{texto}</robot>")

    def test_detecta_otra_convencion_y_desfase_de_base(self):
        r = self.at.ajustar(self.sinteticas(orden="xzy", b=(3., -2., -26.)), self.cadena)
        self.assertEqual(r["convenciones"][0]["orden"], "xzy")
        np.testing.assert_allclose(r["posicion"]["tcp_y_base"]["desfase_base_mm"], [3, -2, -26], atol=.05)

    def test_pocas_poses_o_poco_variadas_no_concluyen(self):
        r = self.at.ajustar(self.sinteticas(n=3), self.cadena)
        self.assertFalse(r["ok"])
        self.assertTrue(any("al menos 8" in a for a in r["avisos"]))
        una = self.sinteticas(n=1)
        r = self.at.ajustar(una * 1, self.cadena)
        self.assertNotIn("tcp_y_base", r["posicion"])
        self.assertTrue(any("no se puede separar" in a for a in r["avisos"]))
        with self.assertRaises(ValueError):
            self.at.ajustar([], self.cadena)

    def test_carga_csv_de_control_articular_y_json_de_diagnostico_sin_duplicados(self):
        with TemporaryDirectory() as d:
            d = Path(d)
            with (d / "j06.csv").open("w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=["angulos_finales", "coords_finales"])
                w.writeheader()
                for k in range(3):
                    w.writerow({"angulos_finales": json.dumps([k, 0, 0, 0, 0, 0]), "coords_finales": json.dumps([1, 2, 3, 4, 5, k])})
                w.writerow({"angulos_finales": json.dumps([0, 0, 0, 0, 0, 0]), "coords_finales": json.dumps([1, 2, 3, 4, 5, 0])})
            (d / "diag.json").write_text(json.dumps({"angulos": {"ultima": [9] * 6}, "coords": {"ultima": [8] * 6}}))
            (d / "j05.json").write_text(json.dumps({"angulos_iniciales": [7] * 6, "coords_iniciales": [6] * 6,
                                                     "angulos_objetivo": [1] * 6, "muestras": []}))
            muestras = self.at.cargar([d / "j06.csv", d / "diag.json", d / "j05.json"])
        self.assertEqual(len(muestras), 5)

    def test_datos_reales_del_laboratorio_dan_aviso_de_poses_insuficientes(self):
        exp = RAIZ / "experimentos"
        muestras = self.at.cargar([exp / "jetcobot/J03_diagnostico.json", exp / "jetcobot/J05_04_joint1_v10.json",
                                   exp / "diagnostico_20261202_usb0.json"])
        r = self.at.ajustar(muestras, self.cadena)
        self.assertFalse(r["ok"])
        self.assertAlmostEqual(r["posicion"]["solo_tcp"]["tcp_en_enlace_mm"][0], 17., delta=1.)


if __name__ == "__main__":
    unittest.main()
