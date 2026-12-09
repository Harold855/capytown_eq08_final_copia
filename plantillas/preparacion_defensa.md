# Preparación de la defensa · preguntas del docente

Las preguntas salen de la evaluación de otro grupo. Las respuestas describen lo que **el equipo hizo de verdad**, con los puntos débiles dichos tal cual. Nadie debe responder algo que no hizo. Confianza entre corchetes.

## 1. ¿Desde dónde lanzan la ejecución?

- **Carro** (Raspberry Pi, contenedor `ros2_dev`): una terminal arranca el broker y las estaciones simuladas (`pista_local.py --equipo 4`) y otra lanza el carro (`ros2 launch granprix_carrito carrito.launch.py equipo:=4 config:=...carrito.yaml`). Se entra por SSH o escritorio remoto. El **Iniciar** se pulsa en el tablero web `http://IP:8080`. [Seguro]
- **Brazo** (Jetson): `python3 estacion_brazo.py --broker IP --estacion 1`, que escucha la solicitud del carro por MQTT. El pick & place suelto es `pick_place_simple.py ciclo`. [Seguro]
- **Pendiente**: el reto pide `deploy.sh` en las 4 Jetson y **no existe en el repositorio**. Si preguntan, hay que decirlo. [Seguro]

## 2. ¿La interfaz cuenta el timer?

Sí. El tablero muestra cronómetro, vuelta n/4, última vuelta, mejor y delta, y el tiempo por sector (E1 a E2, E2 a E3, E3 a E4, E4 a E1). El cronómetro arranca con la cuenta regresiva de 3 s tras Iniciar y se detiene en FIN. Los tiempos se guardan en `vueltas.csv`. [Seguro]

## 3. ¿Qué algoritmo aplican?

- **Carro**: planificador de tramo (giro = atan2, distancia = hipotenusa), ejecutor en lazo abierto que pide `ángulo / ca` y `distancia / cd`, estimador de escalas `cd` y `ca` (filtro exponencial de paso 0,3 con cambio limitado), reset de pose `map → odom` con la pose medida del AprilTag, y una máquina de estados. [Seguro]
- **Brazo**: teach and replay. Las poses se enseñan a mano, se guardan los ángulos y se repiten con `send_angles`. La pinza se detecta por lectura (6 vacía, 19 con cubo, con cierre a 5). [Seguro]
- **Punto débil**: el piloto de la tanda del 07/12 no corrige su posición. Si llega fuera de 3,9 cm o 5,9°, espera quieto hasta 90 s y pasa a falla. En 14 de 16 paradas alguien lo acercó a mano. [Seguro]

## 4. ¿Odómetro o cámara siguiendo la línea?

**Odometría de las ruedas**, en lazo abierto, corregida con las escalas `cd` y `ca` y con el reset de pose en cada dock. La cámara **no sigue ninguna línea**: solo mide la pose del AprilTag al llegar a cada estación. La IMU está apagada (`usar_imu: false`) y no se usó odometría visual (el bono no se intentó). [Seguro]

## 5. ¿Qué posiciones están fijas?

- **Zona**: docks D1 (40, 40), D2 (240, 40), D3 (240, 240) y D4 (40, 240) cm, con rumbos −90°, 0°, +90° y 180°. Los tags tienen ID igual al número de estación.
- **Brazo**: todas las poses enseñadas son fijas: `reposo`, `alto_origen`, `sobre_origen`, `agarre`, `tránsito`, `sobre_destino` y `deposito`, y los valores de pinza (abrir 100, cerrar 5).
- **Origen del cubo**: una posición única que se repone a mano. **Hay que decir** que el reto prevé 4 ranuras por bandeja y que reponer a mano cuenta como intervención.
- El carro debe llegar a la cruz marcada. El brazo no compensa el desvío del carro. [Seguro]

## 6. ¿El brazo no usa su cámara?

No. El brazo no usa cámara: la pose del carro la mide la cámara del carro y llega por MQTT (`dx`, `dy`, `dθ`). El brazo repite poses enseñadas. Es una limitación: no corrige un cubo mal puesto ni una cuna desplazada. [Seguro]

## 7. ¿Cómo calibraron el brazo y el carro?

- **Carro**: la cámara usa parámetros aproximados (`fx` 859,8; sin distorsión), no una calibración completa. `rumbo_ref` 7,5° compensa el giro de la cámara. Las escalas `cd` y `ca` se **estiman en línea** con las mediciones del tag, no se midieron a mano. Empezaron en 0,95 y 1,00 y terminaron en 0,96 y 1,19. `cd` se estabilizó y `ca` no. [Seguro]
- **Brazo**: no hay calibración cinemática ni calibración mano-ojo. Se midió el error de llegada de las articulaciones (hasta 1,9° en J4), la pinza con y sin cubo, y el tamaño del cubo con cinta. [Seguro]
- **Brazo y carro**: no se calibran entre sí. El carro se coloca en la cruz marcada y el brazo se enseña con el carro ahí. El reto da `docks/dock_frames.yaml` con esa relación, que el equipo no usó. [Probable]

## 8. Cambios de estado

**Carro**

| Estado | Qué pasa | Pasa a |
|---|---|---|
| ESPERA | Sin carrera, hasta Iniciar | CUENTA |
| CUENTA | 3 s de cuenta regresiva | ACOPLANDO |
| NAVEGANDO | Ejecuta giro y avance hacia el siguiente dock | ACOPLANDO |
| ACOPLANDO | Frena, mide el tag y acepta si está dentro de 4 cm y 6° | ESPERANDO, o FALLA |
| ESPERANDO | Envía la solicitud cuando la estación está en ESPERANDO | INTERCAMBIO |
| INTERCAMBIO | La estación cambia la pieza | SALIENDO |
| SALIENDO | Recalibra escalas, resetea la pose | NAVEGANDO, o FIN tras 4 vueltas |
| FALLA | Reintentos agotados o 90 s sin tag o sin entrar en tolerancia. Hace falta un humano | ACOPLANDO tras Reset |

E-stop, bandera roja, sin broker y sin turno **no son estados**: congelan el movimiento y los temporizadores.

**Estación**: LIBRE, ESPERANDO (lista para una solicitud), CAMBIANDO (hace el pick & place), LISTA (publica `resultado`), de vuelta a ESPERANDO. OFFLINE es el estado que deja su mensaje de última voluntad al caerse.

## Preguntas que también pueden hacer

- **¿Qué pasa si el brazo no tiene cubo?** El resultado sale `ok: false` y el carro reintenta y luego pasa a FALLA. No sigue solo.
- **¿Por qué el pit pasó de 10 s?** Con el brazo real solo E1 se probó (unos 8 s), y el carro suma la medición y la espera del ajuste a mano. E2 y E3 usaron estaciones simuladas (13,8 a 15,0 s).
- **¿El carro y el brazo se probaron juntos?** No en pista. El enlace está escrito y probado en local, y el carro y la Jetson estaban en redes distintas.
- **¿Cuántas intervenciones hubo?** Registradas 2 (resets web). Además, 14 de 16 paradas se ajustaron a mano. Hay que declararlo.

## Qué llevar listo

- El tablero abierto y un video de una vuelta para explicar qué pasó en cada parada.
- `vueltas.csv`, `pits.csv` e `intervenciones.csv`.
- Los archivos clave: `piloto.py` (máquina de estados), `calibracion.py` (escalas), `geometria.py` (planificador), `contrato.py` (mensajes), `pick_place_simple.py` y `estacion_brazo.py`.
