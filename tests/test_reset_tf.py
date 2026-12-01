"""Reset real map → odom: transformación pura y publicador TF contra un tf2 sustituto."""
from math import atan2, cos, degrees, radians, sin
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

try:  # antes de parchear sys.modules (numpy no admite una segunda carga)
    import cv2, numpy  # noqa: E401
except ModuleNotFoundError:
    pass
from banco.tanda import Reloj
from roscar.nucleo.navegacion import Marco
from roscar.nucleo.reset import coincide, en_mapa, mapa_odom


class ResetPuroTest(unittest.TestCase):
    def test_la_transformacion_reproduce_la_pose_medida(self):
        for mapa, odom in [(Marco(1, 2, 30), Marco(.4, -.2, 5)), (Marco(-3, .5, 179), Marco(2, 2, -170)),
                           (Marco(0, 0, 0), Marco(0, 0, 0)), (Marco(2, 1, -90), Marco(10, -4, 90))]:
            t = mapa_odom(mapa, odom)
            self.assertTrue(coincide(en_mapa(t, odom), mapa, 1e-9, 1e-9), (mapa, odom))

    def test_con_odometria_igual_al_mapa_la_transformacion_es_identidad(self):
        t = mapa_odom(Marco(1, 2, 30), Marco(1, 2, 30))
        self.assertTrue(coincide(t, Marco(0, 0, 0), 1e-9, 1e-9))

    def test_el_siguiente_movimiento_parte_de_la_pose_corregida(self):
        odom = Marco(.5, .5, 10)
        t = mapa_odom(Marco(2, 1, 40), odom)
        despues = Marco(odom.x + .1 * cos(radians(10)), odom.y + .1 * sin(radians(10)), 10)
        esperado = Marco(2 + .1 * cos(radians(40)), 1 + .1 * sin(radians(40)), 40)
        self.assertTrue(coincide(en_mapa(t, despues), esperado, 1e-9, 1e-9))


class Msg(SimpleNamespace):
    pass


def transformada():
    return Msg(header=Msg(stamp=None, frame_id="", child_frame_id=""),
               child_frame_id="", transform=Msg(translation=Msg(x=0, y=0, z=0), rotation=Msg(x=0, y=0, z=0, w=1)))


class PublicadorTfTest(unittest.TestCase):
    def montar(self, componer=True, verificar=True):
        """El buffer sustituto compone map → odom (lo publicado) con odom → base_link fijo."""
        self.odom = Marco(.5, -.2, 20)
        enviados = []
        publicador = Msg(sendTransform=enviados.append)

        class Buffer:
            def lookup_transform(buf, mapa, base, tiempo):
                if not componer or not enviados:
                    raise RuntimeError("sin cadena")
                m = enviados[-1]
                t = Marco(m.transform.translation.x, m.transform.translation.y,
                          degrees(2 * atan2(m.transform.rotation.z, m.transform.rotation.w)))
                p = en_mapa(t, self.odom)
                return Msg(transform=Msg(translation=Msg(x=p.x, y=p.y),
                                         rotation=Msg(z=sin(radians(p.rumbo) / 2), w=cos(radians(p.rumbo) / 2))))
        modulos = {"tf2_ros": Msg(TransformBroadcaster=lambda n: publicador, Buffer=Buffer,
                                  TransformListener=lambda b, n: None),
                   "geometry_msgs": Msg(), "geometry_msgs.msg": Msg(TransformStamped=transformada),
                   "rclpy": Msg(), "rclpy.time": Msg(Time=lambda: 0)}
        nodo = Mock()
        nodo.get_clock.return_value.now.return_value.to_msg.return_value = "t"
        reloj = Reloj()
        with patch.dict(sys.modules, modulos):
            from roscar.adaptador_ros.tf_mapa_odom import PublicadorMapaOdom
            pub = PublicadorMapaOdom(nodo, {"mapa": "map", "odom": "odom", "base": "base_link"},
                                     verificar=verificar, reloj=reloj, esperar=reloj.paso)
        return pub, enviados, nodo

    def test_aplica_el_reset_y_lo_confirma_con_el_arbol_tf(self):
        pub, enviados, nodo = self.montar()
        nodo.create_timer.assert_called_once()
        self.assertTrue(pub.aplicar(Marco(2, 1, 40), self.odom))
        m = enviados[-1]
        self.assertEqual((m.header.frame_id, m.child_frame_id), ("map", "odom"))
        self.assertTrue(coincide(pub.transformada, mapa_odom(Marco(2, 1, 40), self.odom), 1e-9, 1e-9))

    def test_si_el_arbol_no_compone_la_pose_no_se_confirma(self):
        pub, _, _ = self.montar(componer=False)
        self.assertFalse(pub.aplicar(Marco(2, 1, 40), self.odom, plazo_s=.3))

    def test_sin_verificacion_basta_con_publicar(self):
        pub, enviados, _ = self.montar(verificar=False)
        self.assertTrue(pub.aplicar(Marco(2, 1, 40), self.odom))
        self.assertEqual(len(enviados), 1)


if __name__ == "__main__":
    unittest.main()
