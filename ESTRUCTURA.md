# Estructura del repositorio · Equipo 4 (actualizado 06/12/2026)

Decisión del equipo: **el programa del carro es `carrito/`**, porque es el que ya se probó en el ROSCar real con los AprilTags. `roscar/` queda como código alternativo, sin uso en la carrera.

| Carpeta | Qué es | Estado |
|---|---|---|
| `carrito/` | Paquete ROS 2 `granprix_carrito` del carro (piloto, cámara, puente MQTT, tablero, grabador), sus herramientas y el manual. Es lo que corre en el Pi5 | **Principal.** Probado en el carro con estaciones simuladas |
| `roscar/` | Primer código del carro hecho en este repositorio (navegación, pit, reset, evidencia, tablero) | **Alternativo, sin uso.** Solo probado en simulación. No se borra: sus herramientas siguen sirviendo (ver abajo) |
| `jetcobot/` | Herramientas de laboratorio del brazo: diagnóstico, consola web, `ensenar_poses`, pinza, articulaciones, poses, MoveIt, validación de registros | En uso (brazo 3) |
| `modelo_jetcobot/` | URDF y configuración MoveIt del fabricante, copiados **sin cambios**. No modificar | Referencia |
| `app_equipo/` | Estrategia de cambio de pieza E1–E4 (lo que se desplegaría en la Jetson). No debe importar `jetcobot`, `roscar` ni ROS (`tests/test_despliegue.py`) | En desarrollo |
| `banco/` | Pruebas sintéticas de la estación y de la tanda (datos virtuales, no son evidencia) | Pruebas |
| `configuracion/` | JSON con parámetros, mesas, medidas y referencias del modelo | En uso |
| `plantillas/` | Guion y checklist de laboratorio, plantillas de registros, predicción e informe | En uso |
| `experimentos/`, `bitacora/` | Datos y notas de las sesiones | Evidencia |
| `vendor/granprix/` | Repositorio del curso, sin modificar | Referencia |

## Lo que sigue usándose de `roscar/`

- `roscar/herramientas/simulador_prediccion.py`: port del simulador de la predicción.
- `roscar/herramientas/verificar.py`: revisa qué falta en los JSON de `configuracion/` (también el de `jetcobot.json`).
- El resto de `roscar/` (carrera, pit, reset, evidencia) no es lo que corre en el carro.

## Pendiente de la reorganización

Mover `roscar/` y `modelo_jetcobot/` bajo `carrito/` y `estacion/` (como pide el reto) toca unas 69 referencias y cambia los comandos que ya están en los cuadernos de laboratorio. Se hará **después de la presentación del lunes 07/12**, en una rama aparte.
