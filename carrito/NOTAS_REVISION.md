# Notas de revisión del código del carrito (Equipo 4) · 05/12/2026

Origen: `codigo_carrito.zip` y el «Manual del código del carrito · Equipo 4» (`docs/`), de los integrantes del ROSCar. El código se copió **sin cambios**; solo se añadieron `granprix_carrito/test/conftest.py`, `granprix_carrito/config/carrito_oficial_propuesta.yaml`, este archivo y `herramientas/LEEME.md`. `tests/test_carrito.py` corre su `pytest` dentro de la suite del repositorio.

## Pruebas

- Con OpenCV 4.10 y Python 3.10: 21/21 del núcleo pasan. Con OpenCV 5.1 fallan 3 de visión (el `conftest.py` las salta allí; causa sin investigar). Confirmar qué OpenCV tiene el Pi.
- No se probó nada con ROS 2, el carrito real ni el broker.

## Lo que conviene decidir (el código no se tocó)

1. **`max_reintentos: 6`** en `carrito.yaml`. El reglamento permite 2 reintentos de acople automáticos por parada; con más, o con FALLA, hay que declarar la intervención. La propuesta pone 2.
2. **`tol_pos: 0.039` y `tol_ang: 5.9`** contra 4 cm y 6° del reglamento: margen de 1 mm y 0,1°. El brazo compensa hasta ±40 mm y ±6° (en simulación 18/27 de los casos con cuna a 11 cm).
3. **`broker: 127.0.0.1`** en `carrito.yaml` (pista local). El broker del curso es `192.168.50.10`; la propuesta lo restablece.
4. **`predock: 0.0`**: recorre los 2 m y busca el tag recién al llegar; el YAML anterior usaba 0,6.
5. **La escala de giro no converge** (1,00 → 1,21 en la tanda del 04/12) y llegaba a 12–21° de error a casi todas las estaciones; el propio manual lo deja como pendiente (giróscopo u odometría visual).
6. **Cámara sin calibrar** (`fov_h: 52.5`); el error de la pose medida llega directo al brazo.
7. **El pit de E2/E3 duró 14,7–15,9 s con estaciones simuladas** (más de los 10 s). Con el brazo 3, la pinza tarda 1,0 s por acción: medir el intercambio real antes de culpar al carrito.

## Coincidencias con el brazo

`PoseDock(dx, dy, dth)`: dx hacia el tag, dy a la izquierda, dth en grados (antihorario), mismo formato que `app_equipo`. Docks en (0,40; 0,40), (2,40; 0,40), (2,40; 2,40), (0,40; 2,40).
