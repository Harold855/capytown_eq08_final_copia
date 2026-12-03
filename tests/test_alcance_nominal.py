import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    from jetcobot.alcance_nominal import Cadena, casos_tolerancia, cuna_en_base
except ImportError:  # numpy es opcional (requirements-vision.txt)
    np = None

from app_equipo.geometria import Mesa, PoseDock, Punto

# Brazo de juguete: seis giros sobre z separados 0,1 m en z. Solo comprueba el lector de URDF y la FK.
URDF = """<robot name="r"><link name="b"/>""" + "".join(
    f'<link name="l{i}"/><joint name="j{i}" type="revolute"><parent link="{"b" if i == 1 else f"l{i-1}"}"/>'
    f'<child link="l{i}"/><origin xyz="0 0 0.1" rpy="0 0 0"/><axis xyz="0 0 1"/>'
    f'<limit lower="-3" upper="3" effort="1" velocity="1"/></joint>' for i in range(1, 7)) + "</robot>"


@unittest.skipIf(np is None, "numpy no instalado")
class AlcanceTest(unittest.TestCase):
    def test_cuna_igual_que_la_estrategia(self):
        dock, cuna = (0.29, 0.01, -90.0), (0.0, -0.11, -0.048)
        mesa = Mesa(Punto(*dock[:2], 0.0, dock[2]), Punto(*cuna, 0.0), Punto(0.1, 0, 0.1, 0), 0.1, (), ())
        for dx, dy, dth in casos_tolerancia():
            esperado = mesa.cuna(PoseDock(dx, dy, dth))
            obtenido = cuna_en_base(dock, cuna, dx, dy, dth)
            np.testing.assert_allclose(obtenido, [esperado.x, esperado.y, esperado.z], atol=1e-12)

    def test_casos_cubren_el_circulo_y_el_giro(self):
        casos = casos_tolerancia()
        self.assertEqual(len(casos), 27)
        self.assertTrue(all(np.hypot(dx, dy) <= 0.04 + 1e-12 and abs(t) <= 6 for dx, dy, t in casos))

    def test_lee_cadena_y_fk(self):
        with tempfile.TemporaryDirectory() as d:
            ruta = Path(d) / "r.urdf"
            ruta.write_text(URDF)
            cadena = Cadena(ruta, "b", "l6")
            p, eje = cadena.fk(np.zeros(6), 0.05)
            np.testing.assert_allclose(p, [0, 0, 0.65], atol=1e-12)
            np.testing.assert_allclose(eje, [0, 0, 1], atol=1e-12)
            p, eje = cadena.fk(np.zeros(6), 0.05, "x")
            np.testing.assert_allclose(p, [0.05, 0, 0.6], atol=1e-12)
            np.testing.assert_allclose(eje, [1, 0, 0], atol=1e-12)
            p, eje = cadena.fk(np.zeros(6), 0.05, "-x")
            np.testing.assert_allclose(p, [-0.05, 0, 0.6], atol=1e-12)


if __name__ == "__main__":
    unittest.main()
