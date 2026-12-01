"""Tópicos ROS de evidencia que graba el bag: /tag/pose, /pit/medicion y /pit/calibracion."""
from dataclasses import asdict
import json
from math import cos, radians, sin


class PublicacionesEvidencia:
    def __init__(self, nodo, topicos=None):
        from geometry_msgs.msg import PoseStamped
        from std_msgs.msg import String
        t = {"tag": "/tag/pose", "medicion": "/pit/medicion", "calibracion": "/pit/calibracion", **(topicos or {})}
        self.nodo, self._PoseStamped, self._String = nodo, PoseStamped, String
        self._tag = nodo.create_publisher(PoseStamped, t["tag"], 10)
        self._medicion = nodo.create_publisher(String, t["medicion"], 10)
        self._calibracion = nodo.create_publisher(String, t["calibracion"], 10)

    def tag_pose(self, estacion, pose):
        """Pose del carro en el marco del dock (x = dx, y = dy, giro = dth en grados)."""
        m = self._PoseStamped()
        m.header.stamp = self.nodo.get_clock().now().to_msg()
        m.header.frame_id = f"dock_{estacion}"
        m.pose.position.x, m.pose.position.y, m.pose.position.z = pose.dx, pose.dy, 0.
        m.pose.orientation.z, m.pose.orientation.w = sin(radians(pose.dth) / 2), cos(radians(pose.dth) / 2)
        self._tag.publish(m)

    def _texto(self, datos):
        m = self._String()
        m.data = json.dumps(datos, default=asdict)
        return m

    def escuchar(self, evento):
        """Sumidero de eventos de la carrera: una medición y una calibración por pit completado."""
        if evento.get("evento") != "pit_registrado":
            return
        p = evento["pit"]
        base = {"vuelta": p["vuelta"], "estacion": p["estacion"]}
        self._medicion.publish(self._texto({**base, "antes": p["antes"], "despues": p["despues"],
                                            "duracion_s": p["duracion_s"], "reintentos": p["reintentos"]}))
        self._calibracion.publish(self._texto({**base, "cd": p["cd"], "ca": p["ca"]}))
