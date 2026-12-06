---
title: "Manual del código del JetCobot · Equipo 4"
---

<p class="meta">Dec 6, 2026 · Equipo 4 · brazo. Rama <code>claude/compassionate-goldberg-konorb</code>. Estado al 04/12/2026 con el brazo 3.</p>

## Visión general

El brazo de cada estación (E1 a E4) recibe el carrito en el dock, **cambia la pieza** que lleva y compensa la pose `(dx, dy, dθ)` que midió el carrito con su cámara. El brazo no usa cámara. Un cambio completo debe caber en los 10 s del pit, junto con el frenado, el acople, la comunicación y el arranque.

El código se reparte en cinco carpetas:

| Capa | Carpeta | Qué hace | Depende del hardware |
|---|---|---|---|
| Estrategia | `app_equipo/` | La lógica del cambio de pieza E1–E4: geometría, plan de movimientos, puerto confirmado y cronómetro. Es lo único que el curso copia a la Jetson | No |
| Herramientas | `jetcobot/` | Scripts de laboratorio con el brazo real: diagnóstico, consola web, enseñar poses, pinza, articulaciones, MoveIt, supervisor | Sí (`pymycobot`) |
| Banco | `banco/` | Brazo y tanda sintéticos para probar sin hardware (datos virtuales, no son evidencia) | No |
| Configuración | `configuracion/` | JSON con el brazo, las mesas, las medidas y las referencias del modelo | — |
| Modelo | `modelo_jetcobot/` | URDF y configuración MoveIt del fabricante, copiados sin cambios (no modificar) | — |

`app_equipo` **solo importa la biblioteca estándar** (lo comprueba `tests/test_despliegue.py`): por eso la misma estrategia corre en el brazo real, en la simulación y en la Jetson de la carrera, y se prueba con `unittest` en una laptop. Las herramientas de `jetcobot/` nunca se despliegan con ella.

## Cómo fluye la información

El carrito habla con la estación solo por MQTT; el supervisor valida la solicitud y llama a la estrategia; la estrategia solo ve el puerto del brazo.

<div class="fig">
<svg viewBox="0 0 880 250" xmlns="http://www.w3.org/2000/svg" font-family="Helvetica, Arial, sans-serif" font-size="13">
  <defs><marker id="f" markerWidth="9" markerHeight="9" refX="8" refY="4.5" orient="auto"><path d="M0,0 L9,4.5 L0,9 z" fill="#3b4a6b"/></marker></defs>
  <g fill="#eef2fb" stroke="#3b4a6b" stroke-width="1.3">
    <rect x="10" y="25" width="130" height="60" rx="8"/><rect x="190" y="25" width="150" height="60" rx="8"/>
    <rect x="390" y="25" width="150" height="60" rx="8"/><rect x="590" y="25" width="130" height="60" rx="8"/>
    <rect x="750" y="25" width="120" height="60" rx="8"/>
  </g>
  <g fill="#fff6e6" stroke="#9a6b00" stroke-width="1.3">
    <rect x="390" y="150" width="150" height="60" rx="8"/><rect x="190" y="150" width="150" height="60" rx="8"/>
    <rect x="590" y="150" width="130" height="60" rx="8"/>
  </g>
  <g text-anchor="middle" fill="#1d2430">
    <text x="75" y="50">Carrito</text><text x="75" y="68" font-size="11">(Pi5, ROS 2)</text>
    <text x="265" y="50">Supervisor</text><text x="265" y="68" font-size="11">de la estación</text>
    <text x="465" y="50">app_equipo</text><text x="465" y="68" font-size="11">EstrategiaDeCambio</text>
    <text x="655" y="50">PuertoConfirmado</text><text x="655" y="68" font-size="11">(mover, abrir, cerrar)</text>
    <text x="810" y="50">Brazo</text><text x="810" y="68" font-size="11">pymycobot · serie</text>
    <text x="465" y="175">Mesa (poses)</text><text x="465" y="193" font-size="11">mesas.json</text>
    <text x="265" y="175">Race Control</text><text x="265" y="193" font-size="11">broker · turno · bandera</text>
    <text x="655" y="175">jetcobot.json</text><text x="655" y="193" font-size="11">tolerancias · pinza</text>
  </g>
  <g stroke="#3b4a6b" stroke-width="1.5" fill="none" marker-end="url(#f)">
    <line x1="140" y1="45" x2="188" y2="45"/><line x1="340" y1="45" x2="388" y2="45"/>
    <line x1="540" y1="45" x2="588" y2="45"/><line x1="720" y1="45" x2="748" y2="45"/>
    <line x1="465" y1="150" x2="465" y2="88"/><line x1="655" y1="150" x2="655" y2="88"/>
    <line x1="265" y1="150" x2="265" y2="88"/>
  </g>
  <g fill="#5c6675" font-size="11" text-anchor="middle">
    <text x="165" y="38">solicitud</text><text x="364" y="38">cambiar(pose, pieza)</text>
    <text x="564" y="38">órdenes</text><text x="734" y="38">serie</text>
    <text x="165" y="100">(MQTT)</text>
  </g>
  <text x="10" y="240" font-size="11" fill="#5c6675">El resultado vuelve por el mismo camino: la estrategia devuelve ok, pieza_dejo y t_cambio; el supervisor lo publica en estacion/&lt;n&gt;/resultado.</text>
