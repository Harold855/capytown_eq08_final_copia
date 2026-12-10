#!/usr/bin/env bash
# Despliega la estación del brazo en ESTA Jetson: trae el tag del repositorio y deja corriendo el programa con su rol.
#
#   ./estacion/deploy/deploy.sh --tag v1.0-final --estacion 2 --broker 192.168.50.10
#   ./estacion/deploy/deploy.sh --parar
#   ./estacion/deploy/deploy.sh --estado
#
# El rol, el broker y el equipo también pueden venir de /etc/granprix/estacion.env (ver estacion.env.ejemplo)
# o de las variables GRANPRIX_ESTACION, GRANPRIX_BROKER, GRANPRIX_EQUIPO y GRANPRIX_TAG.
# Si algo falla vuelve a la versión anterior y sale con código distinto de cero.
set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ENV_ARCHIVO="${GRANPRIX_ENV:-/etc/granprix/estacion.env}"
[ -f "$ENV_ARCHIVO" ] && . "$ENV_ARCHIVO"

ESTACION="${GRANPRIX_ESTACION:-}"
BROKER="${GRANPRIX_BROKER:-}"
PUERTO_BROKER="${GRANPRIX_PUERTO_BROKER:-1883}"
EQUIPO="${GRANPRIX_EQUIPO:-4}"
TAG="${GRANPRIX_TAG:-}"
DIR_ESTADO="${GRANPRIX_ESTADO_DIR:-$HOME/.granprix}"
USAR_GIT=1
SIMULADO=0
ORDEN=desplegar
EXTRA=()

uso() { sed -n '2,11p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

while [ $# -gt 0 ]; do
  case "$1" in
    --tag) TAG="$2"; shift 2 ;;
    --estacion) ESTACION="$2"; shift 2 ;;
    --broker) BROKER="$2"; shift 2 ;;
    --puerto-broker) PUERTO_BROKER="$2"; shift 2 ;;
    --equipo) EQUIPO="$2"; shift 2 ;;
    --sin-git) USAR_GIT=0; shift ;;
    --simulado) SIMULADO=1; shift ;;
    --parar) ORDEN=parar; shift ;;
    --estado) ORDEN=estado; shift ;;
    --reiniciar) EXTRA+=(--reiniciar); shift ;;
    --ayuda|-h) uso; exit 0 ;;
    *) echo "Opción desconocida: $1" >&2; uso >&2; exit 2 ;;
  esac
done

case "$ESTACION" in
  1|2|3|4) ;;
  *) echo "Falta el rol: usa --estacion N (1 a 4) o GRANPRIX_ESTACION" >&2; exit 2 ;;
esac
BROKER="${BROKER:-127.0.0.1}"
mkdir -p "$DIR_ESTADO"
PIDFILE="$DIR_ESTADO/estacion_${ESTACION}.pid"
LOG="$DIR_ESTADO/estacion_${ESTACION}.log"

esta_viva() { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; }

parar() {
  if esta_viva; then
    pid="$(cat "$PIDFILE")"
    kill "$pid" 2>/dev/null || true
    for _ in 1 2 3 4 5 6; do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
    echo "estación $ESTACION detenida (pid $pid)"
  else
    echo "estación $ESTACION no estaba corriendo"
  fi
  rm -f "$PIDFILE"
}

case "$ORDEN" in
  parar) parar; exit 0 ;;
  estado)
    if esta_viva; then echo "estación $ESTACION corriendo (pid $(cat "$PIDFILE"))"; tail -n 5 "$LOG" 2>/dev/null || true; exit 0; fi
    echo "estación $ESTACION detenida"; exit 1 ;;
esac

cd "$RAIZ"
ANTERIOR=""
if [ "$USAR_GIT" -eq 1 ]; then
  ANTERIOR="$(git rev-parse HEAD)"
  git fetch --tags --quiet origin
  if [ -n "$TAG" ]; then
    git checkout --quiet "$TAG"
  else
    git pull --ff-only --quiet
  fi
  echo "código en $(git rev-parse --short HEAD)${TAG:+ ($TAG)}"
fi

volver_atras() {
  if [ -n "$ANTERIOR" ]; then
    echo "vuelvo a la versión anterior ($ANTERIOR)" >&2
    git checkout --quiet "$ANTERIOR" || true
  fi
}

ARGS=(--estacion "$ESTACION" --broker "$BROKER" --puerto-broker "$PUERTO_BROKER" --equipo "$EQUIPO")
[ "$SIMULADO" -eq 1 ] && ARGS+=(--sin-brazo)

if ! command -v python3 >/dev/null; then echo "no hay python3" >&2; volver_atras; exit 1; fi
if [ "$SIMULADO" -eq 0 ] && ! python3 -c "import pymycobot" 2>/dev/null; then
  echo "falta pymycobot (pip install pymycobot)" >&2; volver_atras; exit 1
fi
if ! python3 -m estacion.roles.estacion "${ARGS[@]}" --solo-verificar; then
  echo "las poses de la estación $ESTACION están incompletas" >&2; volver_atras; exit 1
fi

parar
: > "$LOG"
nohup python3 -u -m estacion.roles.estacion "${ARGS[@]}" --si "${EXTRA[@]+"${EXTRA[@]}"}" >> "$LOG" 2>&1 &
echo $! > "$PIDFILE"

for _ in $(seq 1 30); do
  sleep 0.5
  if ! esta_viva; then break; fi
  if grep -q "esperando al carro" "$LOG" 2>/dev/null; then
    echo "estación $ESTACION lista (pid $(cat "$PIDFILE")), log en $LOG"
    exit 0
  fi
done

echo "la estación $ESTACION no arrancó. Últimas líneas del log:" >&2
tail -n 15 "$LOG" >&2 || true
parar >/dev/null 2>&1 || true
volver_atras
exit 1
