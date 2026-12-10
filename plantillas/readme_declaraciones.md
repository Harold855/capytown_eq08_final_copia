# Declaraciones que pide el reto para el README (copiar y completar)

## Integrantes

| Nombre y apellidos | Parte realizada | Rol |
|---|---|---|
| (completar) | | |

## Datos del carrito

- **IP del carrito:** `10.42.0.1` en su propia red (`RosCar1`) y `172.32.1.31` cuando estuvo en la red del laboratorio. Confirmar cuál se usa en la carrera.
- **Tablero:** `http://IP_DEL_CARRITO:8080`.
- **Altura de la cuna sobre el piso (cm, entre 9 y 12):** (medir)

## Sensores usados

- Odometría de las ruedas (`/odom`): para los giros y avances en lazo abierto.
- Cámara USB (Sonix) mirando al frente: solo para medir la pose del AprilTag en cada dock. No sigue ninguna línea.
- IMU (`/imu`): se graba en el bag, pero está **apagada en el control** (`usar_imu: false`).
- Batería (`/battery`): se muestra en el tablero y se graba.
- LiDAR (`/scan`): se graba en el bag, no se usa para navegar.

## Odometría visual (bono)

No se usó.