</svg>
<p class="cap">flujo de datos de la estación · 1 broker, 1 supervisor, 1 estrategia, 1 puerto</p>
</div>

La regla: **solo el supervisor decide cuándo se mueve el brazo y puede cortarlo**; la estrategia nunca habla con el broker ni toca el serie directamente. En el laboratorio, las herramientas de `jetcobot/` hacen de supervisor.

## La estrategia: `app_equipo/`

Seis archivos, ninguno importa `pymycobot`, MQTT ni ROS.

**`geometria.py` (121 líneas): dónde está cada cosa.** Define `PoseDock` (`dx`, `dy` en metros y `dth` en grados, el formato del contrato), `Punto` (pose del TCP `[x, y, z, rx, ry, rz]`) y `Mesa`, con las cuatro posiciones de entrega, las cuatro de recepción, el reposo y la altura de tránsito de una estación. `Mesa.cuna(pose)` calcula dónde queda la cuna del carrito en el marco del brazo compensando la pose:

`T_base_cuna = T_base_dock · T_dock_carrito(dx, dy, dθ) · T_carrito_cuna`

La tolerancia de acople es de 4 cm y 6° (`PoseDock.en_tolerancia`). `cargar_mesa` rechaza una mesa con ranuras repetidas: no admite pilas de cubos.

**`estrategia.py` (133 líneas): el plan y la ejecución.** `INTERCAMBIOS = {1: (None, A), 2: (A, B), 3: (B, C), 4: (C, None)}` dice qué recibe y qué entrega cada rol. `planificar` arma, para un traslado, esta secuencia: *sobre el origen → bajar al origen → cerrar → subir → sobre el destino → bajar al destino → abrir → subir*, y al final el reposo. E2 y E3 hacen dos traslados (recibir y entregar). `EstrategiaDeCambio.cambiar(pose, pieza_trae)` devuelve `ResultadoCambio(ok, pieza_dejo, t_cambio, error)` y rechaza **antes de mover** si:

- el carrito trae una pieza que el rol no espera,
- la pose sale de tolerancia o no es finita,
- ya no quedan ranuras (4 vueltas),
- la trayectoria completa no pasa `validar_recorrido`,
- la estrategia quedó «requiere revisión» tras un fallo anterior.

Cada paso exige confirmación (`True`); un cierre sin agarre confirmado detiene la secuencia; el plazo es interrumpible con `interrumpir()`, que el supervisor llama desde otro hilo. Una llamada solapada se rechaza.

