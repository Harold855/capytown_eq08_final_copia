import importlib.util
import math
import unittest
from pathlib import Path

ruta = Path(__file__).resolve().parents[1] / "carrito" / "herramientas" / "calcular_offset_cruz.py"
spec = importlib.util.spec_from_file_location("calcular_offset_cruz", ruta)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class OffsetCruz(unittest.TestCase):
    def test_lectura_cero_es_la_regla(self):
        self.assertEqual(m.offset_cruz((0, 0, 0), (12, -3, 5)), [12.0, -3.0, 5.0])

    def test_regla_cero_es_la_lectura(self):
        self.assertEqual(m.offset_cruz((4.5, -5.5, 0), (0, 0, 0)), [4.5, -5.5, 0.0])

    def test_coincide_con_el_marco_del_piloto(self):
        # Piloto._marco_tag(dock) = DOCK ∘ inv(cruz_desde_carro); con el carro en R, la pose global debe ser la misma
        # que DOCK ∘ inv(X) (la real).
        tag, regla = (4.5, -5.5, 11.3), (12.0, -3.0, 4.0)
        o = m.offset_cruz(tag, regla)

        def inv(p):
            c, s = math.cos(p[2]), math.sin(p[2])
            return (-(c * p[0] + s * p[1]), -(-s * p[0] + c * p[1]), -p[2])
        r = (tag[0] / 100, tag[1] / 100, math.radians(tag[2]))
        x = (regla[0] / 100, regla[1] / 100, math.radians(regla[2]))
        of = (o[0] / 100, o[1] / 100, math.radians(o[2]))
        real = inv(x)
        con_offset = m.componer(inv(of), r)
        for a, b in zip(real, con_offset):
            self.assertAlmostEqual(a, b, places=2)


if __name__ == "__main__":
    unittest.main()
