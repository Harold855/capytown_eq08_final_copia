#!/usr/bin/env bash
# Ejecuta las pruebas de software del repositorio.

set -u
cd "$(dirname "${BASH_SOURCE[0]}")/.." || exit 1
rc=0
for d in tests/roscar_v01 tests/integracion tests/geometria_dock tests/estacion tests/jetcobot_v01 tests/carrito tests/evidencia tests/comun tests/vision; do
  [ -d "$d" ] || continue
  echo "=== $d"
  python3 -m unittest discover -s "$d" -v 2>&1 | tail -n 6
  [ "${PIPESTATUS[0]}" -eq 0 ] || rc=1
done
[ "$rc" -eq 0 ] && echo "TODO OK" || echo "HAY FALLAS"
exit $rc
