#!/usr/bin/env bash
# Graba un bag de RC-0 con nombre único.

[ -f /opt/ros/humble/setup.bash ] && source /opt/ros/humble/setup.bash
[ -f /root/yahboomcar_ws/install/setup.bash ] && source /root/yahboomcar_ws/install/setup.bash

PREFIJO="${1:?Uso: grabar_bag.sh <prefijo> [carpeta_salida]   (p. ej. rc0_recta_c1)}"
SALIDA="${2:-bags}"

command -v ros2 >/dev/null 2>&1 || { echo "ros2 no está en el PATH: ¿el contenedor y el entorno estan cargados?"; exit 1; }

TOPIC="${ODOM_TOPIC:-}"
if [ -z "$TOPIC" ]; then
  TOPIC="$(timeout 10 ros2 topic list -t 2>/dev/null | awk '$2=="[nav_msgs/msg/Odometry]"{print $1}' | tr '\n' ' ')"
  if [ -z "${TOPIC// /}" ]; then
    echo "ERROR: no hay ningún topic nav_msgs/msg/Odometry. ¿Agent caído, dominio distinto o bringup sin lanzar?"; exit 2
  fi
fi

if timeout 10 ros2 topic list 2>/dev/null | grep -qx "/battery"; then EXTRA="/battery"; else EXTRA=""; fi

mkdir -p "$SALIDA" || exit 1
NOMBRE="$SALIDA/${PREFIJO}_$(date +%Y%m%d_%H%M%S)"
if [ -e "$NOMBRE" ]; then echo "ERROR: $NOMBRE ya existe; no se sobrescribe."; exit 3; fi

echo "Grabando: $TOPIC /cmd_vel /tf $EXTRA  ->  $NOMBRE   (si salen /odom_raw y /odom, se graban ambos)"
echo "Ctrl+C para terminar. Al acabar, revisa:  ros2 bag info $NOMBRE"
exec ros2 bag record --include-unpublished-topics $TOPIC /cmd_vel /tf $EXTRA -o "$NOMBRE"
