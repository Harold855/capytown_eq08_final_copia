"""PlanificadorMoveIt completo contra mensajes y servicios sustitutos con los campos reales (estrictos)."""
import json
from pathlib import Path
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from app_equipo.geometria import Punto
from tests import moveit_falso as mf

NOMBRES = [f"j{i}" for i in range(1, 7)]
CONFIG = {**json.loads((Path(__file__).resolve().parents[1] / "configuracion/moveit.json").read_text()),
          "grupo": "brazo", "base": "base_link", "tcp": "tcp", "articulaciones": NOMBRES,
          "objetos_requeridos": ["mesa"], "envolvente_adjunta": "pinza_pieza"}


def estado(q=(0.,) * 6):
    e = mf.RobotState()
    e.joint_state.name, e.joint_state.position = list(NOMBRES), list(q)
    adj = NS(object=NS(id="pinza_pieza"))
    e.attached_collision_objects = [adj]
    return e


def muestra(q, nanos):
    return NS(positions=list(q), time_from_start=NS(sec=0, nanosec=nanos), velocities=[.1] * 6, accelerations=[.1] * 6)


class Entorno:
    """Servidor MoveIt de juguete: valida los campos que el código rellena y responde con mensajes estrictos."""
    def __init__(self):
        self.q, self.llamadas, self.pasos = (0.,) * 6, [], []

    def escena(self, req):
        self.llamadas.append("escena")
        assert req.components.components & mf.PlanningSceneComponents.ROBOT_STATE
        r = mf.GetPlanningScene.Response()
        r.scene = NS(robot_state=estado(self.q), world=NS(collision_objects=[NS(id="mesa")]),
                     allowed_collision_matrix=NS(), link_padding=[], link_scale=[], fixed_frame_transforms=[])
        return r

    def ik(self, req):
        self.llamadas.append("ik")
        assert req.ik_request.avoid_collisions is True
        assert req.ik_request.group_name == "brazo" and req.ik_request.ik_link_name == "tcp"
        assert req.ik_request.pose_stamped.header.frame_id == "base_link"
        r = mf.GetPositionIK.Response()
        r.error_code.val = 1
        r.solution = estado((.2,) * 6)
        return r

    def validez(self, req):
        self.llamadas.append("validez")
        r = mf.GetStateValidity.Response()
        r.valid = True
        return r

    def tramo(self, req):
        self.llamadas.append("tramo")
        assert req.group_name == "brazo" and req.link_name == "tcp" and req.avoid_collisions is True
        assert len(req.waypoints) == 1 and req.header.frame_id == "base_link"
        q0 = tuple(req.start_state.joint_state.position)
        self.pasos.append(q0)
        r = mf.GetCartesianPath.Response()
        r.error_code.val, r.fraction = 1, 1.0
        r.solution.joint_trajectory.joint_names = list(NOMBRES)
        r.solution.joint_trajectory.points = [muestra(q0, 0), muestra([v + .05 for v in q0], 400_000_000)]
        return r

    def fk(self, req):
        self.llamadas.append("fk")
        assert req.fk_link_names == ["tcp"] and req.header.frame_id == "base_link"
        r = mf.GetPositionFK.Response()
        r.error_code.val = 1
        p = mf.PoseStamped()
        p.header.frame_id = "base_link"
        p.pose.position.x = .1 + req.robot_state.joint_state.position[0]
        r.pose_stamped = [p]
        return r


class NodoFalso:
    def __init__(self, entorno):
        self.entorno = entorno

    def create_client(self, tipo, nombre):
        e = self.entorno
        manejador = {mf.GetPlanningScene: e.escena, mf.GetPositionIK: e.ik, mf.GetStateValidity: e.validez,
                     mf.GetCartesianPath: e.tramo, mf.GetPositionFK: e.fk}[tipo]
        return mf.Cliente(tipo, manejador)


class MensajesTest(unittest.TestCase):
    def montar(self):
        from jetcobot.moveit import PlanificadorMoveIt
        entorno = Entorno()
        with patch.dict(sys.modules, mf.modulos()):
            plan = PlanificadorMoveIt(NodoFalso(entorno), CONFIG, (-180., 0.))
        return entorno, plan

    def test_construye_los_clientes_y_rellena_solo_campos_que_existen(self):
        entorno, plan = self.montar()
        limite = __import__("time").monotonic() + 5
        with patch.dict(sys.modules, {"rclpy": NS(spin_once=lambda *a, **k: None)}):
            escena = plan.leer_escena(limite, None)
            inicio = plan.resolver_reposo(escena, Punto(.1, 0, .2, 0, -180., 0.), limite, None)
            tramos = plan.planificar(inicio, (Punto(.1, 0, .2, 0, -180., 0.), Punto(.12, 0, .2, 0)), limite)
        self.assertEqual(len(tramos), 2)
        self.assertEqual(tramos[0].inicio, (.2,) * 6)
        self.assertEqual(entorno.llamadas.count("tramo"), 2)
        self.assertGreaterEqual(entorno.llamadas.count("validez"), 3)

    def test_la_cinematica_directa_devuelve_el_tcp_en_el_marco_base(self):
        entorno, plan = self.montar()
        limite = __import__("time").monotonic() + 5
        with patch.dict(sys.modules, {"rclpy": NS(spin_once=lambda *a, **k: None)}):
            escena = plan.leer_escena(limite, None)
            (x, y, z), q = plan.fk_tcp(escena, (.3, 0, 0, 0, 0, 0), limite)
        self.assertAlmostEqual(x, .4)
        self.assertEqual(q, (0., 0., 0., 1.))

    def test_un_campo_inexistente_se_detecta(self):
        r = mf.GetCartesianPath.Request()
        with self.assertRaisesRegex(AttributeError, "no tiene el campo velocidad_maxima"):
            r.velocidad_maxima = 1.

    def test_el_servicio_y_la_peticion_deben_corresponderse(self):
        entorno = Entorno()
        cliente = NodoFalso(entorno).create_client(mf.GetPositionFK, "/compute_fk")
        with self.assertRaises(TypeError):
            cliente.call_async(mf.GetPositionIK.Request())


if __name__ == "__main__":
    unittest.main()
