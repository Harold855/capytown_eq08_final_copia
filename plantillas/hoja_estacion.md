# Hoja de montaje por estación (E1 a E4)

Los datos fijos salen del HTML del reto (secciones 4 y 5). Lo que está en blanco se mide o se enseña en el laboratorio y se pasa a `configuracion/mesas.json` (ver abajo). Una hoja por brazo físico. No se inventan valores: lo que no se midió queda vacío.

## Datos fijos del reto (iguales para las cuatro estaciones, giradas)

- Mesa en voladizo de 22 × 36 cm, cara superior a 15,8 cm del piso, con el brazo sujeto con prensas.
- Eje del brazo a **29 cm** del centro del dock, a la **derecha** del carro. Cuna a **11 cm** del centro del carro y a **18 cm** del eje del brazo (14 a 22 cm con ±4 cm de error de pose), unos 5 cm bajo el plano de la base.
- Cuna cónica sobre ménsula lateral derecha de 8 × 8 cm. Altura de la cuna entre 9 y 12 cm, declarada en el README.
- Cubos de 25 mm y máximo 30 g. Acople válido con error de 4 cm o menos y 6° o menos.
- En la vuelta k se usa la ranura k de cada bandeja.

| | E1 | E2 | E3 | E4 |
|---|---|---|---|---|
| Rol | Carga A | Cambia A por B | Cambia B por C | Descarga C |
| Pick & place por parada | 1 (almacén a cuna) | 2 (cuna a recepción y almacén a cuna) | 2 | 1 (cuna a recepción) |
| Dock en la zona (cm) | (40, 40) | (240, 40) | (240, 240) | (40, 240) |
| Rumbo del carro al llegar | −90° (sur) | 0° (este) | +90° (norte) | 180° (oeste) |
| Eje del brazo en la zona (cm) | (11, 40) | (240, 11) | (269, 240) | (40, 269) |
| Almacén (lo carga el curso) | 4 piezas A | 4 piezas B | 4 piezas C | |
| Bandeja de recepción | | 4 | 4 | 4 |

## A llenar por cada brazo

| Dato | Valor |
|---|---|
| Estación y rol | |
| Jetson (nombre e IP) | |
| Brazo físico (etiqueta) | |
| Hacia dónde apunta J1 = 0 (hacia la cuna, hacia el dock u otro) | |
| Distancia real del eje del brazo al centro del dock (cm) | |
| Posición de la bandeja de almacén respecto a la base del brazo (x, y, z en mm) | |
| Separación entre ranuras del almacén (mm) | |
| Posición de la bandeja de recepción respecto a la base (x, y, z en mm) | |
| Separación entre ranuras de recepción (mm) | |
| Marcas en el piso (cruz del dock y línea del carro) | |
| Altura de la cuna sobre el piso (cm) | |
| Pose `reposo` o home (ángulos) | |
| Plano de tránsito `z_transito` (mm) | |

## Poses a enseñar (nombres de `mesas.json`)

| Pose | E1 | E2 | E3 | E4 |
|---|---|---|---|---|
| `entrega1` a `entrega4` (almacén, una por ranura) | sí | sí | sí | |
| `recepcion1` a `recepcion4` (bandeja de recepción) | | sí | sí | sí |
| `cuna_con_carro_en_cruz` (soltar o recoger en la cuna) | sí | sí | sí | sí |
| `reposo` (home) | sí | sí | sí | sí |
| `dock_en_base` | del curso (`docks/dock_frames.yaml`) o medido | | | |

Cada pose se enseña con el brazo (consola o `ensenar_poses`) y se pasa con `python3 -m jetcobot.poses_a_mesas importar N archivo --dock-nominal`. La plantilla vacía de cada estación sale de `python3 -m jetcobot.poses_a_mesas plantilla N archivo`.

## Verificación por brazo

| Prueba | Resultado |
|---|---|
| Las 4 ranuras de almacén, en vacío y con cubo de 25 mm | |
| Las 4 ranuras de recepción, en vacío y con cubo | |
| Cuna con el carro en la cruz, desplazado ±2 y ±3,5 cm y ±5° | |
| Lectura de la pinza vacía y con cubo de 25 mm | |
| Tiempo de cada pick & place y de la parada completa | |
| Ciclos seguidos sin falla | |
