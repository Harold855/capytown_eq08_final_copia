# Guion de ejecución del laboratorio · Equipo 4 · JetCobot

Orden de trabajo para la sesión con el brazo. Complementa `checklist_laboratorio.md` (qué debe estar cerrado) con **qué hacer, en qué orden y cuándo parar**. Todo se ejecuta en la Jetson salvo que se indique lo contrario. Dato que falta: `pendiente:<motivo>`, nunca un valor inventado. La Jetson tiene el reloj mal: nombrar las carpetas a mano (`sesion_20261203_a`) y no fiarse de las fechas de archivo.

Roles por ensayo: **operador** (único que da órdenes al brazo), **observador** (paro físico a mano y zona libre), **registro** (CSV/video/foto).

⛔ = no se pasa a la fase siguiente sin cumplirlo.

---

## Decisión previa: qué es «apilar»

El modelo actual **no admite pilas**. `cargar_mesa` exige cuatro ranuras con (x, y) distintas por bandeja y `editor_mesas revisar` exige ≥ 25 mm entre ellas en el plano. Una pila (mismo x, y; z creciente) se rechaza. Por tanto:

1. **Primer reto (J12 / E1 y E4):** pick & place plano entre posiciones distintas (ranuras). Es lo que el código y la estrategia ya soportan.
2. **Intercambio (E2/E3):** recibir el cubo del ROSCar en una ranura de recepción y tomar el otro de una ranura de entrega, ambas planas.
3. **Pila: opcional y solo después**, si 1 y 2 repiten ≥ 5 ciclos seguidos. Requiere cambiar `cargar_mesa` y `revisar` (z por nivel = z0 + n·altura medida del cubo) y exige precisión en x, y: un error de 0,75° en J1 a 215 mm de radio equivale a unos 2,8 mm [Probable, aritmética con el error observado en J05]. Confirmar antes con el enunciado si el reto pide pilas: las medidas del layout (ranuras 1–4 y cuadros de color) son posiciones separadas, no pilas.

---

## Fase 0 · Acceso y código (sin mover)

- [ ] Autorización de manipulación y reserva exclusiva del brazo con el docente; anotar hora de inicio y fin.
- [ ] Código en una carpeta **nueva** (no pisar `capytown_eq1_*` ni `panel_granprix`):
  ```bash
  mkdir ~/granprix_lab_20261203 && cd ~/granprix_lab_20261203 && unzip -q ../granprix_lab_20261203.zip && cd capytown_eq1_granprix
  sha256sum ../../granprix_lab_20261203.zip        # anotar; comparar con el de la laptop
  python3 -m unittest discover -s tests -t . > /tmp/tests_lab.txt 2>&1; grep -E "^(Ran|OK|FAILED|ERROR)" /tmp/tests_lab.txt
  ```
  ⛔ Debe terminar en `OK`. Los tests no abren el puerto.
- [ ] Puerto: `sudo fuser -v /dev/ttyUSB0`. Si lo ocupa `yahboom_app.service` (la app de fábrica), **avisar al compañero que usa el brazo y al docente** antes de detenerla: `sudo systemctl stop yahboom_app.service`. Al terminar, `sudo systemctl start yahboom_app.service`. El Fleet Agent no se toca.
- [ ] Zona despejada, nadie con las manos cerca de las mordazas, paro físico a mano. `stop()` no certifica parada ni detiene la pinza. No liberar torque.

## Fase 1 · Solo lectura

```bash
python3 -m jetcobot.diagnostico -n 30 --salida experimentos/sesion_20261203_a/diagnostico.json
```
- [ ] Anotar: ángulos de reposo, límites articulares, lecturas vacías (el firmware devuelve alguna vacía; `control_reintentos.py` repite solo lecturas, nunca órdenes).
- [ ] Postura inicial y pinza abierta confirmadas a simple vista.

## Fase 2 · Medir sin el brazo (cinta y regla) → `geometria.csv`