**`adaptador.py` (195 líneas): el brazo real detrás de una interfaz mínima.** `BrazoBajoNivel` es lo único que hay que preguntarle al brazo (enviar coordenadas, leer coordenadas y ángulos, ¿se mueve?, pinza, detener). `ConfigBrazo` guarda las tolerancias y las lecturas de la pinza, y se niega a existir si «pinza con pieza» y «vacía» son indistinguibles. `PuertoConfirmado` ejecuta `mover`, `abrir` y `cerrar` **esperando la confirmación física** (coordenadas dentro de tolerancia y brazo quieto un tiempo estable; pinza quieta y lectura en el valor esperado) y, ante plazo vencido, interrupción o error, **ordena `detener()` y lanza la causa**. Nunca devuelve `True` sin haberlo comprobado.

**`puerto.py`, `cronometro.py`, `preparar.py`.** `puerto.py` define `Interrumpido` y pasa a cada operación solo los argumentos opcionales que declara (`plazo_s`, `cancelar`). `cronometro.py` mide cada operación (`PuertoCronometrado`) para repartir el tiempo del pit. `preparar.py` construye la estrategia a partir de las poses medidas de la estación.

## Herramientas de laboratorio: `jetcobot/`

Todas se lanzan con `python3 -m jetcobot.<nombre>` desde la raíz del repositorio y comparten las salvaguardas de `seguridad.py`.

| Grupo | Herramienta | Qué hace |
|---|---|---|
| Lectura | `diagnostico` | Latencia, ruido, pose, ángulos, pinza y límites; solo lee (con `--mover` hace un movimiento corto) |
| Movimiento | `control_articular` | Mueve **una** articulación y registra tiempos, sesgo y repetibilidad (J05–J08); `control_reintentos.py` la envuelve repitiendo lecturas vacías |
| | `ensenar_poses` | Lleva el brazo a una pose por pasos de una articulación y guarda lo leído |
| | `consola` | Página web: estado, paro, articulaciones, pinza, poses y J12 paso a paso |
| Pinza | `ensayo_pinza`, `calibrar_pinza` | Tiempo mecánico y lecturas de la pinza (J09–J11); análisis sin brazo |
| Poses | `editor_mesas` | Introduce, revisa, planifica y verifica las poses de `mesas.json` |
| | `pick_place_tablero` | Dry-run del primer pick & place (J12), sin conectar con el brazo |
| Modelo | `comprobar_modelo`, `ajustar_tcp`, `plan_poses_tcp`, `alcance_nominal`, `moveit` | Compara el modelo con el firmware, ajusta el TCP, estudia el alcance y planifica con MoveIt 2 |
| Integración | `ensayo_intercambio` | Un intercambio completo en banco o con el brazo (`--brazo-directo`) |
| | `supervisor_estacion`, `supervisor_mqtt` | Supervisor provisional que une el contrato MQTT con la estrategia |
| Análisis | `analizar_articular`, `presupuesto_pit`, `validar_registros` | Tolerancias candidatas, presupuesto del pit y revisión de los CSV de laboratorio |

**`seguridad.py` (70 líneas).** Lo que cumplen todas las herramientas que mueven el brazo:

- `exigir_puerto_libre`: se niega si otro proceso tiene abierto `/dev/ttyUSB0` (mira `/proc`; no cierra procesos ajenos, y avisa de los que no pudo inspeccionar).
- `confirmar_zona`: pide escribir `SI` con zona libre, brazo vigilado y paro a mano.
- `protegido`: ante error o Ctrl+C ordena `detener()` y siempre cierra el puerto.
- Velocidad ≤ 10, 5° de margen a los límites articulares y pinza abierta antes de mover.
- **Nada suelta el torque**: no hay una recuperación validada.

`detener()` (`stop()` del firmware) **no certifica la parada ni detiene la pinza**: el paro físico manda.

## La consola web

