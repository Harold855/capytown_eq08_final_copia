import unittest

from roscar.nucleo.seguimiento import Seguimiento


class SeguimientoTest(unittest.TestCase):
    def test_rechazo_solo_con_historial_ordenado_e_intacto(self):
        ok = Seguimiento(2, 8, 0., "ESPERANDO")
        ok.actualizar("LIBRE")
        self.assertTrue(ok.resultado(1., False, None, True).rechazo_previo_verificado)
        self.assertFalse(ok.resultado(1., False, None, False).rechazo_previo_verificado)
        self.assertFalse(ok.resultado(1., False, "A", True).rechazo_previo_verificado)

    def test_transicion_intermedia_permanece_en_memoria(self):
        for estado in ("CAMBIANDO", "LISTA", "OFFLINE", None):
            seg = Seguimiento(2, 8, 0., "ESPERANDO")
            seg.actualizar(estado)
            seg.actualizar("ESPERANDO")
            self.assertFalse(seg.resultado(1., False, None, True).rechazo_previo_verificado)

    def test_inicio_sin_estado_impide_reenvio(self):
        seg = Seguimiento(2, 8, 0., None)
        seg.actualizar("ESPERANDO")
        self.assertFalse(seg.resultado(1., False, None, True).rechazo_previo_verificado)
