# Entorno RC-0: fija ROS_DOMAIN_ID=8 en esta terminal.

DOMINIO_RETO=8
if [ "${RC0_ENSAYO:-0}" = "1" ] && [ -n "${RC0_DOMAIN_ID:-}" ]; then
  export ROS_DOMAIN_ID="$RC0_DOMAIN_ID"
  echo "AVISO: modo ENSAYO, ROS_DOMAIN_ID=$ROS_DOMAIN_ID (no es el dominio del reto: $DOMINIO_RETO)"
else
  [ -n "${RC0_DOMAIN_ID:-}" ] && [ "$RC0_DOMAIN_ID" != "$DOMINIO_RETO" ] && \
    echo "AVISO: se ignora RC0_DOMAIN_ID=$RC0_DOMAIN_ID; el reto usa $DOMINIO_RETO (para ensayos: RC0_ENSAYO=1)"
  export ROS_DOMAIN_ID="$DOMINIO_RETO"
fi
export ODOM_TOPIC="${ODOM_TOPIC:-}"
echo "ROS_DOMAIN_ID=$ROS_DOMAIN_ID  ODOM_TOPIC=${ODOM_TOPIC:-(sin definir: se autodetecta)}"