- [ ] Largo de pinza (brida o `6_Link` → punto de agarre), apertura real de mordazas, lado y masa del cubo (medido a ojo: 30 mm, no 25 mm; ver `configuracion/medidas_fisicas_aprox.json`), altura de la cuna sobre la mesa (la del ROSCar 1), altura de mesa, referencia de los 45 cm.
- [ ] Posición de las ranuras 1–4 y de la cuna respecto de la base, con ejes y signos escritos. Las distancias radiales aproximadas (`configuracion/layout_estacion1_aprox.json`) no son coordenadas.
- [ ] Fotos con escala visible.
```bash
python3 -m jetcobot.validar_registros geometria plantillas/geometria.csv
```
⛔ Sin largo de pinza, lado del cubo y altura de cuna medidos no se planifica nada.

## Fase 3 · Pinza (solo la pinza se acciona; el brazo no se mueve)

Con el brazo en reposo, zona libre. J09 (abierta) y J10 (vacía) ya tienen cinco repeticiones en `experimentos/jetcobot/J09_J11_pinza.csv` (orden 100 → lectura 99, 1,27–1,60 s; orden 20 → lectura 19–20, 1,94 s); solo falta **J11, con el cubo**. `--guardar` solo escribe en filas vacías y `--consigna` es obligatorio. Si el brazo es otra unidad, repetir antes una abierta y una vacía **sin** `--guardar` y comparar.
```bash
# J11: cubo sujeto en un soporte entre los dedos abiertos (manos fuera de las garras); cerrar sobre él
python3 -m jetcobot.ensayo_pinza --estado con_pieza --rep 1 --consigna 20 --velocidad 10 --guardar --zona-segura
# reabrir entre repeticiones (exploratorio, sin guardar), recolocar el cubo y seguir con --rep 2 ... 5
python3 -m jetcobot.ensayo_pinza --estado abierta --consigna 100 --velocidad 10 --zona-segura
```
- [ ] Cinco repeticiones de J11 (`--rep 1` a `--rep 5`), misma consigna y velocidad. Después `python3 -m jetcobot.calibrar_pinza analizar --margen M --salida S J09_J11_pinza.csv` (ver `--help`; el margen se decide con los datos).
- [ ] Anotar la lectura con cubo: de ella sale cuándo `cerrar()` puede devolver `True`. Sin J11 no se confirma ningún agarre. Como referencia, si la apertura fuera lineal con la lectura (100 → 59 mm, 20 → 14 mm) el cubo de 30 mm daría una lectura cercana a 48 [Especulando: linealidad sin medir]; una lectura igual a la de «vacía» indica que no hay agarre.
- [ ] Apertura parcial: medir el tiempo mecánico con una orden de apertura menor que 100 (`ensayo_pinza --barrido ... --orden-abrir 60`, comparar con 100). El cubo (30 mm) cabe con apertura de ~45 mm y la cuna deja solo 5,5–10,5 mm por lado con la apertura al 100 %. Si el tiempo baja, hay margen para el pit [Especulando: depende de que el tiempo siga al recorrido].
- [ ] Actualizar `plantillas/presupuesto_pit.json` con J11 y correr `python3 -m jetcobot.presupuesto_pit --reserva-moveit 2.0`.
- [ ] Decidir `reserva_s` (hoy 2,0; E2/E3 necesitan ≥ 7,1 solo en pinza).

## Fase 4 · Articulaciones (J05–J08) y TCP

- [ ] El TCP del firmware ya está ajustado (24 poses; `experimentos/jetson_tcp_20261203/`): [16,65; 0,44; −1,21] mm en `6_Link`. La punta de la pinza **no** está medida: usar la Fase 2.
- [ ] J06 (repetibilidad) en las articulaciones que se usarán, `--zona-segura`, pinza abierta, velocidad ≤ 10:
  ```bash
  python3 -m jetcobot.control_articular --joint 1 --delta 2 --velocidad 10 --repeticiones 5 --zona-segura --salida experimentos/sesion_20261203_a/J06_j1.json
  python3 -m jetcobot.analizar_articular experimentos/sesion_20261203_a/J06_*.csv
  ```
  Cada orden pide `SI`. La tolerancia sale de J06; **no se afloja para aprobar** (error de J1 ya visto: 0,68–0,86°).
