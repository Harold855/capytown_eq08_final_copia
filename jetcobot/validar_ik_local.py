"""Valida la cinemática inversa (IK) de MoveIt contra una cadena propia del URDF; no ejecuta trayectorias."""

import json
import os
from pathlib import Path

import numpy as np  # cálculos numéricos
import rclpy  # cliente ROS 2

from moveit_msgs.msg import RobotState  # estado articular que se envía a MoveIt
from moveit_msgs.srv import (
    GetPositionFK,
    GetPositionIK,
    GetStateValidity
)

from jetcobot.alcance_nominal import (
    Cadena,
    rotacion_eje
)


# Nombres de las 6 articulaciones.
JOINTS = [
    f"{i}_Joint" for i in range(1, 7)
]

# largo del TCP supuesto (m) en esta validación preliminar
TCP = 0.100

# URDF de la Jetson (copia de laboratorio).
URDF = (
    Path.home()
    / "jetcobot_colcon_ws/src/"
      "jetcobot_description/urdf/jetcobot.urdf"
)


# Cadena de alcance_nominal cuya FK toma el eje x de 6_Link como eje de la herramienta.
class CadenaJetCobot(Cadena):

    def fk(self, q, tcp):

        T = np.eye(4)
        i = 0

        for j in self.juntas:

            T = T @ j["origen"]

            if j["tipo"] in (
                "revolute", "continuous"
            ):
                T = T @ rotacion_eje(
                    j["eje"], q[i]
                )
                i += 1

        eje = T[:3, 0]

        return T[:3, 3] + tcp * eje, eje


# Arma el RobotState para unos ángulos.
def estado(q):

    s = RobotState()
    s.is_diff = False
    s.joint_state.name = JOINTS
    s.joint_state.position = [
        float(v) for v in q
    ]

    return s


# Llama a un servicio y espera la respuesta.
def consultar(nodo, cliente, solicitud):

    futuro = cliente.call_async(solicitud)

    rclpy.spin_until_future_complete(
        nodo, futuro, timeout_sec=10
    )

    if not futuro.done():
        raise RuntimeError("Timeout de servicio")

    return futuro.result()


# FK de MoveIt para los ángulos q.
def fk_moveit(nodo, cliente, q):

    req = GetPositionFK.Request()

    req.header.frame_id = "dummy"
    req.fk_link_names = ["6_Link"]
    req.robot_state = estado(q)

    res = consultar(nodo, cliente, req)

    if res.error_code.val != 1:
        raise RuntimeError(
            f"Error FK: {res.error_code.val}"
        )

    pose = res.pose_stamped[0]

    if pose.header.frame_id.lstrip("/") != "dummy":
        raise RuntimeError("Marco FK inesperado")

    return pose


# Eje x de la herramienta a partir del cuaternión de la pose.
def eje_x(pose):

    o = pose.pose.orientation

    x, y, z, w = o.x, o.y, o.z, o.w

    return np.array([
        1 - 2*(y*y + z*z),
        2*(x*y + z*w),
        2*(x*z - y*w)
    ])


# Posición de la pose como vector.
def xyz(pose):

    p = pose.pose.position
    return np.array([p.x, p.y, p.z])


