#!/usr/bin/env python3
"""¿Hay IK sin colisión, con la pinza vertical, sobre la cuna? Solo consulta /compute_ik: no mueve nada.

Geometría PROVISIONAL del enunciado. La escena no se desplaza con la pose del carro. Sin cubo.
Un "no" significa que no se halló solución en estos intentos, no que sea imposible.
"""
import csv
import random
from math import cos, radians, sin

import rclpy
from moveit_msgs.srv import GetPositionIK

LIMITES = [(-2.93, 2.93), (-2.35, 2.35), (-2.61, 2.61), (-2.53, 2.53), (-2.87, 2.87), (-3.14, 3.14)]
NOMBRES = [f"{i}_Joint" for i in range(1, 7)]


def cuna(dist, dx, dy, dth):
    """Centro de la cuna en base_link: carro a 29 cm con giro de -90 grados."""
    a = radians(dth)
    x, y = dx + dist * sin(a), dy - dist * cos(a)
    return 0.29 + y, -x, -0.048


def casos():
    lista = [(0.0, 0.0, t) for t in (0, 6, -6)]
    for k in range(8):
        a = radians(45 * k)
        lista += [(0.04 * cos(a), 0.04 * sin(a), t) for t in (0, 6, -6)]
    return lista


def hay_ik(nodo, cliente, punto, azar):
    for intento in range(16):
        giro = radians(90 * (intento % 4))
        pedido = GetPositionIK.Request()
        ik = pedido.ik_request
        ik.group_name, ik.ik_link_name, ik.avoid_collisions = "arm_group", "tcp_agarre", True
        ik.robot_state.is_diff = True
        ik.robot_state.joint_state.name = NOMBRES
        ik.robot_state.joint_state.position = [azar.uniform(*l) for l in LIMITES]
        ik.pose_stamped.header.frame_id = "base_link"
        p, o = ik.pose_stamped.pose.position, ik.pose_stamped.pose.orientation
        p.x, p.y, p.z = punto
        # eje z de tcp_agarre (la pinza) apuntando hacia abajo, con 'giro' alrededor de la vertical
        o.x, o.y, o.z, o.w = cos(giro / 2), sin(giro / 2), 0.0, 0.0
        ik.timeout.nanosec = 200_000_000
        futuro = cliente.call_async(pedido)
        rclpy.spin_until_future_complete(nodo, futuro, timeout_sec=5.0)
        if not futuro.done():
            raise SystemExit("MoveIt no respondió")
        if futuro.result().error_code.val == 1:
            return True
    return False


def main():
    rclpy.init()
    nodo = rclpy.create_node("prueba_cuna")
    cliente = nodo.create_client(GetPositionIK, "/compute_ik")
    if not cliente.wait_for_service(timeout_sec=15.0):
        raise SystemExit("No aparece /compute_ik: ¿está abierto el demo y con el mismo ROS_DOMAIN_ID?")
    filas = []
    for dist in (0.11, 0.09):
        azar = random.Random(0)
        for dx, dy, dth in casos():
            ok = hay_ik(nodo, cliente, cuna(dist, dx, dy, dth), azar)
            filas.append((int(dist * 100), round(dx * 1000, 1), round(dy * 1000, 1), dth, int(ok)))
            print(f"cuna {dist*100:.0f} cm  dx {dx*1000:+6.1f}  dy {dy*1000:+6.1f}  dth {dth:+d}  {'SI' if ok else 'NO'}")
        buenos = sum(f[4] for f in filas if f[0] == int(dist * 100))
        print(f"==> cuna a {dist*100:.0f} cm: {buenos}/27 con solución sin colisión\n")
    with open("prueba_cuna.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(("cuna_cm", "dx_mm", "dy_mm", "dth_deg", "solucion"))
        w.writerows(filas)
    nodo.destroy_node()
    rclpy.shutdown()


if __name__ == "__main__":
    main()