- [ ] Completar `configuracion/jetcobot.json` **solo con lo medido**: velocidad, tolerancias, `pinza.abierta/vacia/con_pieza`, `area_m`, `inclinacion_deg` (leída en la pose vertical real). Comprobar:
  ```bash
  python3 -m roscar.herramientas.verificar --parcial
  ```
  ⛔ Sin `jetcobot.json` completo las herramientas de movimiento no tienen con qué validar.

## Fase 5 · Modelo y poses de la estación 1 (el brazo apenas se mueve)

- [ ] `comprobar_modelo -n 8` (MoveIt de laboratorio en marcha, sin ejecutar trayectorias, `allow_trajectory_execution:=false`, dominio ROS propio). Las poses entre lecturas se alcanzan con `control_articular --amplio`; no se suelta torque.
- [ ] **Alternativa con página:** `python3 -m jetcobot.consola --zona-segura --tolerancia-llegada <J06>` hace lo mismo que `ensenar_poses` desde el navegador (túnel SSH) y además ejecuta J12 paso a paso. Ver README.
- [ ] **Enseñar el J12 sin soltar torque:** `ensenar_poses` mueve UNA articulación por orden (≤ 5° por paso, tope duro 10°; velocidad ≤ 10), con 5° de margen a los límites, y guarda lo leído en una copia nueva de `plantillas/j12_poses.json`. Es lento pero cada paso se ve. Pide `SI` una vez y ante cualquier anomalía detiene el brazo y termina.
  ```bash
  python3 -m jetcobot.ensenar_poses --zona-segura --velocidad 5 --paso-max 5 --salida experimentos/sesion_20261203_a/poses_j12.json
  # > estado | j 1 5 | j 2 -5 | guardar P2_agarre | pendientes | fin
  python3 -m jetcobot.pick_place_tablero experimentos/sesion_20261203_a/poses_j12.json     # dry-run con las poses reales
  ```
  Guardar con la pinza abierta (la herramienta lo exige); P2 es la pose con el cubo entre las garras abiertas, sin cerrar. Para E1–E4 siguen las opciones de abajo.
- [ ] Opciones para las poses de `mesas.json`, a decidir con el docente:
  - A (recomendada para empezar): teclear poses medidas con cinta (`editor_mesas introducir`) y que `verificar` las compruebe a baja velocidad. Riesgo: el firmware puede elegir una configuración articular inesperada; por eso el primer movimiento va a altura de tránsito, con el observador con la mano en el paro.
  - B: `asistente --desde-brazo` solo captura la pose actual; sirve si ya se llegó a ella por otro medio.
  - C: `asistente --soltar-torque` (el brazo puede caer): solo con autorización explícita del docente y sujetando el brazo.
- [ ] E1: `entregas` (ranuras 1–4), `cuna_en_carro` (cuna fija a la altura medida del ROSCar 1), `reposo`, `z_transito` (sobre todas las piezas):
  ```bash
  python3 -m jetcobot.editor_mesas mostrar 1
  python3 -m jetcobot.editor_mesas introducir 1 entrega1 "x y z rx ry rz"     # mm y grados
  python3 -m jetcobot.editor_mesas revisar 1 --sin-articular --sin-trayectorias
  python3 -m jetcobot.editor_mesas planificar 1 --ranuras 1 2      # MoveIt; el brazo no se mueve
  ```
- [ ] Pick & place J12 en seco, sin conectar:
  ```bash
  python3 -m jetcobot.pick_place_tablero plantillas/j12_poses.json
  ```
  Solo informa de pendientes; no mueve nada.

## Fase 6 · Primer movimiento en vacío (sin cubo), velocidad baja

⛔ Fases 2–5 cerradas, autorización vigente, observador con la mano en el paro.
```bash
python3 -m jetcobot.editor_mesas verificar 1 --zona-segura --ranuras 1
```
- [ ] Cada punto pide confirmación; se detiene en el primer fallo (no llega, rechazo del firmware o articulación a < 3° del límite). **Si se detiene, se documenta la causa; no se sube la velocidad ni se fuerzan ángulos.**
- [ ] Guarda `configuracion/mesas_articulares.json` con el error residual de cada punto. Revisar los saltos articulares antes del siguiente punto.

