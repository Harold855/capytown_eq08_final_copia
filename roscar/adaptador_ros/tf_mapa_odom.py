"""Único publicador del TF map → odom. `aplicar` fija el reset y comprueba que el árbol TF lo compone."""
from math import atan2, cos, degrees, radians, sin
from time import monotonic, sleep

from ..nucleo.navegacion import Marco
from ..nucleo.reset import coincide, mapa_odom


class PublicadorMapaOdom:
    def __init__(self, nodo, marcos, hz=20., verificar=True, reloj=monotonic, esperar=sleep):
        import tf2_ros
        from geometry_msgs.msg import TransformStamped
        from rclpy.time import Time
        self.nodo, self.marcos, self._TS, self._Time = nodo, marcos, TransformStamped, Time
        self.reloj, self.esperar, self.transformada = reloj, esperar, Marco(0., 0., 0.)
        self._difusor = tf2_ros.TransformBroadcaster(nodo)
        self._buffer = None
        if verificar:
            self._buffer = tf2_ros.Buffer()
            self._escucha = tf2_ros.TransformListener(self._buffer, nodo)
        nodo.create_timer(1. / hz, self.publicar)

    def publicar(self):
        t = self.transformada
        m = self._TS()
        m.header.stamp = self.nodo.get_clock().now().to_msg()
        m.header.frame_id, m.child_frame_id = self.marcos["mapa"], self.marcos["odom"]
        m.transform.translation.x, m.transform.translation.y, m.transform.translation.z = t.x, t.y, 0.
        m.transform.rotation.z, m.transform.rotation.w = sin(radians(t.rumbo) / 2), cos(radians(t.rumbo) / 2)
        self._difusor.sendTransform(m)

    def _base_en_mapa(self):
        e = self._buffer.lookup_transform(self.marcos["mapa"], self.marcos["base"], self._Time())
        q, p = e.transform.rotation, e.transform.translation
        return Marco(p.x, p.y, degrees(atan2(2 * q.w * q.z, 1 - 2 * q.z * q.z)))

    def aplicar(self, mapa_base: Marco, odom_base: Marco, plazo_s=1.):
        """True si, tras el cambio, el TF map → base_link coincide con la pose medida."""
        self.transformada = mapa_odom(mapa_base, odom_base)
        self.publicar()
        if self._buffer is None:
            return True
        fin = self.reloj() + plazo_s
        while self.reloj() < fin:
            try:
                if coincide(self._base_en_mapa(), mapa_base):
                    return True
            except Exception:  # el árbol TF aún no compone la cadena
                pass
            self.esperar(.05)
        return False

