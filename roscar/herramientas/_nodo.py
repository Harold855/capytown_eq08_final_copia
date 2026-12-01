"""Conexión mínima a ROS 2 compartida por las herramientas: mando al mux, odometría y suscripciones extra."""
from math import atan2, degrees
from threading import Condition, Thread
from time import monotonic


class Conexion:
    def __init__(self, nombre, topico_mando, topico_odom):
        import rclpy
        from geometry_msgs.msg import Twist
        from nav_msgs.msg import Odometry
        rclpy.init(args=[])
        self.rclpy, self._Twist = rclpy, Twist
        self.nodo = rclpy.create_node(nombre)
        self._pub = self.nodo.create_publisher(Twist, topico_mando, 10)
        self.datos, self._ultima, self.muestras = Condition(), (None, 0.), []
        self.nodo.create_subscription(Odometry, topico_odom, self._odom, 10)
        Thread(target=rclpy.spin, args=(self.nodo,), daemon=True).start()

    def _odom(self, m):
        q, p, v = m.pose.pose.orientation, m.pose.pose.position, m.twist.twist
        yaw = degrees(atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)))
        with self.datos:
            self._ultima = ((p.x, p.y, yaw), monotonic())
            self.muestras.append((self._ultima[1], v.linear.x, v.angular.z))
            self.datos.notify_all()

    def pose(self, plazo_s=2.):
        """Primera pose de odometría recibida después de llamar."""
        desde = monotonic()
        with self.datos:
            if not self.datos.wait_for(lambda: self._ultima[1] > desde, timeout=plazo_s):
                raise RuntimeError("Sin odometría reciente")
            return self._ultima[0]

    def publicar(self, _topico, lineal, angular):
        m = self._Twist()
        m.linear.x, m.angular.z = float(lineal), float(angular)
        self._pub.publish(m)

    def suscribir(self, tipo, topico, callback):
        self.nodo.create_subscription(tipo, topico, callback, 10)

    def cerrar(self):
        self.nodo.destroy_node()
        self.rclpy.shutdown()


def abrir_vision(vision, conexion, nombre):
    """RosDelCurso solo para medir con la cámara: sin mando, sin puente y sin publicar TF."""
    import rclpy
    from roscar.adaptador_ros.ros_del_curso import RosDelCurso
    rclpy.init(args=[])
    nodo = rclpy.create_node(nombre)
    conexion = {**conexion, "entrada_mux": conexion["entrada_mux"] or "/herramienta/sin_mando", "reset": "puente"}
    io = RosDelCurso(nodo, 1, conexion, vision, lambda *_: None)
    Thread(target=rclpy.spin, args=(nodo,), daemon=True).start()

    def cerrar():
        nodo.destroy_node()
        rclpy.shutdown()
    return io, cerrar


def abrir_imagenes(topico, nombre, plazo_s=2.):
    """Devuelve (siguiente, cerrar): `siguiente()` entrega el próximo cuadro en gris (mono8)."""
    import rclpy
    from cv_bridge import CvBridge
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import Image
    rclpy.init(args=[])
    nodo, puente, datos, ultimo = rclpy.create_node(nombre), CvBridge(), Condition(), [None, 0]

    def cb(m):
        with datos:
            ultimo[:] = [puente.imgmsg_to_cv2(m, "mono8"), ultimo[1] + 1]
            datos.notify_all()
    nodo.create_subscription(Image, topico, cb, qos_profile_sensor_data)
    Thread(target=rclpy.spin, args=(nodo,), daemon=True).start()

    def siguiente():
        with datos:
            n = ultimo[1]
            if not datos.wait_for(lambda: ultimo[1] > n, timeout=plazo_s):
                raise RuntimeError("Sin imágenes recientes")
            return ultimo[0]

    def cerrar():
        nodo.destroy_node()
        rclpy.shutdown()
    return siguiente, cerrar
