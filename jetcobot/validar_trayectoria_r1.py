"""Trayectoria cartesiana preliminar con MoveIt (solo planificación, sin hardware)."""

import copy  # copy.deepcopy: copias de estados para encadenar tramos
import json
import os
from pathlib import Path

import numpy as np  # cálculos numéricos
import rclpy  # cliente ROS 2

from moveit_msgs.srv import (
    GetPositionFK,
    GetCartesianPath,
    GetPlanningScene
)

from moveit_msgs.msg import PlanningSceneComponents

from jetcobot.validar_ik_local import (
    JOINTS,
    estado,
    consultar,
    fk_moveit,
    eje_x,
    xyz
)


# Planifica reposo -> aproximación -> agarre -> ... con /compute_cartesian_path y guarda el resultado.
def main():

    if (
        os.environ.get("ROS_DOMAIN_ID") != "81"
        or os.environ.get("ROS_LOCALHOST_ONLY") != "1"
    ):
        raise RuntimeError("Entorno incorrecto")

    carpeta = Path("experimentos/jetcobot")
    altura = int(os.environ.get("ALTURA_MM", "100"))
    paso = float(os.environ.get("PASO_MM", "2.5"))

    salida = carpeta / f"B07R1_z{altura}_p{paso}.json"

    print("Altura traslado mm:", altura)
    print("Paso cartesiano mm:", paso)

    if salida.exists():
        raise RuntimeError("El informe ya existe")

    datos = json.loads(
        (carpeta / "B06_ik_local.json").read_text()
    )

    inicial = next(
        r for r in datos["registros"]
        if r["nombre"] == "recogida_radial"
        and r["aceptado_simulacion"]
    )

    q = np.radians(inicial["angulos_deg"])

    tcp = datos["tcp_candidato_mm"] / 1000

    limites = np.radians(
        json.loads(
            Path("configuracion/jetcobot.json").read_text()
        )["limites_articulares_deg"]
    )

    objetivos = [
        ("P1_P2_elevacion", [0.215, 0, altura/1000]),
        ("P2_P3_traslado", [0.160, 0, altura/1000]),
        ("P3_P4_descenso", [0.160, 0, 0.060])
    ]

    registros = []

    rclpy.init()

    nodo = rclpy.create_node(
        "eq1_trayectoria_local"
    )

    try:

        fk = nodo.create_client(
            GetPositionFK, "/compute_fk"
        )

        cart = nodo.create_client(
            GetCartesianPath,
            "/compute_cartesian_path"
        )

        escena = nodo.create_client(
            GetPlanningScene,
            "/get_planning_scene"
        )

        for c in [fk, cart, escena]:
            if not c.wait_for_service(timeout_sec=5):
                raise RuntimeError("Servicio no disponible")

        consulta = GetPlanningScene.Request()

        consulta.components.components = (
            PlanningSceneComponents.WORLD_OBJECT_NAMES
            | PlanningSceneComponents.ROBOT_STATE_ATTACHED_OBJECTS
        )

        escena_actual = consultar(
            nodo, escena, consulta
        ).scene

        objetos = [
            o.id
            for o in escena_actual.world.collision_objects
        ]

        adjuntos = [
            o.object.id
            for o in escena_actual.robot_state.attached_collision_objects
        ]

        print("Objetos de la escena:", objetos)
        print("Objetos adjuntos:", adjuntos)

        pose_inicial = fk_moveit(nodo, fk, q)
        direccion = eje_x(pose_inicial)

        for nombre, objetivo in objetivos:

            print("\n=====", nombre, "=====")

            objetivo = np.array(objetivo)

            pose = copy.deepcopy(pose_inicial.pose)

            p6 = objetivo - tcp * direccion

            pose.position.x = float(p6[0])
            pose.position.y = float(p6[1])
            pose.position.z = float(p6[2])

            req = GetCartesianPath.Request()

            req.header.frame_id = "dummy"
            req.group_name = "arm_group"
            req.link_name = "6_Link"

            req.start_state = estado(q)
            req.waypoints = [pose]

            req.max_step = paso / 1000
            req.jump_threshold = 2.0
            req.avoid_collisions = True

            res = consultar(nodo, cart, req)

            trayectoria = res.solution.joint_trajectory

            registro = {
                "tramo": nombre,
                "codigo": res.error_code.val,
                "fraccion": res.fraction,
                "puntos": len(trayectoria.points),
                "aceptado": False
            }

            registros.append(registro)

            print("Codigo:", res.error_code.val)
            print("Fraccion:", res.fraction)
            print("Puntos:", len(trayectoria.points))

            if (
                res.error_code.val != 1
                or res.fraction < 0.999999
                or not trayectoria.points
            ):
                print("Tramo incompleto")
                break

            orden = list(trayectoria.joint_names)

            if set(orden) != set(JOINTS):
                print("Articulaciones inesperadas")
                break

            indices = [
                orden.index(j) for j in JOINTS
            ]

            muestras = np.array([
                [p.positions[i] for i in indices]
                for p in trayectoria.points
            ])

            if not np.all(np.isfinite(muestras)):
                print("Muestras invalidas")
                break

            saltos = np.abs(
                np.diff(
                    np.vstack([q, muestras]),
                    axis=0
                )
            )

            salto_max = float(np.max(saltos))

            dentro = bool(np.all(
                (muestras >= limites[:, 0])
                & (muestras <= limites[:, 1])
            ))

            qf = muestras[-1]

            pf = fk_moveit(nodo, fk, qf)

            tcp_final = xyz(pf) + tcp * eje_x(pf)

            error = float(np.linalg.norm(
                tcp_final - objetivo
            ) * 1000)

            registro.update({
                "salto_max_rad": salto_max,
                "limites_ok": dentro,
                "error_final_mm": error,
                "angulos_finales_deg":
                    np.degrees(qf).tolist(),
                "muestras_rad": muestras.tolist(),
                "aceptado": (
                    dentro
                    and salto_max <= 0.15
                    and error <= 1.0
                )
            })

            print("Salto maximo rad:", salto_max)
            print("Limites OK:", dentro)
            print("Error final mm:", error)
            print("Aceptado:", registro["aceptado"])

            if not registro["aceptado"]:
                break

            # Continuar desde el final del tramo anterior
            q = qf

        informe = {
            "ensayo": "B5-05-R1",
            "altura_traslado_mm": altura,
            "paso_mm": paso,
            "solo_simulacion": True,
            "geometria_hipotetica": True,
            "autorizado_movimiento_fisico": False,
            "objetos_escena": objetos,
            "objetos_adjuntos": adjuntos,
            "tramos": registros,
            "secuencia_completa": (
                len(registros) == len(objetivos)
                and all(
                    r["aceptado"] for r in registros
                )
            )
        }

        with salida.open("x", encoding="utf-8") as f:
            json.dump(informe, f, indent=2)

        print("\nSecuencia completa:",
              informe["secuencia_completa"])

        print("Informe:", salida)

    finally:
        nodo.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
