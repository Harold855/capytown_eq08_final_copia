from copy import deepcopy
import sys
from threading import Event
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from app_equipo.geometria import Punto
from app_equipo.puerto import Interrumpido
from jetcobot.moveit import PlanificadorMoveIt, PuertoConTrayectorias


NOMBRES = tuple(f"j{i}" for i in range(6))
PUNTO = Punto(.1, .2, .3, 90., 0., 0.)


def estado(q=(0.,)*6):
    return NS(joint_state=NS(name=NOMBRES, position=list(q)), attached_collision_objects=[NS(object=NS(id="pinza_pieza"))])


def muestra(q, tiempo):
    return NS(positions=list(q), time_from_start=NS(sec=0, nanosec=tiempo),
              velocities=[.2]*6, accelerations=[.1]*6)


def pose():
    return NS(position=NS(), orientation=NS())


class PlanificadorTest(unittest.TestCase):
    def setUp(self):
        self.m = PlanificadorMoveIt.__new__(PlanificadorMoveIt)
        self.m.pose, self.m.inclinacion = pose, (0.,0.)
        self.m.grupo, self.m.base, self.m.tcp = "brazo", "base", "pinza"
        self.m.articulaciones = NOMBRES
        self.m.plazo, self.m.paso_m, self.m.salto = 10., .005, .15
        self.m.tolerancia, self.m.escala = .02, .5
        self.m._componentes, self.m.objetos, self.m.envolvente = 6, {"mesa"}, "pinza_pieza"
        self.m._peticion = lambda s: NS(header=NS(), components=NS(),
                                         ik_request=NS(pose_stamped=NS(header=NS()), timeout=NS()))
        self.escena = NS(robot_state=estado(), world=NS(collision_objects=[NS(id="mesa")]))
        self.fraccion, self.delta, self.retiradas = 1., .05, []
        def servicio(s, req, limite, cancelar):
            if s == "escena": return NS(scene=self.escena)
            if s == "estado": return NS(valid=True)
            if s == "ik":
                self.assertTrue(req.ik_request.avoid_collisions)
                self.assertEqual(req.ik_request.pose_stamped.header.frame_id, "base")
                return NS(error_code=NS(val=1), solution=estado((.03,)*6))
            self.assertTrue(req.avoid_collisions)
            self.assertEqual(req.header.frame_id, "base")
            q = tuple(req.start_state.joint_state.position)
            self.retiradas.append(q)
            puntos = [muestra(q, 0), muestra([v+self.delta for v in q], 500_000_000)]
            return NS(error_code=NS(val=1), fraction=self.fraccion,
                      solution=NS(joint_trajectory=NS(joint_names=NOMBRES, points=puntos)))
        self.m._servicio = servicio

    def test_ik_y_orden_se_encadenan_incluso_para_destinos_repetidos(self):
        repo = self.m.resolver_reposo(self.m.leer_escena(1, None), PUNTO, 1, None)
        tramos = self.m.planificar(repo, (PUNTO, PUNTO), 1)
        self.assertEqual(self.retiradas, [(.03,)*6, (.08,)*6])
        self.assertEqual(len(tramos), 2)
        self.assertEqual(tramos[1].inicio, tramos[0].fin)
        self.assertAlmostEqual(tramos[1].fin[0], .13)
        self.assertEqual(tramos[0].trayectoria.joint_trajectory.points[1].time_from_start.sec, 1)

    def test_colision_parcial_y_salto_articular_inhiben_la_secuencia(self):
        self.fraccion = .45
        with self.assertRaisesRegex(ValueError, "incompleto"):
            self.m.planificar(estado(), (PUNTO,), 1)
        self.fraccion, self.delta = 1., .3
        with self.assertRaisesRegex(ValueError, "Salto articular"):
            self.m.planificar(estado(), (PUNTO,), 1)

    def test_exige_objetos_y_envolvente_en_escena(self):
        self.m.leer_escena(1, None)
        self.escena.robot_state.attached_collision_objects.clear()
        with self.assertRaisesRegex(ValueError, "envolvente"):
            self.m.leer_escena(1, None)

    def test_llamada_ros_espera_descubrimiento_antes_de_publicar(self):
        from time import monotonic
        m = PlanificadorMoveIt.__new__(PlanificadorMoveIt)
        cliente = Mock()
        cliente.wait_for_service.side_effect = [False, True]
        cliente.call_async.return_value.done.side_effect = [False, True, True]
        cliente.call_async.return_value.result.return_value = "resultado"
        m._servicios, m.nodo = {"tramo": (object(), cliente)}, object()
        with patch.dict(sys.modules, {"rclpy": NS(spin_once=Mock())}):
            self.assertEqual(m._servicio("tramo", "petición", monotonic()+1, None), "resultado")
        self.assertEqual(cliente.wait_for_service.call_count, 2)
        cliente.call_async.assert_called_once_with("petición")

    def test_ejecuta_la_trayectoria_aprobada_y_comprueba_inicio_y_final(self):
        self.m.geometria_escena = lambda e: deepcopy(e.world)
        puerto = Mock()
        puerto.estado_articular.side_effect = lambda **_: dict(zip(
            NOMBRES, self.escena.robot_state.joint_state.position))
        validacion = Mock()
        validacion.validar_recorrido.return_value = True
        control = PuertoConTrayectorias(self.m, puerto, validacion)
        self.assertTrue(control.validar_recorrido((PUNTO,)))
        tray = control._tramos[0].trayectoria
        self.escena.robot_state.joint_state.position[0] = .04
        with self.assertRaisesRegex(ValueError, "inicio"):
            control.mover(PUNTO)
        puerto.ejecutar_trayectoria.assert_not_called()
        self.escena.robot_state = estado()
        self.escena.world.collision_objects.append(NS(id="obstaculo"))
        with self.assertRaisesRegex(ValueError, "escena"):
            control.mover(PUNTO)
        puerto.ejecutar_trayectoria.assert_not_called()
        self.escena.world.collision_objects.pop()
        cancelar = Event()
        cancelar.set()
        with self.assertRaises(Interrumpido):
            control.mover(PUNTO, cancelar=cancelar)
        def ejecutar(t, **_):
            self.assertIs(t, tray)
            self.escena.robot_state = estado((.05,)*6)
            return True
        puerto.ejecutar_trayectoria.side_effect = ejecutar
        self.assertTrue(control.mover(PUNTO))
        self.assertEqual(puerto.ejecutar_trayectoria.call_count, 1)
