#!/usr/bin/env python3
"""Escena de colisión de E1, PROVISIONAL (medidas del enunciado, no medidas en el laboratorio).

Marco base_link del brazo, metros. +x va del brazo al centro del dock. El tablero de la mesa es z = 0.
No incluye bandejas ni la envolvente de pinza y pieza. Requiere move_group en marcha.
"""
import rclpy
from geometry_msgs.msg import Pose
from moveit_msgs.msg import CollisionObject, PlanningScene
from moveit_msgs.srv import ApplyPlanningScene
from shape_msgs.msg import SolidPrimitive

# id: (x_min, x_max, y_min, y_max, z_min, z_max)
CAJAS = {
    # mesa 22 x 36 cm, 18 mm; se supone el brazo centrado; 1 mm bajo la base para no tocarla
    "mesa": (-0.11, 0.11, -0.18, 0.18, -0.019, -0.001),
    # carro 15,3 x 23,8 cm centrado a 29 cm del brazo, desde el piso (z = -0,158)
    "carro": (0.2135, 0.3665, -0.119, 0.119, -0.158, -0.063),
    # antena y LiDAR: hasta 12,5 cm sobre el piso
    "antena": (0.26, 0.32, -0.03, 0.03, -0.063, -0.033),
    # mensula lateral 8 cm hacia el brazo; su cara queda bajo el cubo de 25 mm
    "mensula": (0.14, 0.2135, -0.04, 0.04, -0.073, -0.063),
}


def caja(nombre, limites):
    x0, x1, y0, y1, z0, z1 = limites
    objeto = CollisionObject(id=nombre, operation=CollisionObject.ADD)
    objeto.header.frame_id = "base_link"
    figura = SolidPrimitive(type=SolidPrimitive.BOX, dimensions=[x1 - x0, y1 - y0, z1 - z0])
    pose = Pose()
    pose.position.x, pose.position.y, pose.position.z = (x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2
    pose.orientation.w = 1.0
    objeto.primitives, objeto.primitive_poses = [figura], [pose]
    return objeto


def main():
    rclpy.init()
    nodo = rclpy.create_node("escena_e1")
    try:
        cliente = nodo.create_client(ApplyPlanningScene, "/apply_planning_scene")
        if not cliente.wait_for_service(timeout_sec=15.0):
            raise SystemExit("No aparece /apply_planning_scene: ¿está abierto el demo y con el mismo ROS_DOMAIN_ID?")
        escena = PlanningScene(is_diff=True)
        escena.robot_state.is_diff = True
        escena.world.collision_objects = [caja(n, v) for n, v in CAJAS.items()]
        futuro = cliente.call_async(ApplyPlanningScene.Request(scene=escena))
        rclpy.spin_until_future_complete(nodo, futuro, timeout_sec=15.0)
        if not futuro.done() or not futuro.result().success:
            raise SystemExit("MoveIt no confirmó la escena")
        print("Escena provisional cargada:", ", ".join(CAJAS))
    finally:
        nodo.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