## Fase 7 · Primer Pick & Place con cubo (E1: ranura → cuna; E4: cuna → ranura)

```bash
python3 -m jetcobot.ensayo_intercambio 1 --ranura 1 --pose 0 0 0 --plazo-s 30 \
    --mesas configuracion/mesas.json --brazo-directo --zona-segura --salida experimentos/sesion_20261203_a/e1_r1
```
- [ ] `--plazo-s 30` es holgado a propósito: es para **medir**, no el plazo de competencia. `--brazo-directo` no usa MoveIt ni el puerto del supervisor.
- [ ] Objetivo: ≥ 5 ciclos correctos seguidos por ranura, anotando también los fallos (`plantillas/ensayo.csv`), con video. `cerrar()` solo da `True` con el agarre confirmado; un fallo bloquea la instancia hasta revisar físicamente cuna, pinza y ranuras.
- [ ] E4 (cuna → recepción): cuna con cubo, mismo procedimiento (`ensayo_intercambio 4 --ranura 1 ...`).
```bash
python3 -m jetcobot.validar_registros ensayo plantillas/ensayo.csv
```

## Fase 8 · Intercambio E2/E3 con cuna fija (recibir y entregar en el mismo pit)

- [ ] Completar `recepciones` y `entregas` de E2 (misma secuencia que la Fase 5) y repetir `verificar 2` en vacío.
- [ ] `ensayo_intercambio 2 --ranura 1 --pose 0 0 0 --plazo-s 30 ... --brazo-directo --zona-segura` con un cubo en la cuna y otro en la ranura de entrega.
- [ ] `operaciones.csv` da el tiempo por operación: cargarlo en `presupuesto_pit` (`t_mover_s`, `otros_s`). **El pit completo de 10 s no se promete**: E2/E3 gastan 6,5–7,1 s solo en pinza.
- [ ] Desviaciones del carro (`--pose dx dy dθ`) solo hasta lo que `verificar --extremos` haya validado; `dy = −40 mm` con cuna a 11 cm falla en la simulación (18/27), causa sin confirmar. No ensanchar tolerancias para que pase.

## Fase 9 · Con el ROSCar 1 en el dock (viernes)

- [ ] Signos de dx, dy, dθ acordados con C (ROSCar): el código usa `T_B_C = T_B_D · T_D_R · T_R_C`, dθ positivo antihorario. Hasta confirmarlos, el banco solo repite esa convención.
- [ ] E1/E4 primero, E2/E3 después; inventario y ranuras reconciliados tras cada fallo.
- [ ] Pit conjunto: `plantillas/pit.csv` (t_acople, t_manipulación, t_comunicación, t_pit_total). Máximo 2 reintentos de acople.
- [ ] Contrato oficial, rol, cancelación y reanudación confirmados con el docente (el puerto de trayectorias de `jetcobot/` es una hipótesis, no la API oficial).

## Fase 10 · Variante con pila (solo si se aprueba tras las fases 7–8)

- [ ] Confirmar en el enunciado que se pide. Medir la altura real del cubo y la repetibilidad en x, y de la Fase 4.
- [ ] Cambio de código previo (no existe hoy): ranuras con mismo (x, y) y z por nivel; actualizar `cargar_mesa`, `revisar` y sus tests. Nada de esto entra el lunes sin probarlo antes en el brazo.

## Salida del laboratorio

- [ ] Devolver `yahboom_app.service` si se detuvo; cerrar el puerto; brazo en reposo y pinza abierta.
- [ ] CSV/JSON originales, videos y fotos; marcar cada registro como ensayo físico u oficial; los del banco son sintéticos y no son evidencia.
- [ ] ZIP del código y configuración: `unzip -t`, SHA-256 en ambos extremos, copia en Descargas.
- [ ] Congelar la versión mínima funcional: **el lunes no se estrena ninguna trayectoria nueva**.
