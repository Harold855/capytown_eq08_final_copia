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

    def test_rechaza_antes_de_mover_si_las_trayectorias_no_caben_en_el_plazo(self):
        self.m.geometria_escena = lambda e: deepcopy(e.world)
        puerto = Mock()
        puerto.estado_articular.side_effect = lambda **_: dict(zip(NOMBRES, self.escena.robot_state.joint_state.position))
        caja = Mock()
        caja.validar_recorrido.return_value = True
        control = PuertoConTrayectorias(self.m, puerto, caja)
        self.assertTrue(control.validar_recorrido((PUNTO, PUNTO), plazo_s=5.))
        self.assertAlmostEqual(control.duracion_estimada_s, 2.0)      # dos trayectorias de 0,5 s a escala 0,5
        self.m.reserva = 4.5
        with self.assertRaisesRegex(ValueError, "duran 2.0 s.*no se mueve el brazo"):
            control.validar_recorrido((PUNTO, PUNTO), plazo_s=5.)
        self.assertEqual(control._tramos, [])
        puerto.ejecutar_trayectoria.assert_not_called()

    def test_duracion_ignora_tramos_de_una_sola_muestra(self):
        from jetcobot.moveit import duracion_s
        uno = NS(trayectoria=NS(joint_trajectory=NS(points=[muestra((0.,)*6, 0)])))
        dos = NS(trayectoria=NS(joint_trajectory=NS(points=[muestra((0.,)*6, 0), muestra((.1,)*6, 1_500_000_000)])))
        self.assertAlmostEqual(duracion_s([uno, dos, dos]), 3.0)
        self.assertEqual(duracion_s([]), 0.)

    def test_un_executor_ajeno_completa_el_futuro_sin_spin_once(self):
        from time import monotonic
        m = PlanificadorMoveIt.__new__(PlanificadorMoveIt)
        cliente = Mock()
        cliente.wait_for_service.return_value = True
        cliente.call_async.return_value.done.side_effect = [False, False, True, True]
        cliente.call_async.return_value.result.return_value = "listo"
        espera = Mock()
        spin = Mock()
        m._servicios, m.nodo, m.girar = {"fk": (object(), cliente)}, object(), espera
        with patch.dict(sys.modules, {"rclpy": NS(spin_once=spin)}):
            self.assertEqual(m._servicio("fk", "p", monotonic() + 1, None), "listo")
        self.assertEqual(espera.call_count, 2)
        spin.assert_not_called()


class SoloZTest(unittest.TestCase):
    def test_solo_los_tramos_que_cambian_la_altura_son_verticales(self):
        from jetcobot.moveit import solo_z
        a = Punto(.1, .2, .3, 90., 0., 0.)
        self.assertFalse(solo_z(None, a))
        self.assertTrue(solo_z(a, Punto(.1, .2, .1, 90., 0., 0.)))
        self.assertFalse(solo_z(a, Punto(.1005, .2, .1, 90., 0., 0.)))
        self.assertFalse(solo_z(a, Punto(.1, .2, .1, 90., 0., 10.)))
        self.assertFalse(solo_z(a, Punto(.1, .2, .1, 0., 0., 0.)))


class ContextoRosTest(unittest.TestCase):
    """abrir_moveit no debe inicializar ni cerrar un contexto que no es suyo."""
    def abrir(self, ok, nodo=None):
        from jetcobot import moveit
        rclpy = NS(ok=lambda: ok, init=Mock(), shutdown=Mock())
        creado = Mock()
        modulos = {"rclpy": rclpy, "rclpy.node": NS(Node=Mock(return_value=creado))}
        with patch.dict(sys.modules, modulos), patch.object(moveit, "PlanificadorMoveIt") as plan:
            with moveit.abrir_moveit({}, (0., 0.), nodo) as p:
                self.assertIs(p, plan.return_value)
        return rclpy, creado

    def test_sin_contexto_lo_inicia_y_lo_cierra(self):
        rclpy, creado = self.abrir(False)
        rclpy.init.assert_called_once()
        rclpy.shutdown.assert_called_once()
        creado.destroy_node.assert_called_once()

    def test_con_contexto_ajeno_solo_crea_y_destruye_su_nodo(self):
        rclpy, creado = self.abrir(True)
        rclpy.init.assert_not_called()
        rclpy.shutdown.assert_not_called()
        creado.destroy_node.assert_called_once()

    def test_con_nodo_ajeno_no_destruye_nada(self):
        nodo = Mock()
        rclpy, creado = self.abrir(True, nodo)
        nodo.destroy_node.assert_not_called()
        creado.destroy_node.assert_not_called()
        rclpy.shutdown.assert_not_called()


class DatosTest(unittest.TestCase):
    def test_validar_datos(self):
        import json
        from pathlib import Path
        from jetcobot.moveit import validar_datos
        plantilla = json.loads((Path(__file__).resolve().parents[1] / "configuracion/moveit.json").read_text())
        with self.assertRaises(ValueError):
            validar_datos(plantilla)         # sin completar
        listo = {**plantilla, "grupo": "g", "base": "b", "tcp": "t", "envolvente_adjunta": "e",
                 "articulaciones": [f"j{i}" for i in range(6)], "objetos_requeridos": ["mesa"],
                 "velocidad_articular_rad_s": 0.3}
        validar_datos(listo)
        validar_datos({**listo, "permitir_articular": False, "velocidad_articular_rad_s": None})
        for cambio in ({"articulaciones": ["j"] * 6}, {"escala_velocidad": 1.5}, {"plazo_s": 0}, {"reserva_s": -1},
                       {"velocidad_articular_rad_s": None}, {"paso_articular_rad": 0.2},   # mayor que salto_max_rad
                       {"paso_articular_rad": 0}, {"permitir_articular": "si"}):
            with self.assertRaises(ValueError):
                validar_datos({**listo, **cambio})

    def test_la_plantilla_deja_pendiente_la_velocidad_articular_medida(self):
        import json
        from pathlib import Path
        from jetcobot.moveit import validar_datos
        plantilla = json.loads((Path(__file__).resolve().parents[1] / "configuracion/moveit.json").read_text())
        self.assertIsNone(plantilla["velocidad_articular_rad_s"])      # no se inventa: se mide con control_articular
        self.assertEqual((plantilla["grupo"], plantilla["base"]), ("arm_group", "dummy"))
        with self.assertRaisesRegex(ValueError, "velocidad_articular_rad_s"):
            validar_datos({**plantilla, "tcp": "t", "envolvente_adjunta": "e", "objetos_requeridos": ["mesa"]})

