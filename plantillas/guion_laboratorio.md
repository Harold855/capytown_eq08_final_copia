# Guion de ejecución del laboratorio · EQ01 · JetCobot

Orden de trabajo. Detalle y casillas de control en `checklist_laboratorio.md`. Comandos desde la raíz del proyecto en la **Jetson** (Python 3.10).
🟥 = mueve el brazo: solo con reserva exclusiva, zona libre, brazo sujeto a mano, paro físico a mano y una sola persona dando órdenes (la herramienta pedirá `SI`).
Todo dato que falta se escribe `pendiente:<motivo>`. Los resultados van a una carpeta nueva por sesión (`resultados/AAAAMMDD_sesion/`); la fecha de la Jetson no es fiable, anotar la hora a mano.

> **Primer reto del día:** `pendiente: el mensaje del equipo llegó cortado ("conseguir un …")`. Indicarlo aquí; este guion lo coloca después de los pasos 0–3, que son previos a cualquier objetivo.

## 0. Preparación sin brazo (cualquiera, en paralelo con otros turnos)
1. `python3 -m unittest discover -s tests -t . > /tmp/tests.txt 2>&1; grep -E "^(Ran|OK|FAILED|ERROR)" /tmp/tests.txt` → debe ser `OK`.
2. `python3 -m roscar.herramientas.verificar --parcial` → ver qué falta (no es error).
3. Anotar versión (zip, SHA-256 o hash de commit) y responsable/observador.
4. Medidas de cinta en `plantillas/geometria.csv` (paso 3 de abajo se puede hacer ya, con el brazo parado).

## 1. Puerto y turno de brazo
1. Acordar con quien lo use y con el docente el turno exclusivo.
2. `sudo fuser -v /dev/ttyUSB0` → sin procesos.
3. `systemctl status yahboom_app.service`: la app de fábrica ocupa el puerto. Detenerla **solo con permiso de quien la usa** y reactivarla al terminar. No cerrar procesos ajenos.
4. Fleet Agent sin órdenes pendientes.

## 2. Lectura, sin movimiento
1. Brazo en postura inicial y pinza abierta (a simple vista).
2. `python3 -m jetcobot.diagnostico -n 30 --salida resultados/<sesion>/diagnostico.json` (sin `--mover`).
3. `python3 -m jetcobot.comprobar_modelo --salida resultados/<sesion>/modelo.json` (modelo vs firmware).
4. Si hay límites o lecturas vacías anómalas, parar y revisar antes de seguir.

## 3. Medir con cinta (brazo parado)
Centro de la base→dock/cuna, ranuras 1–4, zonas de color, altura de mesa/cuna/tránsito, largo de pinza hasta el agarre, apertura de mordazas, lado y masa del cubo. Fotos con escala. Registrar en `geometria.csv` y validar:
`python3 -m jetcobot.validar_registros geometria <archivo>.csv`

## 4. Pinza 🟥 (tiempos del pit)
1. `python3 -m jetcobot.ensayo_pinza --help` y repetir abierta, vacía y con pieza real (J11: cinco cierres con cubo, misma consigna y velocidad; comprobar retención tras elevar y trasladar). Usar `--zona-segura`.
2. Orden y lectura se guardan por separado (orden 100 → lectura 99).
3. Con los tiempos: `python3 -m jetcobot.presupuesto_pit plantillas/presupuesto_pit.json` y fijar `reserva_s` con el resultado (≥7,1 s para E2/E3 según lo medido).

## 5. Articulaciones J06–J08 🟥
1. `python3 -m jetcobot.control_articular --joint <n> --delta <±grados> --velocidad <v> --repeticiones 10 --zona-segura --salida resultados/<sesion>/J0<n>_<v>.csv` (una articulación por vez; pide `SI` en cada orden).
2. `python3 -m jetcobot.analizar_articular resultados/<sesion>/J0*.csv --salida resultados/<sesion>/analisis.json`.
3. La tolerancia sale de J06; no se afloja para aprobar. No escribir en `jetcobot.json` ni `moveit.json` con estimaciones.

## 6. TCP (solo si cambió el montaje o la pinza)
Ajuste de 03/12 ya hecho (24 poses, punto del firmware en 6_Link = [16,65; 0,44; -1,21] mm). Repetir con `plan_poses_tcp` → `control_articular --amplio` → `ajustar_tcp` solo si cambió algo físico. El TCP de la punta de la pinza sigue sin medir.

## 7. Planificación sin ejecutar (Jetson, MoveIt)
1. Escena real (mesa, carro, bandejas) y envolvente de pinza+cubo medidas, no provisionales.
2. `experimentos/moveit_20261203/validar_cuna.py` con la cuna a 11 cm; repetirlo **sin** la caja de pinza y correr `diag_colision.py` en un caso `dy = -40 mm` para separar límite articular de colisión.
3. Nada de 9 cm hasta probarlo físicamente.

## 8. Poses de las estaciones 🟥 (en cuanto 3, 4 y 7 estén cerrados)
1. `python3 -m jetcobot.editor_mesas asistente --desde-brazo` o `introducir` por estación; `cuna-desde-tcp` para la cuna con el carro en la cruz nominal.
2. `python3 -m jetcobot.editor_mesas revisar` y `verificar` (pide confirmación).
3. E1/E4 primero, E2/E3 después.

## 9. J12 · primer Pick & Place
1. Siempre antes: `python3 -m jetcobot.pick_place_tablero plantillas/j12_poses.json` (dry-run, sin brazo) → código 0.
2. Solo con 3–8 cerrados: primer intento sin pieza y a baja velocidad; luego con cubo. Meta: ≥5 ciclos seguidos; registrar también los fallos y el video. Si falla, documentar, no subir velocidad.

## 10. Intercambio de estación 🟥
1. `python3 -m banco.estacion <1-4> --ranura 0 --pose 0 0 0` y `python3 -m banco.tanda --vueltas 4` son **sintéticos** (no prueban nada físico).
2. Real: `python3 -m jetcobot.ensayo_intercambio <1-4> --ranura <n> --pose <dx> <dy> <dth> --plazo-s 10 --brazo-directo --zona-segura --salida resultados/<sesion>/intercambio_E<n>.json`.
3. Signos de dx/dy/dθ **confirmados con C (ROSCar)** antes de cualquier prueba conjunta.

## 11. Integración con ROSCar 1 (viernes)
Pit conjunto: `plantillas/pit.csv` con t_acople, t_manipulación, t_comunicación y t_pit_total ≤ 10 s. Máximo 2 reintentos de acople. Bandera roja y paro por la infraestructura del curso. Validar: `python3 -m jetcobot.validar_registros pit <archivo>.csv`.

## 12. Salida
Copiar CSV/JSON originales, rosbag y videos; marcar ensayo vs tanda oficial. ZIP de código y configuración, `unzip -t`, SHA-256 en ambos extremos. Reactivar `yahboom_app.service` si se detuvo. Congelar la versión mínima funcional: el lunes no se estrena ninguna trayectoria.

## Paradas
Ante cualquier lectura rara, ruido, golpe o duda: paro físico, anotar y parar. `stop()` no certifica que el brazo se detuvo ni detiene la pinza. No liberar torque (no hay recuperación validada).
