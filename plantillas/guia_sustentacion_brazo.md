# Guía para la sustentación · JetCobot · Equipo 4

Qué decir, qué está probado y qué no. Lo que no se probó se dice como tal.

## 1. En dos minutos

- **Qué hace el brazo en el reto:** en cada estación E1–E4 cambia la pieza del carrito (E1 carga A, E2 cambia A por B, E3 cambia B por C, E4 descarga C), compensando la pose `(dx, dy, dθ)` que mide el carrito con su cámara. El brazo no usa cámara.
- **Quién hace qué (arquitectura del curso):** el carrito publica una *solicitud* por MQTT; el supervisor de la estación (del curso) valida y llama a nuestra estrategia `app_equipo`; la estrategia mueve el brazo por el puerto del curso; el supervisor publica el *resultado*. El equipo solo entrega la estrategia.
- **Lo que construimos:** la estrategia (`app_equipo`), herramientas de laboratorio con seguridad (`jetcobot/`), una consola web de laboratorio, un supervisor provisional para probar con el carrito, y la predicción con un port del simulador oficial.
- **Estado honesto:** las herramientas y la lógica están probadas en simulación (437 pruebas). **El pick & place real con el brazo 3 todavía no se ejecutó**: faltan la tolerancia de llegada (J06), la pinza con cubo (J11) y las poses enseñadas.

## 2. Datos medidos del brazo 3 (04/12) y lo que no

| Dato | Valor | Confianza |
|---|---|---|
| Conexión | `pymycobot` 3.4.6, clase `MyCobot`, `/dev/ttyUSB0`, 1 000 000 baudios; lectura ~37 ms, 0/20 fallos | medido |
| Pinza (velocidad 10) | abrir (orden 100) lee 97 en 1,0 s; cerrar vacía (orden 20) lee 22 en 1,0 s | medido |
| Error de llegada articular (pasos de 10°) | 0,2 a 0,96° en J1–J3 y J5; J4 hasta 1,91°, J6 hasta 1,65° | medido con 1–4 datos por celda, **no es J06** |
| Paro de la consola | cortó movimientos en curso 6 de 6 veces | medido (camino de software; `stop()` no certifica) |
| Cubo / pinza | cubo de 30 mm; apertura 59 mm entre garras | cinta, a ojo |
| Tablero J12 | cubo en (222, 0) mm, casilla en (153, 155) mm en la base | cinta, ±10 mm |
| Alcance (modelo) | agarre vertical viable de 16 a 28 cm de radio | modelo, sin colisiones |
| TCP de este brazo, J06, J11, tolerancias | **sin medir** | — |

## 3. Scripts de ejecución (en la Jetson, desde la raíz del repositorio; ver `plantillas/guion_laboratorio.md`)

| Para qué | Comando |
|---|---|
| Probar todo (no abre el puerto) | `python3 -m unittest discover -s tests -t .` |
| Diagnóstico de solo lectura | `python3 -m jetcobot.diagnostico -n 20 --salida experimentos/.../diag.json` |
| Consola web (con túnel `ssh -L 8090:127.0.0.1:8090`) | `python3 -u -m jetcobot.consola --zona-segura --tolerancia-llegada <J06>` |
| Enseñar poses por pasos | `python3 -m jetcobot.ensenar_poses --zona-segura --velocidad 5 --salida ...` |
| Repetibilidad J06–J08 | `python3 control_reintentos.py --joint 1 --delta 10 --amplio --velocidad 5 --repeticiones 5 --zona-segura --salida ...` y `python3 -m jetcobot.analizar_articular ...csv` |
| Pinza (tiempo y lectura) | `python3 -m jetcobot.ensayo_pinza --barrido 10 --orden-abrir 100 --orden-cerrar 20 --repeticiones 5 --zona-segura --salida ...` |
| Pick & place J12 en seco | `python3 -m jetcobot.pick_place_tablero plantillas/j12_poses.json` |
| Poses de las mesas | `python3 -m jetcobot.editor_mesas mostrar\|introducir\|revisar\|planificar\|verificar` |
| Intercambio en banco / con brazo | `python3 -m jetcobot.ensayo_intercambio 2 --pose 0 0 0 --plazo-s 6 --salida ...` (`--brazo-directo --zona-segura` con el brazo) |
| Supervisor provisional (carrito ↔ brazo) | `python3 -m jetcobot.supervisor_mqtt --estacion 2 --broker 127.0.0.1 --simulado` |
| Presupuesto del pit y predicción | `python3 -m jetcobot.presupuesto_pit` · `python3 -m roscar.herramientas.simulador_prediccion --tswap 6 --semilla 28` |

