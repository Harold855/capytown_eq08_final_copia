#!/usr/bin/env bash
# Inventario de solo lectura del ROS 2 de la Jetson para el bloque 2.2 (cinemática y MoveIt 2).
#
# NO abre el puerto serie, NO lanza nodos ni launches, NO cambia ROS_DOMAIN_ID, NO instala nada,
# NO detiene servicios. Solo lee archivos y consulta el grafo ROS que ya esté corriendo.
#
# Uso, desde la raíz del proyecto:
#   bash jetcobot/inspeccion_ros.sh            # escribe experimentos/inspeccion_ros_<fecha>.txt
#   bash jetcobot/inspeccion_ros.sh /ruta/al/workspace   # además busca en ese workspace
set -u
mkdir -p experimentos
SALIDA="experimentos/inspeccion_ros_$(date +%Y%m%d_%H%M%S).txt"
EXTRA="${1:-}"
T=8   # segundos máximos por consulta al grafo ROS

seccion() { printf '\n===== %s =====\n' "$1"; }
cmd() { printf '$ %s\n' "$*"; timeout "$T" bash -c "$*" 2>&1 | head -n 200; }

{
seccion "Identidad"
date; hostname; uname -m; lsb_release -ds 2>/dev/null; python3 --version
printenv ROS_DISTRO ROS_DOMAIN_ID ROS_LOCALHOST_ONLY RMW_IMPLEMENTATION AMENT_PREFIX_PATH | sed 's/:/\n    /g'

if ! command -v ros2 >/dev/null; then
  seccion "ros2 no está en el PATH de esta shell"
  echo "Cargar con: source /opt/ros/humble/setup.bash (y el install/setup.bash del workspace del fabricante, si existe)"
fi

seccion "Paquetes relevantes"
cmd "ros2 pkg list | grep -Ei 'moveit|mycobot|jetcobot|cobot|robot_state_publisher|joint_state|xacro|ros2_control|controller'"

seccion "Workspaces candidatos (install/setup.bash)"
for d in "$HOME" /opt /root ${EXTRA:+"$EXTRA"}; do
  find "$d" -maxdepth 4 -path '*/install/setup.bash' 2>/dev/null
done | sort -u

seccion "Archivos de modelo y MoveIt (URDF, xacro, SRDF, kinematics, límites, controladores, launch)"
RAICES=$(printf '%s\n' ${AMENT_PREFIX_PATH//:/ } "$HOME" ${EXTRA:+"$EXTRA"} | sort -u)
for r in $RAICES; do
  find "$r" -maxdepth 7 \( -path '*/build/*' -o -path '*/log/*' -o -path '*/.git/*' \) -prune -o -type f \
    \( -iname '*.urdf' -o -iname '*.xacro' -o -iname '*.srdf' -o -iname 'kinematics.yaml' \
       -o -iname 'joint_limits.yaml' -o -iname '*controllers*.yaml' -o -iname '*.launch.py' \) -print 2>/dev/null \
    | grep -Ei 'cobot|280|jetcobot|moveit'
done | sort -u | head -n 300

seccion "Contenido de kinematics.yaml, joint_limits.yaml y SRDF de paquetes mycobot/jetcobot"
for r in $RAICES; do
  find "$r" -maxdepth 7 -path '*/build/*' -prune -o -type f \( -iname 'kinematics.yaml' -o -iname 'joint_limits.yaml' -o -iname '*.srdf' \) -print 2>/dev/null \
    | grep -Ei 'cobot|280'
done | sort -u | head -n 10 | while read -r f; do echo "--- $f"; head -n 120 "$f"; done

seccion "Grafo ROS en ejecución (solo consulta)"
cmd "ros2 node list"
cmd "ros2 topic list -t | grep -Ei 'joint_states|robot_description|planning_scene|trajectory|display|tf'"
cmd "ros2 service list -t | grep -Ei 'compute_ik|compute_fk|cartesian_path|planning_scene|state_validity|plan_kinematic'"
cmd "ros2 action list -t"

seccion "robot_description publicado (si hay robot_state_publisher)"
if timeout "$T" ros2 node list 2>/dev/null | grep -q robot_state_publisher; then
  N=$(timeout "$T" ros2 node list | grep robot_state_publisher | head -n1)
  timeout "$T" ros2 param get "$N" robot_description --hide-type 2>/dev/null > experimentos/robot_description_publicado.urdf \
    && echo "Guardado en experimentos/robot_description_publicado.urdf ($(wc -c < experimentos/robot_description_publicado.urdf) bytes)"
  grep -Eo '<joint name="[^"]+" type="[^"]+"' experimentos/robot_description_publicado.urdf 2>/dev/null
else
  echo "No hay robot_state_publisher corriendo: no se lanza ninguno desde aquí."
fi

seccion "Procesos que usan el brazo (solo lectura, sin tocar)"
ls -l /dev/mycobot /dev/ttyUSB* /dev/ttyACM* 2>&1
fuser -v /dev/ttyUSB0 2>&1
# Solo ejecutable y primer argumento: los demás argumentos podrían llevar credenciales.
ps -eo pid=,user=,etime=,args= | grep -Ei 'mycobot|jetcobot|move_group|ros2 launch|app_jetcobot|agent' \
  | grep -v -e grep -e inspeccion_ros | awk '{print $1, $2, $3, $4, $5}'

seccion "Python: módulos disponibles para las herramientas del equipo"
python3 - <<'PY'
import importlib
for m in ("numpy", "rclpy", "moveit_msgs", "pymycobot", "cv2", "pydantic"):
    try:
        mod = importlib.import_module(m)
        print(f"{m:12s} OK  {getattr(mod, '__version__', '')}")
    except Exception as e:
        print(f"{m:12s} NO  ({type(e).__name__})")
PY
} | tee "$SALIDA"

echo
echo "Informe: $SALIDA  (revísalo antes de compartirlo; no debería contener claves)"
