"""Sustituto mínimo de rclpy y de los mensajes para ejecutar las herramientas sin ROS."""
from contextlib import contextmanager
from math import cos, radians, sin
import sys
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch


class Msg(SimpleNamespace):
    pass


class Robot:
    """Robot ideal: integra los Twist recibidos y publica odometría/imagen/camera_info."""
    def __init__(self, hz_odom=50., con_imagen=True, timeout_s=None):
        self.timeout_s, self.t_cmd = timeout_s, monotonic()
        self.x = self.y = self.yaw = 0.
        self.v = self.w = 0.
        self.t = monotonic()
        self.hz_odom, self.con_imagen = hz_odom, con_imagen

    def avanzar(self):
        ahora = monotonic()
        if self.timeout_s is not None and ahora - self.t_cmd > self.timeout_s:
            self.v = self.w = 0.  # el mux deja de mandar y el firmware frena
        dt, self.t = ahora - self.t, ahora
        self.yaw += self.w * dt * 180 / 3.141592653589793
        self.x += self.v * dt * cos(radians(self.yaw))
        self.y += self.v * dt * sin(radians(self.yaw))

    def twist(self, msg):
        self.avanzar()
        self.v, self.w, self.t_cmd = msg.linear.x, msg.angular.z, monotonic()

    def odom(self):
        self.avanzar()
        q = Msg(x=0., y=0., z=sin(radians(self.yaw) / 2), w=cos(radians(self.yaw) / 2))
        ahora = monotonic()
        return Msg(header=Msg(stamp=Msg(sec=int(ahora), nanosec=int((ahora % 1) * 1e9)), frame_id="odom"),
                   child_frame_id="base_link",
                   pose=Msg(pose=Msg(position=Msg(x=self.x, y=self.y), orientation=q)),
                   twist=Msg(twist=Msg(linear=Msg(x=self.v, y=0.), angular=Msg(z=self.w))))


class Nodo:
    def __init__(self, robot):
        self.robot, self.subs, self.parado = robot, {}, Event()
        self.publicados = []

    def create_publisher(self, tipo, topico, _):
        return Msg(publish=self.robot.twist)

    def create_subscription(self, tipo, topico, cb, _qos):
        self.subs[topico] = (tipo, cb)

    def get_clock(self):
        return Msg(now=lambda: Msg(nanoseconds=int(monotonic() * 1e9)))

    def count_subscribers(self, topico):
        return 1

    def count_publishers(self, topico):
        return 0

    def destroy_node(self):
        self.parado.set()

    def emitir(self):
        for topico, (tipo, cb) in self.subs.items():
            if tipo == "Odometry":
                cb(self.robot.odom())


@contextmanager
def ros_falso(robot):
    nodo = Nodo(robot)

    def spin(n):
        while not nodo.parado.is_set():
            nodo.emitir()
            sleep(.02)

    def spin_once(n, timeout_sec=0):
        nodo.emitir()
        sleep(timeout_sec)
    rclpy = Msg(init=lambda args=None: None, shutdown=lambda: None, create_node=lambda nombre: nodo,
                spin=spin, spin_once=spin_once)
    modulos = {"rclpy": rclpy, "rclpy.qos": Msg(qos_profile_sensor_data=object()),
               "geometry_msgs": Msg(), "geometry_msgs.msg": Msg(Twist=lambda: Msg(linear=Msg(x=0., y=0.), angular=Msg(z=0.))),
               "nav_msgs": Msg(), "nav_msgs.msg": Msg(Odometry="Odometry"),
               "sensor_msgs": Msg(), "sensor_msgs.msg": Msg(Image="Image", CameraInfo="CameraInfo")}
    with patch.dict(sys.modules, modulos):
        yield nodo