# Compara IK/FK de MoveIt con la cadena propia en casos de prueba.
def main():

    if os.environ.get("ROS_DOMAIN_ID") != "81":
        raise RuntimeError("Dominio incorrecto")

    if os.environ.get("ROS_LOCALHOST_ONLY") != "1":
        raise RuntimeError("Entorno no aislado")

    ruta = Path(
        "experimentos/jetcobot/B06_ik_local.json"
    )

    if ruta.exists():
        raise RuntimeError("El informe ya existe")

    cadena = CadenaJetCobot(
        URDF, "base_link", "6_Link"
    )

    config = json.loads(
        Path("configuracion/jetcobot.json")
        .read_text()
    )

    limites = np.array(
        config["limites_articulares_deg"]
    )

    objetivos = [
        ("recogida_radial", [0.215, 0, 0.060]),
        ("casilla1_radial", [0.160, 0, 0.060])
    ]

    registros = []

    rclpy.init()
    nodo = rclpy.create_node("eq1_validar_ik")

    try:

        fk = nodo.create_client(
            GetPositionFK, "/compute_fk"
        )

        ik = nodo.create_client(
            GetPositionIK, "/compute_ik"
        )

        val = nodo.create_client(
            GetStateValidity,
            "/check_state_validity"
        )

        for cliente in [fk, ik, val]:

            if not cliente.wait_for_service(
                timeout_sec=5
            ):
                raise RuntimeError(
                    "Servicio no disponible"
                )

        for nombre, objetivo in objetivos:

            objetivo = np.array(objetivo)

            print("\n=====", nombre, "=====")

            r = {
                "objetivo_tcp_m":
                    objetivo.tolist(),
                "nombre": nombre,
                "aceptado_simulacion": False
            }

            registros.append(r)

            q, ep, ea = cadena.ik_vertical(
                objetivo,
                TCP,
                intentos=10,
                iteraciones=150
            )

            if (
                q is None
                or not np.all(np.isfinite(q))
                or ep >= 0.001
                or ea >= 1.0
            ):
                r["motivo"] = "IK numerica no valida"
                print(r["motivo"])
                continue

            pose = fk_moveit(nodo, fk, q)

            # Convertir objetivo TCP en objetivo
            # del eslabon 6_Link.
            p6 = objetivo - TCP * eje_x(pose)

            pose.pose.position.x = float(p6[0])
            pose.pose.position.y = float(p6[1])
            pose.pose.position.z = float(p6[2])

            req = GetPositionIK.Request()

            req.ik_request.group_name = "arm_group"
            req.ik_request.ik_link_name = "6_Link"
            req.ik_request.pose_stamped = pose
            req.ik_request.robot_state = estado(q)
            req.ik_request.avoid_collisions = True
            req.ik_request.timeout.sec = 1

            res = consultar(nodo, ik, req)

            codigo = res.error_code.val
            r["codigo_ik"] = codigo

            print("Codigo IK MoveIt:", codigo)

            if codigo != 1:
                r["motivo"] = "IK MoveIt no exitosa"
                continue

            js = res.solution.joint_state

            mapa = dict(zip(
                js.name, js.position
            ))

            qf = np.array([
                mapa[j] for j in JOINTS
            ])

            if not np.all(np.isfinite(qf)):
                r["motivo"] = "Angulos no validos"
                continue

            grados = np.degrees(qf)

            dentro = bool(np.all(
                (grados >= limites[:, 0])
                & (grados <= limites[:, 1])
            ))

            pose_final = fk_moveit(
                nodo, fk, qf
            )

            eje = eje_x(pose_final)

            tcp_final = xyz(pose_final) + TCP * eje

            error_mm = float(
                np.linalg.norm(
                    tcp_final - objetivo
                ) * 1000
            )

            angulo = float(np.degrees(
                np.arccos(np.clip(
                    np.dot(
                        eje / np.linalg.norm(eje),
                        [0, 0, -1]
                    ), -1, 1
                ))
            ))

            req_val = GetStateValidity.Request()
            req_val.group_name = "arm_group"
            req_val.robot_state = estado(qf)

            rv = consultar(
                nodo, val, req_val
            )

            valido = bool(rv.valid)

            r.update({
                "angulos_deg": grados.tolist(),
                "tcp_calculado_mm":
                    (tcp_final * 1000).tolist(),
                "error_tcp_mm": error_mm,
                "inclinacion_deg": angulo,
                "limites_ok": dentro,
                "estado_valido": valido,
                "contactos": [
                    [c.contact_body_1,
                     c.contact_body_2]
                    for c in rv.contacts
                ],
                "aceptado_simulacion": (
                    dentro and valido
                    and error_mm <= 1.0
                    and angulo <= 1.0
                )
            })

            print("Angulos deg:", grados.round(3))
            print("TCP mm:", (tcp_final*1000).round(3))
            print("Error mm:", round(error_mm, 3))
            print("Inclinacion:", round(angulo, 3))
            print("Limites OK:", dentro)
            print("Estado valido:", valido)
            print("Contactos:", r["contactos"])
            print(
                "Aceptado simulacion:",
                r["aceptado_simulacion"]
            )

        informe = {
            "ensayo": "B5-04",
            "solo_simulacion": True,
            "geometria_hipotetica": True,
            "tcp_candidato_mm": TCP * 1000,
            "autorizado_movimiento_fisico": False,
            "registros": registros
        }

        ruta.parent.mkdir(
            parents=True, exist_ok=True
        )

        with ruta.open("x", encoding="utf-8") as f:

            json.dump(
                informe, f,
                indent=2, ensure_ascii=False
            )

        print("\nInforme:", ruta)

    finally:
        nodo.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
