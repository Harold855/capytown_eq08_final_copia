# Pick & place por enseñanza (teach and replay) · brazo 3 · 07/12/2026

Hecho por los integrantes del brazo en el laboratorio. Los dos archivos están **tal como corrieron**, sin cambios nuestros.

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
