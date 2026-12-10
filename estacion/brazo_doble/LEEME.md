# Segundo pick & place: de la cuna al depósito

Extiende el programa que ya funcionó (`pick_place_simple.py` y `estacion_brazo.py`) sin modificarlos. Probado con un brazo simulado y con MQTT. **No probado con un brazo real.**

## Archivos (van en la misma carpeta que los de ustedes, por ejemplo `~/capytown_eq04/`)

- `ciclo_doble.py`: acepta todos los comandos de `pick_place_simple.py` y añade las poses `sobre_salida` y `salida` y el comando `doble`.
- `estacion_brazo_doble.py`: como `estacion_brazo.py`, pero antes de cargar el cubo nuevo saca el que haya en la cuna.

## Qué hace

1. Cuna → depósito: va a `sobre_destino`, baja a `deposito` (la pose donde se soltó el cubo), cierra la pinza, comprueba que agarró, sube, va a `sobre_salida`, baja a `salida`, abre y sube. Vuelve a la espera sobre el origen.
2. Origen → cuna: el ciclo de siempre.

`--doble-desde N`: los N−1 primeros cambios hacen solo origen → cuna (la primera vuelta de E1). Con `--doble-desde 1` siempre hace los dos. Con la cuna **vacía** (el carro vuelve vacío tras E4), por omisión **salta** el primer paso sin error. `--cuna-vacia error` lo trata como falla.

Si el segundo paso falla, el reintento no repite el primero.

## Enseñar el depósito y probar (con el brazo, sin carro)

```bash
python3 ciclo_doble.py ensenar sobre_salida salida     # sostener el brazo, como con las otras poses
python3 ciclo_doble.py ir sobre_salida --vel 10
python3 ciclo_doble.py ir salida --vel 10
python3 ciclo_doble.py doble --n 1 --vel 20            # cuna → depósito y origen → cuna
```

Elijan el depósito al lado del brazo, fuera del camino del carro y a más de 8 cm de la cuna y del origen.

## Con el carro

```bash
python3 estacion_brazo_doble.py --broker 172.32.1.31 --estacion 1 --doble-desde 2
```

## Límites

- El cambio dura el doble (unos 16 s con el brazo real), así que el pit pasa de 10 s.
- La lectura de la pinza (`vacia`, `con_pieza`) debe estar calibrada **en este brazo** (`pick_place_simple.py pinza-cal --cerrar 5`).
- Las poses salen de lo que se enseñe en este brazo.
- Pruebas: `python3 -m unittest tests.test_brazo_doble`.
