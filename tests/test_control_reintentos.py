import unittest
from unittest.mock import patch

import control_reintentos as cr


class Brazo:
    def __init__(self, lecturas):
        self.lecturas = list(lecturas)
        self.ordenes = 0

    def get_angles(self):
        return self.lecturas.pop(0)

    def send_angle(self, *_):
        self.ordenes += 1
        return 1


class ReintentosTest(unittest.TestCase):
    def setUp(self):
        patch.object(cr, "sleep", lambda _: None).start()
        self.addCleanup(patch.stopall)

    def test_reintenta_lecturas_vacias_hasta_tres_veces(self):
        b = cr.Reintentos(Brazo([[], None, [1, 2]]))
        self.assertEqual(b.get_angles(), [1, 2])
        b = cr.Reintentos(Brazo([[], -1, None]))
        self.assertIsNone(b.get_angles())      # tras 3 intentos devuelve la última (vacía): lo decide quien llama

    def test_las_ordenes_nunca_se_repiten(self):
        base = Brazo([])
        cr.Reintentos(base).send_angle(1, 2, 3)
        self.assertEqual(base.ordenes, 1)

    def test_lectura_valida_no_se_repite(self):
        b = cr.Reintentos(Brazo([[0, 0]]))
        self.assertEqual(b.get_angles(), [0, 0])


if __name__ == "__main__":
    unittest.main()