`python3 -u -m jetcobot.consola --zona-segura --tolerancia-llegada <J06>` sirve una página que se abre por túnel SSH (`ssh -L 8090:127.0.0.1:8090 jetson@<IP>`) en la URL con token que imprime. Escucha solo en `127.0.0.1`, exige el token y comprueba el encabezado `Host`. Sus seis bloques:

| Bloque | Qué hace |
|---|---|
| 1 · Seguridad | Marcar la casilla «Confirmo: zona libre, brazo vigilado y paro físico a mano» y pulsar **Armar 120 s**; caduca a los 120 s, y con cualquier error, PARO o caducidad hay que volver a confirmar |
| 2 · Articulaciones | Paso de 1 a 10° (botones 1°, 2°, 5°, 10°), velocidad ≤ 10, margen de 5° a los límites; muestra ángulos y coordenadas |
| 3 · Pinza | Abrir y cerrar con la consigna elegida; muestra la lectura final y el tiempo mecánico |
| 4 · Poses J12 | Guarda los ángulos leídos como P0–P5 |
| 5 · Pick & place J12 | Un paso por clic, solo con el dry-run limpio; salto máximo entre poses configurable; el agarre se verifica con `pinza.con_pieza` o a la vista |
| Registro | Ventana grande (con filtros y vista ampliada); cada orden queda en `experimentos/.../registro_*.jsonl`. El botón **Exportar CSV** descarga `registro_1.csv`, `registro_2.csv`… con los resultados de cada orden (articulación, pedido, final, error, consigna, lectura, tiempo mecánico) y guarda una copia en la Jetson |

El botón **PARO** está siempre visible (y la tecla Esc): corta el movimiento en la siguiente lectura (~40 ms), ordena `stop()` y desarma. Es una herramienta de laboratorio: en la tanda la estación del equipo es el único que maneja el brazo, y mover desde una web contaría como intervención.

## El supervisor provisional

`supervisor_estacion.py` (núcleo, sin MQTT) y `supervisor_mqtt.py` (corredor con `paho`) hacen lo que el supervisor del curso, que figura como «Pendiente»: reciben `granprix/estacion/<n>/solicitud`, validan **turno, dock, bandera roja, estado y pose**, llaman a `cambiar`, y publican `estado` (retenido, último testamento `OFFLINE`) y `resultado`. Estados: `LIBRE → ESPERANDO → CAMBIANDO → LISTA`. Bandera roja, broker perdido más de 3 s o un cambio de más de `--t-max-cambio-s` cortan la maniobra y ordenan `detener()`. Tras un corte la estrategia rechaza solicitudes hasta reconciliar cuna, pinza y bandejas.

## Configuración

### `jetcobot.json`: el brazo

Todo lo que se mide se escribe aquí; un valor sin medir es `null`. La estrategia con el brazo real (`ensayo_intercambio --brazo-directo`, `supervisor_mqtt --brazo-directo`) se niega a arrancar si falta alguno; las herramientas J05–J08, `ensenar_poses` y la consola solo usan el puerto y los límites articulares.

| Parámetro | Qué cambia | Hoy (brazo 3) |
|---|---|---|
| `puerto_serie`, `baudios`, `clase` | Conexión (`pymycobot` 3.4.6, clase `MyCobot`) | `/dev/ttyUSB0`, 1 000 000, `MyCobot` |
| `limites_articulares_deg` | Límites de J1–J6 | ±168, ±135, ±150, ±145, ±165, ±180 |
| `velocidad`, `velocidad_max` | Velocidad de las órdenes (1–100) y tope autorizado | sin medir · 100 |
| `tolerancia_pos_mm`, `tolerancia_ang_deg` | Cuándo se da por llegado un movimiento | sin medir (sale de J06) |
| `pinza.orden_abrir / orden_cerrar / velocidad` | Consignas de la pinza | 100 / 20 / 10 en los ensayos, sin escribir |
| `pinza.abierta / vacia / con_pieza / tolerancia` | Lecturas esperadas de la pinza | abierta ≈ 97, vacía ≈ 22, con pieza **sin medir (J11)** |
| `area_m`, `inclinacion_deg` | Espacio validado y inclinación de la herramienta | sin medir |
| `estable_s`, `periodo_s` | Tiempo quieto para confirmar y pausa entre lecturas | 0,15 s · 0,05 s |

