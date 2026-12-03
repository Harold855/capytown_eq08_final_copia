"""Mensajes y servicios de MoveIt 2 sustitutos con campos estrictos.

Cada clase solo admite los campos de la definición real de moveit_msgs/geometry_msgs (según su .srv/.msg):
asignar un campo que no existe lanza AttributeError, así que un nombre mal escrito en el código se detecta
en las pruebas y no en el laboratorio.
"""
from types import SimpleNamespace as NS


class Estricto:
    CAMPOS = {}

    def __init__(self):
        for nombre, defecto in self.CAMPOS.items():
            object.__setattr__(self, nombre, defecto() if callable(defecto) else defecto)

    def __setattr__(self, nombre, valor):
        if nombre not in self.CAMPOS:
            raise AttributeError(f"{type(self).__name__} no tiene el campo {nombre}")
        object.__setattr__(self, nombre, valor)


def clase(nombre, campos, **extra):
    return type(nombre, (Estricto,), {"CAMPOS": campos, **extra})


Point = clase("Point", {"x": 0., "y": 0., "z": 0.})
Quaternion = clase("Quaternion", {"x": 0., "y": 0., "z": 0., "w": 1.})
Pose = clase("Pose", {"position": Point, "orientation": Quaternion})
Header = clase("Header", {"stamp": None, "frame_id": ""})
PoseStamped = clase("PoseStamped", {"header": Header, "pose": Pose})
Duration = clase("Duration", {"sec": 0, "nanosec": 0})
JointState = clase("JointState", {"header": Header, "name": list, "position": list, "velocity": list, "effort": list})
RobotState = clase("RobotState", {"joint_state": JointState, "attached_collision_objects": list})
ErrorCode = clase("MoveItErrorCodes", {"val": 0})
Constraints = clase("Constraints", {})
PlanningSceneComponents = clase("PlanningSceneComponents", {"components": 0}, SCENE_SETTINGS=1, ROBOT_STATE=2,
                                ROBOT_STATE_ATTACHED_OBJECTS=4, WORLD_OBJECT_NAMES=8, WORLD_OBJECT_GEOMETRY=16,
                                OCTOMAP=32, TRANSFORMS=64, ALLOWED_COLLISION_MATRIX=128,
                                LINK_PADDING_AND_SCALING=256, OBJECT_COLORS=512)
JointTrajectory = clase("JointTrajectory", {"header": Header, "joint_names": list, "points": list})
JointTrajectoryPoint = clase("JointTrajectoryPoint", {"positions": list, "velocities": list, "accelerations": list,
                                                      "effort": list, "time_from_start": Duration})
RobotTrajectory = clase("RobotTrajectory", {"joint_trajectory": JointTrajectory})
PositionIKRequest = clase("PositionIKRequest", {
    "group_name": "", "robot_state": RobotState, "constraints": Constraints, "avoid_collisions": False,
    "ik_link_name": "", "pose_stamped": PoseStamped, "ik_link_names": list, "pose_stamped_vector": list,
    "timeout": Duration})


def servicio(nombre, peticion, respuesta):
    Req, Res = clase(nombre + "_Request", peticion), clase(nombre + "_Response", respuesta)
    return type(nombre, (), {"Request": Req, "Response": Res})


GetPlanningScene = servicio("GetPlanningScene", {"components": PlanningSceneComponents}, {"scene": object})
GetPositionIK = servicio("GetPositionIK", {"ik_request": PositionIKRequest},
                         {"solution": RobotState, "error_code": ErrorCode})
GetCartesianPath = servicio("GetCartesianPath", {
    "header": Header, "start_state": RobotState, "group_name": "", "link_name": "", "waypoints": list,
    "max_step": 0., "jump_threshold": 0., "prismatic_jump_threshold": 0., "revolute_jump_threshold": 0.,
    "avoid_collisions": False, "path_constraints": Constraints},
    {"start_state": RobotState, "solution": RobotTrajectory, "fraction": 0., "error_code": ErrorCode})
GetStateValidity = servicio("GetStateValidity", {"robot_state": RobotState, "group_name": "", "constraints": Constraints},
                            {"valid": False, "contacts": list, "cost_sources": list})
GetPositionFK = servicio("GetPositionFK", {"header": Header, "fk_link_names": list, "robot_state": RobotState},
                         {"pose_stamped": list, "fk_link_names": list, "error_code": ErrorCode})


class Futuro:
    def __init__(self, resultado):
        self._r = resultado

    def done(self):
        return True

    def result(self):
        return self._r


class Cliente:
    def __init__(self, tipo, manejador):
        self.tipo, self.manejador = tipo, manejador

    def wait_for_service(self, timeout_sec=0.):
        return True

    def call_async(self, peticion):
        if not isinstance(peticion, self.tipo.Request):
            raise TypeError("petición de otro tipo de servicio")
        return Futuro(self.manejador(peticion))

    def remove_pending_request(self, futuro):
        pass


def modulos():
    """Contenido de sys.modules para importar moveit_msgs, geometry_msgs y trajectory_msgs sustitutos."""
    msg = NS(PlanningSceneComponents=PlanningSceneComponents, RobotTrajectory=RobotTrajectory)
    srv = NS(GetCartesianPath=GetCartesianPath, GetPlanningScene=GetPlanningScene, GetPositionFK=GetPositionFK,
             GetPositionIK=GetPositionIK, GetStateValidity=GetStateValidity)
    return {"moveit_msgs": NS(), "moveit_msgs.msg": msg, "moveit_msgs.srv": srv,
            "geometry_msgs": NS(), "geometry_msgs.msg": NS(Pose=Pose, PoseStamped=PoseStamped),
            "trajectory_msgs": NS(), "trajectory_msgs.msg": NS(JointTrajectoryPoint=JointTrajectoryPoint)}
