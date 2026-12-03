import rclpy
from moveit_msgs.srv import GetPlanningScene, GetStateValidity

rclpy.init()
n = rclpy.create_node('diag_colision')

def llamar(tipo, nombre, req):
    c = n.create_client(tipo, nombre)
    if not c.wait_for_service(timeout_sec=10):
        raise SystemExit('No responde ' + nombre)
    f = c.call_async(req)
    rclpy.spin_until_future_complete(n, f, timeout_sec=10)
    return f.result()

req = GetPlanningScene.Request()
req.components.components = 1023
estado = llamar(GetPlanningScene, '/get_planning_scene', req).scene.robot_state
print('articulaciones', [round(q, 3) for q in estado.joint_state.position])
print('adjuntos', [o.object.id for o in estado.attached_collision_objects])
r = llamar(GetStateValidity, '/check_state_validity',
           GetStateValidity.Request(robot_state=estado, group_name='arm_group'))
print('valido', r.valid)
for par in sorted({(c.contact_body_1, c.contact_body_2) for c in r.contacts}):
    print('choca:', *par)
rclpy.shutdown()
