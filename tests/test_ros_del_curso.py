"""Ejercita el adaptador con los mensajes y publicadores de un nodo inyectado."""
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

try:  # se importan antes de parchear sys.modules: numpy no admite una segunda carga
    import cv2, numpy  # noqa: E401
except ModuleNotFoundError:
    pass
from app_equipo.geometria import PoseDock
from banco.tanda import Reloj
from roscar.nucleo.tipos import FalloDeCarrera, SolicitudNoEnviada
from roscar.adaptador_ros.ros_del_curso import RosDelCurso


class Twist:
    def __init__(self):
        self.linear = SimpleNamespace(x=0., y=0.)
        self.angular = SimpleNamespace(z=0.)


class RosDelCursoTest(unittest.TestCase):
    def setUp(self):
        self.reloj = Reloj()
        self.nodo = Mock()
        self.puente = Mock()
        modulos = {"cv_bridge": SimpleNamespace(CvBridge=Mock()),
                   "geometry_msgs.msg": SimpleNamespace(Twist=Twist),
                   "nav_msgs.msg": SimpleNamespace(Odometry=object()),
                   "rclpy.qos": SimpleNamespace(qos_profile_sensor_data=object()),
                   "sensor_msgs.msg": SimpleNamespace(Image=object())}
        conexion = dict(odom="/odom", imagen="/camara", entrada_mux="/mux/equipo", reset="puente", publicar_evidencia=False,
                        plazo_io_s=.75, plazo_intercambio_s=9., plazo_enlace_s=1.5,
                        lineal_quieto_m_s=.01, angular_quieto_rad_s=.03)
        vision = {"estaciones": {f"E{n}": {} for n in range(1, 5)}}
        try:
            import roscar.vision  # antes del patch.dict: si no, se restaura sys.modules y el import perezoso crea otro módulo sin parche (Python 3.10)
            with patch.dict(sys.modules, modulos), patch("roscar.vision.CamaraDock"):
                self.io = RosDelCurso(self.nodo, 8, conexion, vision, lambda *_: self.puente, self.reloj)
        except ModuleNotFoundError as error:
            if error.name not in ("cv2", "numpy"):
                raise
            self.skipTest("Instalar las dependencias de visión")
        self.io.actualizar_enlace(True)
        self.io.actualizar_carrera("tanda", True, True, True)
        self.io.actualizar_estacion("tanda", 2, "ESPERANDO")

    def respuesta(self, identidad, historial_ordenado=True):
        self.io.actualizar_resultado("tanda", 2, 8, False, None, identidad,
                                     historial_ordenado=historial_ordenado)

    def test_adaptador_captura_cambio_breve_y_descarta_duplicados(self):
        def publicar(*_):
            self.reloj.paso(.1)
            self.io.actualizar_estacion("tanda", 2, "CAMBIANDO")
            self.io.actualizar_estacion("tanda", 2, "ESPERANDO")
            self.respuesta("id-1")
        self.puente.publicar_solicitud.side_effect = publicar
        primera = self.io.cambio_en_turno(2, PoseDock(0, 0, 0), "A")
        self.assertFalse(primera.rechazo_previo_verificado)

        def publicar_otra(*_):
            self.reloj.paso(.1)
            self.respuesta("id-1")
            self.reloj.paso(.1)
            self.respuesta("id-2")
        self.puente.publicar_solicitud.side_effect = publicar_otra
        segunda = self.io.cambio_en_turno(2, PoseDock(0, 0, 0), "A")
        self.assertTrue(segunda.rechazo_previo_verificado)
        self.assertAlmostEqual(segunda.instante, .3)

    def mensaje(self, segundos, nanos=0):
        return SimpleNamespace(header=SimpleNamespace(stamp=SimpleNamespace(sec=segundos, nanosec=nanos)))

    def test_sello_cero_usa_la_hora_de_llegada(self):
        self.reloj.paso(1.)
        self.assertEqual(self.io._captura_local(self.mensaje(0), "imagen"), self.reloj())
        self.assertEqual(self.io.descartes, {})

    def test_sello_de_otro_reloj_se_descarta_y_se_cuenta(self):
        self.nodo.get_clock.return_value.now.return_value.nanoseconds = 10 * 10**9
        self.assertIsNone(self.io._captura_local(self.mensaje(3), "imagen"))
        self.assertEqual(self.io.descartes, {"imagen": 1})
        self.assertEqual(self.io._captura_local(self.mensaje(9, 9 * 10**8), "imagen"), self.reloj() - .1)

    def test_modo_llegada_ignora_el_sello(self):
        self.io._sellos_de = "llegada"
        self.nodo.get_clock.return_value.now.return_value.nanoseconds = 10 * 10**9
        self.assertEqual(self.io._captura_local(self.mensaje(3), "imagen"), self.reloj())

    def test_fallo_de_vision_informa_los_descartes(self):
        self.io.descartes = {"imagen": 4}
        self.io._observador = Mock()
        self.io._observador.observacion.side_effect = RuntimeError("sin cuadros")
        with self.assertRaisesRegex(RuntimeError, r"descartados por sello: .+'imagen': 4"):
            self.io.observacion(2, 0.)

    def test_odometria_guarda_pose_y_alimenta_la_telemetria(self):
        import time
        from math import radians, sin, cos
        yaw = 90.
        pose = SimpleNamespace(position=SimpleNamespace(x=1., y=2.),
                               orientation=SimpleNamespace(x=0., y=0., z=sin(radians(yaw) / 2), w=cos(radians(yaw) / 2)))
        twist = SimpleNamespace(linear=SimpleNamespace(x=.1, y=0.), angular=SimpleNamespace(z=0.))
        self.nodo.get_clock.return_value.now.return_value.nanoseconds = 10**9
        msg = SimpleNamespace(header=SimpleNamespace(stamp=SimpleNamespace(sec=0, nanosec=0)),
                              pose=SimpleNamespace(pose=pose), twist=SimpleNamespace(twist=twist))
        self.io._odometria(msg)
        self.assertAlmostEqual(self.io._odom[3], 90.)
        enviados = []
        com = Mock()
        com.telemetria.side_effect = lambda pose, **kw: enviados.append((pose, kw))
        self.io.iniciar_telemetria(com, .2)
        time.sleep(.5)
        self.io.detener()
        self.assertTrue(enviados)
        self.assertEqual(enviados[0][0]["x"], 1.)
        self.assertEqual(enviados[0][1]["velocidad"], .1)
        with self.assertRaises(ValueError):
            self.io.iniciar_telemetria(com, .1)
        self.puente.publicar_carrito.reset_mock()
        self.io.publicar_carrito("evento", {"v": 1})
        self.puente.publicar_carrito.assert_called_once_with("evento", {"v": 1})

    def test_reset_tf_usa_la_odometria_en_reposo(self):
        from roscar.nucleo.navegacion import Marco
        self.io._reset_tf = Mock()
        self.io._reset_tf.aplicar.return_value = True
        self.reloj.paso(.5)
        self.io._pose.extend([(.3, False), (.4, True), (.45, True)])
        self.io._odom = (.45, 1., 2., 30., 0., 0.)
        self.assertTrue(self.io.aplicar_reset(Marco(2, 1, 40)))
        pose_mapa, odom, _ = self.io._reset_tf.aplicar.call_args.args
        self.assertEqual((pose_mapa, odom), (Marco(2, 1, 40), Marco(1., 2., 30.)))
        self.io._pose.append((.5, False))  # se mueve: no se aplica el reset sobre una odometría en marcha
        self.io._datos.wait = lambda t: self.reloj.paso(t)  # el reloj virtual avanza en cada espera
        with self.assertRaises(TimeoutError):
            self.io.aplicar_reset(Marco(2, 1, 40))

    def test_mensajes_rx_y_tx_llegan_al_registro_sin_repetirse(self):
        recibidos = []
        self.io.mensajes = lambda d, t, c: recibidos.append((d, t, c))
        self.io.actualizar_carrera("tanda", True, True, True)      # sin cambios: no repite
        self.io.actualizar_carrera("tanda", True, False, True)     # bandera roja
        self.io.actualizar_estacion("tanda", 2, "CAMBIANDO")
        topicos = [(d, t) for d, t, _ in recibidos]
        self.assertIn(("rx", "granprix/carrera/bandera"), topicos)
        self.assertIn(("rx", "granprix/estacion/2/estado"), topicos)
        banderas = [c["bandera"] for _, t, c in recibidos if t == "granprix/carrera/bandera"]
        self.assertEqual(banderas, ["verde", "roja"])  # la repetición sin cambios no se registra
        self.io.publicar_carrito("evento", {"v": 1})
        self.assertEqual(recibidos[-1][:2], ("tx", "granprix/eq08/evento"))

    def test_un_fallo_del_registro_no_afecta_al_control(self):
        def roto(*_):
            raise OSError("disco lleno")
        self.io.mensajes = roto
        self.io.actualizar_estacion("tanda", 2, "LISTA")
        self.assertEqual(self.io.fallos_mensajes, 1)
        self.assertEqual(self.io.estado_estacion(2), "LISTA")

    def test_sensores_a_10_hz_con_imu_y_bateria_opcionales(self):
        import time
        self.io._odom = (self.reloj(), 1., 2., 30., .1, 0.)
        self.io._imu = (self.reloj(), .1, .2, 9.8, .01)
        self.io._bateria = (self.reloj(), 80.)
        filas = []
        registro = Mock(pared=lambda: 123., sensor=filas.append)
        self.io.iniciar_sensores(registro, .02)
        time.sleep(.2)
        self.io.detener()
        self.assertGreaterEqual(len(filas), 3)
        self.assertEqual({k: filas[0][k] for k in ("x", "th_deg", "az", "bateria")}, {"x": 1., "th_deg": 30., "az": 9.8, "bateria": 80.})

    def test_sensores_sin_imu_dejan_esas_columnas_fuera(self):
        import time
        self.io._odom = (self.reloj(), 1., 2., 30., .1, 0.)
        filas = []
        self.io.iniciar_sensores(Mock(pared=lambda: 1., sensor=filas.append), .02)
        time.sleep(.1)
        self.io.detener()
        self.assertNotIn("ax", filas[0])
        self.assertNotIn("bateria", filas[0])

    def test_revocacion_inhibe_mando_y_permite_paro(self):
        self.io.twist("/mux/equipo", .1, 0.)
        self.io.actualizar_enlace(False)
        with self.assertRaises(FalloDeCarrera):
            self.io.twist("/mux/equipo", .1, 0.)
        self.io.twist("/mux/equipo", 0., 0.)
        self.io.actualizar_enlace(True)
        self.assertFalse(self.io.estado().habilitado())
        self.assertIsNone(self.io.estado_estacion(2))
        with self.assertRaises(SolicitudNoEnviada):
            self.io.cambio_en_turno(2, PoseDock(0, 0, 0), "A", sin_estado=True)
        self.puente.publicar_solicitud.assert_not_called()

    def test_reposo_usa_la_primera_de_dos_muestras_consecutivas(self):
        self.reloj.paso(.3)
        self.io._pose.extend([(.05, True), (.12, True), (.15, False), (.20, True), (.25, True)])
        self.assertEqual(self.io.primer_movimiento_desde(.1), .15)
        self.assertEqual(self.io.confirmado_quieto(.1), .20)

    def test_tanda_nueva_no_autoriza_una_mision_anterior(self):
        self.io.esperar_inicio(.5)
        self.io.actualizar_carrera("otra", True, True, True)
        self.assertFalse(self.io.estado().habilitado())