### `mesas.json`: las estaciones

Por estación E1–E4: `dock_en_base` (el marco del dock en la base del brazo), `cuna_en_carro` (el punto de agarre en el marco del carrito), `reposo`, `z_transito` y las cuatro `entregas` y `recepciones`. Cada pose es `[x, y, z, rx, ry, rz]` en metros y grados (se teclea en mm). **Hoy todas están sin enseñar** (`null`). `editor_mesas revisar` comprueba poses pendientes, inclinación, caja de trabajo, separación de ranuras (≥ 25 mm), plano de tránsito y la verificación física de cada punto.

### Otros archivos

`moveit.json` (grupo `arm_group`, articulaciones, TCP `tcp_firmware`, planificación híbrida y `reserva_s`), `plantillas/j12_poses.json` (P0–P5 del primer pick & place), `configuracion/medidas_fisicas_aprox.json` (medidas del 04/12, a cinta) y `configuracion/j12_referencia_modelo.json` (articulaciones del modelo, **no son órdenes**).

## Un cambio paso a paso

Así atiende la estación un pit, del lado del brazo. Los nombres entre paréntesis son estados del supervisor.

1. **Esperar** (`ESPERANDO`). Hay turno y no hay bandera roja; la estación publica su estado.
2. **Recibir la solicitud.** El supervisor valida turno, dock, bandera, estado y pose (≤ 4 cm y 6°). Si algo falla, publica el `resultado` con `ok: false` y el `motivo`, y el carrito reintenta (hasta 2 veces).
3. **Calcular la cuna.** `Mesa.cuna(pose)` lleva la cuna del carrito al marco del brazo con `(dx, dy, dθ)`.
4. **Planificar y validar** (`CAMBIANDO`). `planificar` arma la secuencia; `validar_recorrido` revisa **todos** los puntos antes de mover el primero.
5. **Ejecutar.** Para cada paso, `PuertoConfirmado` envía la orden y espera la confirmación física. E2/E3: recibir la pieza de la cuna a la bandeja y luego entregar la otra a la cuna.
6. **Confirmar el agarre.** Un `cerrar` solo es válido si la lectura de la pinza corresponde a la pieza; si no, se detiene.
7. **Volver al reposo** y devolver `ResultadoCambio(ok, pieza_dejo, t_cambio)`.
8. **Publicar** (`LISTA`). El supervisor publica el `resultado`; el carrito actualiza la pieza a bordo y sale.

En cualquier momento, bandera roja, broker perdido más de 3 s o un cambio más largo que el máximo cortan la maniobra y ordenan `detener()`.

## Qué aprendimos en las pruebas con el brazo

Resultados medidos con el brazo 3 el 04/12/2026: lecturas de ~37 ms con 0/20 fallos; pinza a velocidad 10, abrir (orden 100) lee 97 en 1,0 s y cerrar vacía (orden 20) lee 22 en 1,0 s; error de llegada articular entre 0,2 y 1,9° en pasos de 10°; el paro cortó movimientos en curso 6 de 6 veces.

