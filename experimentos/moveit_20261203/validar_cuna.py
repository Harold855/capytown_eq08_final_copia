"""Valida en SIMULACION reposo -> sobre la cuna -> cuna -> sobre la cuna con jetcobot/moveit.py.
No mueve el brazo. La envolvente de pinza+cubo, la velocidad y la escena son PROVISIONALES."""
import csv, json, os, sys
from pathlib import Path
from time import monotonic
from types import SimpleNamespace

PROYECTO = Path(os.path.expanduser('~/granprix/final/capytown_eq1_granprix'))
sys.path.append(str(PROYECTO))

import rclpy
from geometry_msgs.msg import Pose
from moveit_msgs.msg import AttachedCollisionObject, CollisionObject, PlanningScene
from moveit_msgs.srv import ApplyPlanningScene
from shape_msgs.msg import SolidPrimitive

from jetcobot.moveit import abrir_moveit, duracion_s

# envolvente en 6_Link (herramienta = +x): de x=25 mm a x=139 mm, seccion 70 x 70 mm (SIN MEDIR)
X0, X1, LADO = 0.025, 0.139, 0.070


def adjuntar(nodo):
    caja = SolidPrimitive(type=SolidPrimitive.BOX, dimensions=[X1 - X0, LADO, LADO])
    p = Pose()
    p.position.x = (X0 + X1) / 2
    p.orientation.w = 1.0
    o = CollisionObject(id='pinza_cubo', primitives=[caja], primitive_poses=[p], operation=CollisionObject.ADD)
    o.header.frame_id = '6_Link'
    escena = PlanningScene(is_diff=True)
    escena.robot_state.is_diff = True
    escena.robot_state.attached_collision_objects = [
        AttachedCollisionObject(link_name='6_Link', object=o, touch_links=['6_Link', '5_Link', 'camera_link', 'jiazhua_Link'])]
    cliente = nodo.create_client(ApplyPlanningScene, '/apply_planning_scene')
    if not cliente.wait_for_service(timeout_sec=10):
        raise SystemExit('No esta move_group (/apply_planning_scene)')
    futuro = cliente.call_async(ApplyPlanningScene.Request(scene=escena))
    rclpy.spin_until_future_complete(nodo, futuro, timeout_sec=10)
    if not futuro.done() or not futuro.result().success:
        raise SystemExit('No se pudo adjuntar la envolvente')


def main():
    datos = json.loads((PROYECTO / 'configuracion/moveit.json').read_text())
    # solo en memoria: moveit.json no se modifica
    datos.update(tcp='tcp_agarre', objetos_requeridos=['mesa', 'carro', 'antena', 'mensula'],
                 envolvente_adjunta='pinza_cubo', velocidad_articular_rad_s=0.3, plazo_s=30.0)
    rclpy.init()
    nodo = rclpy.create_node('validar_cuna')
    adjuntar(nodo)
    filas = []
    with abrir_moveit(datos, (180.0, 0.0), nodo=nodo) as plan:
        escena = plan.leer_escena(monotonic() + 15, None)
        for dx in (-0.04, 0.0, 0.04):
            for dy in (-0.04, 0.0, 0.04):
                for dth in (-6, 0, 6):
                    from math import cos, sin, radians
                    x = dx + 0.11 * sin(radians(dth))
                    y = dy - 0.11 * cos(radians(dth))
                    fila, error = None, ''
                    for giro in (0, 90, 180, 270):
                        def punto(z):
                            return SimpleNamespace(x=0.29 + y, y=-x, z=z, rx=180.0, ry=0.0, yaw=float(dth + giro))
                        try:
                            t = plan.planificar(escena.robot_state, [punto(0.012), punto(-0.048), punto(0.012)],
                                                monotonic() + 30, None)
                        except (ValueError, TimeoutError) as e:
                            error = str(e)
                            continue
                        fila = [dx, dy, dth, 'OK', giro, '/'.join(s.modo for s in t), round(duracion_s(t), 2), '']
                        break
                    fila = fila or [dx, dy, dth, 'NO', '', '', '', error]
                    filas.append(fila)
                    print(*fila, flush=True)
    with open('validar_cuna.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['dx_m', 'dy_m', 'dth_deg', 'resultado', 'giro_deg', 'modos', 'duracion_s', 'motivo'])
        w.writerows(filas)
    print('==> trayectorias validas (simulacion):', sum(r[3] == 'OK' for r in filas), '/', len(filas))
    nodo.destroy_node()
    rclpy.shutdown()


if __name__ == '__main__':
    main()
