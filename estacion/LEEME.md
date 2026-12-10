# Estación del brazo con rol por parámetro (E1 a E4)

Un solo programa (`roles/estacion.py`) que sirve a las cuatro estaciones del reto. Recibe la solicitud del carro por MQTT, hace los pick & place del rol con **poses enseñadas** y devuelve el resultado. Está probado con un brazo simulado y con un broker MQTT real. **No se ha probado con el brazo real ni con el carro.**

## Qué hace cada rol

| Estación | En la vuelta k hace | Deja en el carro |
|---|---|---|
| E1 | almacén k → cuna | A |
| E2 | cuna → recepción k, y luego almacén k → cuna | B |
| E3 | cuna → recepción k, y luego almacén k → cuna | C |
| E4 | cuna → recepción k | nada |

Las 4 ranuras de cada bandeja se usan una por vuelta. El contador de vuelta se guarda en `~/.granprix/estacion_N.json`, así que un reinicio no repite una ranura. Si falla la segunda operación, el reintento no repite la primera.

## Archivos

- `roles/estacion.py`: el programa (núcleo sin red y servicio MQTT).
- `roles/poses.py`: carga y valida el JSON de poses; dice qué falta.
- `roles/brazo.py`: brazo real (`pymycobot`) y brazo simulado con cubos.
- `roles/ensenar.py`: enseña las poses leyendo el brazo; calibra la pinza.
- `roles/mqtt_min.py`: cliente MQTT sin dependencias.
- `roles/poses/poses_E1..E4.json`: plantillas vacías (todo `null`). Hay que enseñarlas en cada brazo.
- `deploy/deploy.sh`: despliegue en la Jetson (ver abajo).

## Poses por estación

Cada JSON tiene `reposo`, `transito` y `espera` opcionales, `cuna`, `almacen` (E1 a E3) y `recepcion` (E2 a E4). Cada lugar tiene `sobre` (unos 4 a 5 cm arriba) y `pose` (contacto). Más `pinza` (`abrir`, `cerrar`, `vacia`, `con_pieza`, `tol`) y las velocidades `vel`, `vel_fino`, `vel_pinza`. El programa no arranca mientras falte algo.

```bash
python3 -m estacion.roles.ensenar --estacion 2 --calibrar-pinza     # lectura de la pinza vacía y con cubo
python3 -m estacion.roles.ensenar --estacion 2                      # lee el brazo en cada pose que falta
python3 -m estacion.roles.ensenar --estacion 2 --pose almacen3.sobre
python3 -m estacion.roles.estacion --estacion 2 --solo-verificar
```

Por omisión `ensenar` **no suelta el torque**: el operador lleva el brazo a la pose por otro medio (consola, `ensenar_poses`) y pulsa Enter para leerla. `--soltar-torque` guía a mano y siempre recupera el torque, pero solo con el brazo sujeto y con autorización.

## Ejecutar

```bash
# sin brazo, contra el broker del carro
python3 -m estacion.roles.estacion --estacion 1 --sin-brazo --broker 172.32.1.31
# con el brazo real, en reposo y con la mano en el paro
python3 -m estacion.roles.estacion --estacion 1 --broker 172.32.1.31
```

Opciones útiles: `--reiniciar` (ranura 1, almacenes recargados), `--ranura N`, `--reconciliado` (tras una parada, cuando cuna, pinza y bandejas están en orden), `--no-estricto` (no exige que `pieza_trae` coincida con el rol).

## Qué valida antes de moverse

Pose dentro de 4 cm y 6°, dock correcto, sin bandera roja, turno del equipo, estación libre y `pieza_trae` igual a lo que el rol recibe. Un rechazo responde `ok: false` con el motivo y **no mueve el brazo**. Si el brazo no llega a una pose o hay bandera roja a mitad del cambio, se detiene, queda en «requiere revisión» y rechaza todo hasta `--reconciliado`.

## Despliegue

`deploy/deploy.sh` corre en cada Jetson: trae el tag (`git fetch --tags` y `git checkout`), comprueba `pymycobot` y las poses, detiene la versión anterior, arranca la estación y espera a que diga «esperando al carro». Si algo falla, vuelve a la versión anterior y sale con código 1. También `--parar` y `--estado`.

```bash
./estacion/deploy/deploy.sh --tag v1.0-final --estacion 2 --broker 192.168.50.10
```

El rol, el broker y el equipo pueden venir de `/etc/granprix/estacion.env` (ver `estacion.env.ejemplo`). Probado con repositorio local, tag, rollback y brazo simulado. No probado en una Jetson.

## Límites que conviene conocer

- Las poses son **fijas**: no compensa `dx`, `dy`, `dθ` del carro dentro de la tolerancia. Hay que medir cuánto desvío tolera la cuna.
- Usa `pymycobot` directo. El reto habla de un guardián entre el worker y el brazo. Confirmar con el docente cómo se conecta.
- Las poses enseñadas en un brazo no sirven en otro sin comprobarlas.
- La mesa de pit y la ménsula de la cuna oficial no se han medido. Las poses salen de lo que se enseñe.

## Pruebas

```bash
python3 -m unittest tests.test_estacion_roles
```

19 pruebas: validación de poses, las 4 vueltas de las 4 estaciones con la pieza A, B, C en orden, falta de cubo y reintento, estado en disco, rechazos, parada a mitad, enseñanza y un ciclo completo por un broker MQTT real.