| Síntoma | Causa | Cómo se reconoce | Arreglo |
|---|---|---|---|
| `Lectura incompleta` al ordenar un movimiento y el brazo avanza ~1° cada intento | El firmware devuelve una lectura vacía justo después de `send_angle`; la herramienta abortaba y ordenaba `stop()` | Traceback en la primera lectura del bucle de `mover`; cada intento fallido deja las articulaciones ~1,2° más adelante | `control_articular` reintenta hasta 5 lecturas (~0,1 s) |
| `Ocupado: None` al pulsar un botón de la consola | La lectura periódica de estado tenía el puerto serie unos 150 ms | Ocurre al azar con el brazo real | La orden espera hasta 1 s; si hay otra orden en curso, falla con su nombre |
| `Cambio de lectura no confirmado` al abrir la pinza | La pinza abierta lee 97 y la orden 100 no la cambia | La consola se desarma por error | Si ya está a menos de 5 unidades de la consigna, no se reenvía |
| `/dev/ttyUSB0 está en uso por python3` | La consola anterior seguía abierta, o `yahboom_app.service` (la app de fábrica) tiene el puerto | `ps -p <PID> -o args` y `sudo fuser -v /dev/ttyUSB0` | Cerrar con Ctrl+C en su terminal; coordinar antes de parar un servicio |
| `No module named 'jetcobot'` al correr un script | Un script guardado en `/tmp` no ve la carpeta del proyecto | Solo falla fuera de la raíz del repositorio | `PYTHONPATH=. python3 script.py` |
| `EOFError` al pedir `SI` | El script se pasó por entrada estándar (heredoc) y `input()` no tiene teclado | Traceback en `pedir(...)` | Guardar el script en un archivo y ejecutarlo |
| `El registro ya existe` | Un intento fallido dejó el CSV con solo la cabecera | `wc -l` da 1 línea | Borrar los CSV vacíos |
| Errores de sintaxis o `StrEnum` en la Jetson | La Jetson usa Python 3.10 y el código se escribió con 3.13 | `SyntaxError` o `ImportError` al arrancar | Código compatible con 3.10; los tests del contrato oficial se saltan allí |
| Fechas y horas de la Jetson 3 h atrasadas | El reloj de la Jetson está mal | Los registros marcan ~21:00 a las 18:00 | No usar la hora de los archivos como evidencia; anotar la hora real |
| Valores de otro brazo | Hay más de un brazo (Jetson `172.32.1.128` y `172.32.1.7`) | Dirección y `ROS_DOMAIN_ID` distintos | Cada brazo tiene su TCP, sus errores de llegada y su pinza: no se heredan |

## Lo que aún no se sabe

- **El pick & place real.** Todo está probado en simulación; con el brazo 3 faltan la tolerancia de llegada (J06 con repeticiones en las seis articulaciones), la lectura de la pinza con el cubo (J11) y las poses enseñadas.
- **El tiempo de cambio real.** La pinza tarda ~1,0 s por acción (E2/E3 hacen 4, E1/E4 hacen 2), pero los 13 movimientos de E2/E3 no están medidos: el pit de 10 s no se puede prometer todavía.
- **La interfaz oficial del brazo.** El curso define un `BrazoJetCobot` (mover, abrir, cerrar, soltar torque) que no está confirmado; solo cambiaría el adaptador.
- **El alcance con la cuna real.** En la simulación los casos con `dy = −40 mm` no llegan a la trayectoria completa y su causa no está confirmada; esa escena era provisional y no coincide con las medidas de la cuna (un cesto sobre el techo del carro, no una ménsula lateral).
- **El supervisor con un broker real** y con el piloto del carrito corriendo.
- **Qué hacer en bandera roja:** el documento del curso pide soltar el torque; aquí no se hace por falta de una recuperación validada.

## Cómo probar y dónde está cada cosa

```
python3 -m unittest discover -s tests -t .        # 437 pruebas, sin abrir el puerto
python3 -m jetcobot.diagnostico -n 20 --salida experimentos/.../diag.json
python3 -u -m jetcobot.consola --zona-segura --tolerancia-llegada <J06>
```

Guion de laboratorio en `plantillas/guion_laboratorio.md`, checklist en `plantillas/checklist_laboratorio.md`, guía de sustentación en `plantillas/guia_sustentacion_brazo.md`, estado en `bitacora/estado_20261204.md` y estructura del repositorio en `ESTRUCTURA.md`.
