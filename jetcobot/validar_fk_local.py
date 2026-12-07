"""Valida la cinemática directa de MoveIt contra poses conocidas (solo consultas, sin mover el brazo)."""

import json
import math
from pathlib import Path

import numpy as np  # cálculos numéricos
import rclpy  # cliente ROS 2 para Python
from moveit_msgs.srv import GetPositionFK  # servicio /compute_fk de MoveIt


# Poses de prueba: nombre, ángulos y coordenadas esperadas.
POSES = [
    (
        "J05-00",
        [0.43, 0, -0.61, -1.05, -0.61, -44.29],
        [52.2, -64.7, 409.3]
    ),
    (
        "J05-01",
        [1.66, 0, -0.61, -1.05, -0.61, -44.29],
        [53.6, -63.6, 409.3]
    ),
    (
        "J05-02",
        [2.90, 0, -0.61, -1.05, -0.70, -44.29],
        [54.9, -62.5, 409.3]
    ),
    (
        "J05-03",
        [1.58, 0, -0.61, -1.05, -0.70, -44.29],
        [53.5, -63.7, 409.3]
    )
]

# Enlaces cuya pose se consulta.
LINKS = ["6_Link", "jiazhua_Link"]

# Nombres de las 6 articulaciones del URDF.
JOINTS = [
    f"{i}_Joint" for i in range(1, 7)
]


# Pide la FK de cada pose a MoveIt y compara con lo esperado.
def main():

    ruta = Path(
        "experimentos/jetcobot/B05_fk_local.json"
    )

    if ruta.exists():
        raise RuntimeError("El informe ya existe")

    registros = []

    rclpy.init()

    nodo = rclpy.create_node(
        "eq1_validar_fk_local"
    )

    try:
        cliente = nodo.create_client(
            GetPositionFK,
            "/compute_fk"
        )

        if not cliente.wait_for_service(
            timeout_sec=5
        ):
            raise RuntimeError(
                "Servicio FK no disponible"
            )

        for nombre, q_deg, firmware in POSES:

            solicitud = GetPositionFK.Request()

            solicitud.header.frame_id = "dummy"

            solicitud.fk_link_names = LINKS

            solicitud.robot_state.is_diff = False

            solicitud.robot_state.joint_state.name = (
                JOINTS
            )

            solicitud.robot_state.joint_state.position = [
                math.radians(q) for q in q_deg
            ]

            futuro = cliente.call_async(
                solicitud
            )

            rclpy.spin_until_future_complete(
                nodo,
                futuro,
                timeout_sec=10
            )

            if not futuro.done():
                raise RuntimeError(
                    "Tiempo FK agotado"
                )

            resultado = futuro.result()

            print("\n=====", nombre, "=====")

            print(
                "Codigo MoveIt:",
                resultado.error_code.val
            )

            if resultado.error_code.val != 1:
                raise RuntimeError(
                    "FK no exitosa"
                )

            if (
                set(resultado.fk_link_names) != set(LINKS)
                or len(resultado.pose_stamped) != len(LINKS)
            ):
                raise RuntimeError(
                    "Respuesta FK incompleta"
                )

            registro = {
                "pose": nombre,
                "angulos_deg": q_deg,
                "firmware_mm": firmware,
                "modelos": {}
            }

            for link, pose in zip(
                resultado.fk_link_names,
                resultado.pose_stamped
            ):

                if pose.header.frame_id.lstrip("/") != "dummy":
                    raise RuntimeError(
                        "Marco inesperado"
                    )

                p = pose.pose.position
                o = pose.pose.orientation

                xyz = np.array([
                    p.x, p.y, p.z
                ]) * 1000

                delta = (
                    np.array(firmware) - xyz
                )

                error = float(
                    np.linalg.norm(delta)
                )

                registro["modelos"][link] = {
                    "marco": pose.header.frame_id,
                    "xyz_mm": xyz.tolist(),
                    "cuaternion_xyzw": [
                        o.x, o.y, o.z, o.w
                    ],
                    "delta_firmware_modelo_mm":
                        delta.tolist(),
                    "error_mm": error
                }

                print("\nEslabon:", link)
                print("XYZ mm:", xyz.round(3))
                print("Delta mm:", delta.round(3))
                print("Error mm:", round(error, 3))

            registros.append(registro)

        print("\n===== RESUMEN =====")

        resumen = {}

        for link in LINKS:

            errores = [
                r["modelos"][link]["error_mm"]
                for r in registros
            ]

            resumen[link] = {
                "error_medio_mm":
                    float(np.mean(errores)),
                "error_maximo_mm":
                    float(np.max(errores))
            }

            print(link, resumen[link])

        informe = {
            "ensayo": "B5-03",
            "tipo": "FK offline mediante MoveIt",
            "poses_historicas": True,
            "tcp_fisico_validado": False,
            "registros": registros,
            "resumen": resumen
        }

        ruta.parent.mkdir(
            parents=True, exist_ok=True
        )

        with ruta.open("x", encoding="utf-8") as f:
            json.dump(
                informe,
                f,
                indent=2,
                ensure_ascii=False
            )

        print("\nInforme:", ruta)

    finally:
        nodo.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
