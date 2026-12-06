# herramientas del carrito

- `calibrar_camara.py`: calibra la cámara con un tablero de ajedrez (fx, fy, cx, cy, distorsión para el YAML). La tanda del 04/12 usó `fov_h: 52.5` sin calibrar.
- `validar_evidencia.py <carpeta>`: comprueba los 5 CSV, un video por vuelta y el bag antes de entregar.
- `pista_local.py`: broker MQTT + Race Control mínimo + 4 estaciones simuladas. **Necesita** `estacion/src/supervisor_provisional` del repositorio `capytown_eqNN_final`, que **no** se copió aquí: esas estaciones simuladas no son el programa del brazo de este repositorio (`app_equipo`). Sin esa carpeta, usar `--sin-estaciones`.
