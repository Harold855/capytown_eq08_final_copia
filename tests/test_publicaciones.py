"""Tópicos de evidencia (/tag/pose, /pit/*) y mensajes/sensores del adaptador, con ROS sustituto."""
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

try:  # antes de parchear sys.modules (numpy no admite una segunda carga)
    import cv2, numpy  # noqa: E401
except ModuleNotFoundError:
    pass
from app_equipo.geometria import PoseDock
from banco.tanda import Circuito, Reloj


class Msg(SimpleNamespace):
    pass


def PoseStamped():
    return Msg(header=Msg(stamp=None, frame_id=""),
               pose=Msg(position=Msg(x=0, y=0, z=0), orientation=Msg(x=0, y=0, z=0, w=1)))


MODULOS = {"geometry_msgs.msg": Msg(PoseStamped=PoseStamped), "std_msgs.msg": Msg(String=lambda: Msg(data=""))}


class PublicacionesTest(unittest.TestCase):
    def montar(self):
        nodo = Mock()
        pubs = {}
        nodo.create_publisher.side_effect = lambda tipo, topico, n: pubs.setdefault(topico, Mock())
        with patch.dict(sys.modules, MODULOS):
            from roscar.adaptador_ros.publicaciones import PublicacionesEvidencia
            return PublicacionesEvidencia(nodo), pubs

    def test_tag_pose_lleva_la_pose_en_el_marco_del_dock(self):
        p, pubs = self.montar()
        p.tag_pose(3, PoseDock(.02, -.01, 90.))
        m = pubs["/tag/pose"].publish.call_args.args[0]
        self.assertEqual((m.header.frame_id, m.pose.position.x, m.pose.position.y), ("dock_3", .02, -.01))
        self.assertAlmostEqual(m.pose.orientation.z, 2 ** -.5)

    def test_un_pit_completado_publica_medicion_y_calibracion(self):
        p, pubs = self.montar()
        b = Circuito()
        b.carrera(registro=p.escuchar).ejecutar(1)
        self.assertEqual(pubs["/pit/medicion"].publish.call_count, 4)
        medicion = json.loads(pubs["/pit/medicion"].publish.call_args.args[0].data)
        calibracion = json.loads(pubs["/pit/calibracion"].publish.call_args.args[0].data)
        self.assertEqual((medicion["estacion"], set(medicion["antes"])), (4, {"dx", "dy", "dth"}))
        self.assertEqual(set(calibracion), {"vuelta", "estacion", "cd", "ca"})

    def test_otros_eventos_no_publican(self):
        p, pubs = self.montar()
        p.escuchar({"evento": "freno_confirmado"})
        pubs["/pit/medicion"].publish.assert_not_called()


if __name__ == "__main__":
    unittest.main()
