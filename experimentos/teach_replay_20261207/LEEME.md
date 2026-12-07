# Pick & place por enseñanza (teach and replay) · brazo 3 · 07/12/2026

Hecho por los integrantes del brazo en el laboratorio. Los archivos de esta carpeta están **tal como llegaron**, sin cambios nuestros.

- `estacion_brazo.py`: estación E1 real por MQTT. Escucha la solicitud del carro, llama al pick & place y publica el resultado. Trae su cliente MQTT mínimo. **Sin probar con el carro real** al corte de las 17:00.
- `pista_local_07dic.py` y `piloto_carro_07dic.py`: versiones del 07/12 del equipo del ROSCar (`--reales N` para no simular la estación N, y un piloto que ya no corrige su posición).
- `contexto_avance_20261207.md`: estado del equipo a las 17:00.
- `ciclos_brazo.csv`: ciclos de la sesión leídos del terminal (19 ciclos, 14 correctos y 5 abortados por pinza vacía).

- `pick_place_simple_FINAL.pyw`: script de un solo archivo (enseñar a mano con los servos sueltos, ir, calibrar pinza, ciclo). Se ejecuta con `python` desde la raíz del repositorio del brazo y escribe `pick_place_poses.json` junto a él. La extensión `.pyw` solo importa en Windows; en el Jetson se corre igual.
- `pick_place_poses_FINAL.json`: poses enseñadas (ángulos y coordenadas leídas) y parámetros de pinza.

## Qué se logró (según el equipo)

Un cubo en una posición fija se lleva con éxito al techo del ROSCar (no sobre el LIDAR). Durante las pruebas J6 dio una vuelta y se enredó con sus cables. Se desarmó la cabeza del brazo, se volvió a colocar y funcionó con normalidad. La opción `--j6-fijo` evita que la muñeca gire durante el ciclo.

## Datos que se pueden leer del JSON

| Concepto | Valor |
|---|---|
| Pinza vacía (cierre a 5) | lectura 6,0 |
| Pinza con cubo | lectura 19,0 (J11 con cubo, primera medida) |
| Umbral de agarre | 12,5 (vacía + 6,5) |
| Agarre (coordenadas del TCP) | x 5,6, y 258,7, z 148,6 mm |
| Depósito en el techo del carro | x 264,1, y 25,3, z 196,1 mm |
| Giro de la base entre origen y destino | unos 82° (J1 de 102,6° a 20,1°) |
| Giro de J6 entre origen y destino | unos 90° (de −28,7° a −120,4°) |

## Lo que no está registrado todavía

- Cuántos ciclos se hicieron, cuántos salieron bien y los tiempos por tramo (el script los imprime, pero no los guarda).
- Velocidad usada en el ciclo exitoso (el JSON dice 30 por defecto y 15 en los tramos finos).
- Si el carro estuvo siempre en el mismo sitio. Las poses son fijas y no compensan el desvío del carro (el reglamento tolera 4 cm y 6°).
- Si el error de llegada de J6 medido el 04/12 (1,65°) sigue valiendo después de desarmar la cabeza.

## Para el informe y la integración

Esto es teach and replay. Cada pose se enseña a mano y se repite igual, así que funciona mientras el carro llegue al mismo punto. Para integrar con el ROSCar conviene medir cuánto desvío del carro tolera el depósito (mover el carro 1 y 2 cm a cada lado y ver si el cubo cae en el techo). Ese dato dice si basta con poses fijas o hace falta compensar.

## Resultado de la configuración final (3 ciclos seguidos, 07/12)

Velocidad 60 en tramos largos, 25 en los finos y 100 en la pinza, con `--t-suelta 0.5` y `--abrir 100`. Tiempo dentro del pit (agarrar, soltar y subir) de 7,89 a 8,04 s. Ciclo completo de 12,38 a 12,54 s. Pinza con cierre a 5 (vacía 6, con cubo 19). Con cierre a 20 la lectura es 21 vacía y 22 con cubo, y no se distingue.

## Para tener en cuenta

- El tiempo del pit del carro empieza al frenar y suma la medición con la cámara antes de pedir el cambio. Los 8 s del brazo no son el pit completo.
- La velocidad 60 es muy superior a las velocidades medidas del brazo (5 a 10). Si aparecen fallos de agarre, es lo primero a revisar.
- `estacion_brazo.py` ignora si cada movimiento llegó y no revisa la bandera ni el turno más allá de la bandera roja. Solo cubre E1.