Reglas que cumplen todas las herramientas que mueven el brazo: puerto exclusivo (se niegan si otro proceso lo usa), confirmación `SI`, velocidad ≤ 10, margen de 5° a los límites, `stop()` y cierre del puerto ante error o Ctrl+C. No sueltan el torque.

## 4. Qué hay en `vendor/granprix/`

Es el repositorio del curso, sin modificar (el README del repositorio lo enlaza a `codeplai/GranPrix`, commit `285c8298…`):

- `pc-race/`: **Race Control**, el programa del curso que arbitra la carrera (Python, MQTT). Incluye el contrato (`contrato/`: tópicos y modelos pydantic), el dominio (turno, vuelta, pit, intervención, ranking, bandera), el tablero oficial y `simulador_carritos.py`.
- `estacion/`: solo `herramientas/herramienta_apriltag.py` (crear y detectar AprilTags). El **supervisor de la estación y la plantilla del equipo figuran como «Pendiente»**.
- `docs/arquitectura/`: contrato MQTT, Race Control, estación JetCobot, carrito y despliegue SSH.
- **Diferencia con el PDF del reto:** el PDF habla de `contrato/`, `docks/`, `guardian/`, `estacion_simulada/` y `deploy.sh`. Aquí `docks/`, `guardian/` y la estación simulada **no están**, y el contrato vive dentro de `pc-race/`. Confirmar con el docente que tenemos la versión correcta.

## 5. Preguntas probables y respuestas honestas

- **¿Funciona el pick & place?** En simulación sí; con el brazo real todavía no. Tenemos las herramientas y las medidas; faltaba cerrar J06 y J11 antes de ejecutar.
- **¿Por qué no usan MoveIt para ejecutar?** El curso define un puerto único del brazo (mover, abrir, cerrar). MoveIt sirve de validador previo de las poses; el modelo del fabricante usa `mock_components` y velocidades en cero.
- **¿Por qué no sueltan el torque en bandera roja?** El documento del curso lo pide, pero no hay una recuperación validada y el brazo puede caer. Es una decisión pendiente con el docente.
- **¿Cuánto dura el cambio?** La pinza tarda ~1 s por acción en este brazo (E2/E3 hacen 4, E1/E4 hacen 2); los 13 movimientos de E2/E3 no están medidos. No se promete el pit de 10 s.
- **¿Qué tolerancia de acople soporta el brazo?** El reglamento da ≤ 4 cm y 6°. En simulación con la cuna a 11 cm, 18 de 27 casos extremos llegan hasta la trayectoria completa; los fallos son con `dy = −40 mm` y su causa no está confirmada. Además esa escena era provisional.
- **¿Cómo se relaciona con el carrito?** El formato `(dx, dy, dθ)` coincide por código (x hacia el tag, y a la izquierda, θ antihorario). Falta la prueba física con un desvío conocido.
- **¿Qué es la consola web?** Una herramienta de laboratorio; en la tanda el único que maneja el brazo es el programa de estación, y mover desde una web contaría como intervención.
- **¿Y las pilas de cubos?** El modelo actual no las admite y no hay evidencia de que el reto las pida.

## 6. Lo que no se hizo (decirlo antes de que lo pregunten)

J12 real, J06 completo, J11, TCP del brazo 3, poses de E1–E4, pit cronometrado, prueba con el carro real en el dock, supervisor probado con un broker real, interfaz oficial del brazo, predicción firmada con datos reales.
