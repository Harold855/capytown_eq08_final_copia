# Guía de laboratorio de 6 horas · Equipo 4 · del pick & place a la integración con el ROSCar

Prioridad: pruebas reales. Lo simulado ya está hecho (408 tests) y no se repite. Los tiempos son una estimación de planificación, no una medida. Si un bloque se pasa de su hora, se recorta el siguiente y no se sube la velocidad ni se ensanchan tolerancias. Los comandos detallados de cada herramienta están en `guion_laboratorio.md` y el README.

## Qué es realista en 6 horas

| Meta | Probabilidad | Comentario |
|---|---|---|
| Pick & place J12 sobre el tablero, repetido 5 veces | Alta | Mide el brazo y el agarre. Es la meta principal |
| Una estación (E1 o E4) con cuna fija, sin carro, con el brazo real | Media | Exige `mesas.json` con poses medidas, hoy todo está en null |
| Esa estación contestando solicitudes MQTT, sin carro | Media | Código probado solo en simulación |
| Carro real en el dock con el brazo real | Baja | Solo si lo anterior sale antes de la hora 4 |
| E2 y E3 (intercambio en un solo pit) y pit de 10 s | Muy baja | Nunca probado con cubo. Se deja para el lunes |

Con un solo brazo solo hay una estación real. Las otras tres son simuladas (`supervisor_mqtt --simulado`). Se recomienda **E1** (recoge de la ranura y deja en la cuna) y, si hay tiempo, E4.

## Reglas fijas

Zona libre, observador con la mano en el paro físico, un comando a la vez, nunca soltar el torque, velocidad 10 o menos. Antes de empezar se detiene `yahboom_app.service` y al final se reinicia. No se cierran procesos ajenos sin avisar.

## Cronograma

### Hora 0 a 0:30 · Preparación y red

- [ ] Brazo 3 por SSH, código al día, `python3 -m jetcobot.diagnostico -n 20` (debe dar 0 fallos de lectura).
- [ ] **Red.** El Jetson (`172.32.1.7`) y el Pi del carro (`192.168.50.108`) pueden estar en redes distintas. Probar `ping` entre ambos ahora. Si no se ven, hay que poner el broker en una máquina que ambos alcancen. Este es el riesgo más barato de descubrir y el más caro de descubrir tarde.
- [ ] Consola web en el Jetson con túnel SSH. Comprobar que el PARO corta un movimiento.

### Hora 0:30 a 1:15 · Tolerancia de llegada (J06 reducido)

- [ ] Las seis articulaciones, ida y vuelta de 10°, 3 repeticiones, velocidad 5, con `control_articular --amplio` (arreglo de lecturas vacías ya aplicado, falta comprobarlo en el brazo).
- [ ] `analizar_articular` da la tolerancia candidata. Con los 22 datos previos el peor caso fue 1,91°.
- [ ] Esa tolerancia entra en `consola --tolerancia-llegada`. Si J4 y J6 no bajan de 2°, se documenta y se sigue.

### Hora 1:15 a 2:45 · Pick & place J12 (meta principal)

- [ ] Medir primero lo que falta del tablero (ver tabla de abajo): altura real del cubo y de agarre.
- [ ] Enseñar P0 a P5 con la consola, una articulación por orden, pinza abierta. P0 es una pose intermedia (revisar `--salto-max` porque J1 de P1 a P3 salta unos 46°).
- [ ] Ejecutar J12 paso a paso sin cubo, luego con cubo. Anotar cada fallo.
- [ ] Medir **J11** (pinza cerrada con cubo): lectura y tiempo, 5 repeticiones. Define cómo se detecta un agarre.
- [ ] Meta: 5 ciclos seguidos correctos, con video. Exportar el CSV desde la consola.

**Corte:** a las 2:45 se pasa a la estación aunque J12 no esté perfecto. Si J12 no funciona 3 de 5, no se avanza, se corrige.

### Hora 2:45 a 4:00 · Una estación con cuna fija (sin carro)

- [ ] Colocar el carro (o una cuna de 90×100×60 mm sobre una caja de la altura del carro) en una posición fija marcada en el piso, como si estuviera en el dock con dx, dy, dθ en cero. Marcar la cruz del dock con cinta.
- [ ] **Enseñar en vez de calcular.** Plantilla y enseñanza con el brazo (sin soltar el torque, una articulación por orden, pinza abierta):
  ```bash
  python3 -m jetcobot.poses_a_mesas plantilla 1 experimentos/sesion_hoy/poses_e1.json
  python3 -m jetcobot.ensenar_poses --poses experimentos/sesion_hoy/poses_e1.json --zona-segura --velocidad 5 --paso-max 5 --salida experimentos/sesion_hoy/poses_e1_hechas.json
  # o la consola web con --poses y --salto-max
  ```
  Se enseña `entrega1` (cubo entre las garras abiertas en la ranura), `cuna_con_carro_en_cruz` (donde se suelta el cubo en la cuna), `reposo` (a 3 cm sobre las piezas, es el plano de tránsito) y las demás ranuras si hay tiempo.
- [ ] **Lo único que se mide:** `dock_en_base` (x, y y ángulo de la cruz respecto al centro de la base, con cinta y escuadra, unos 10 min). Se necesita para compensar el desvío del carro. Se escribe con `editor_mesas introducir 1 dock_en_base "x y z rx ry rz"` (mm y grados).
- [ ] Pasar lo enseñado a `mesas.json` (la cuna se convierte al marco del carro):
  ```bash
  python3 -m jetcobot.poses_a_mesas importar 1 experimentos/sesion_hoy/poses_e1_hechas.json --dock-nominal
  ```
- [ ] `editor_mesas verificar 1 --ranuras 1` en vacío y luego `ensayo_intercambio 1 --ranura 1 --plazo-s 30 --brazo-directo --zona-segura`.
- [ ] Meta: 5 intercambios seguidos ranura → cuna. `plantillas/ensayo.csv` con tiempos. Si sobra tiempo, E4 (cuna → ranura).

**Corte:** si a las 4:00 la estación no funciona sin carro, **no se prueba con el carro**. Se usa el resto del tiempo para repetir y medir.

### Hora 4:00 a 4:45 · MQTT propio y estación contestando

Como el broker oficial no existe, se usa el propio. Orden de arranque:

```bash
# 1. Broker y Race Control mínimo (en la máquina que ambos alcancen)
python3 carrito/herramientas/pista_local.py --equipo 4 --sin-estaciones
# 2. Estación 1 real (Jetson)
python -m jetcobot.supervisor_mqtt --estacion 1 --broker <IP_BROKER> --equipo 4 --brazo-directo --zona-segura --mesas configuracion/mesas.json
# 3. Estaciones 2, 3 y 4 simuladas (una terminal cada una)
python -m jetcobot.supervisor_mqtt --estacion 2 --broker <IP_BROKER> --equipo 4 --simulado
```

- [ ] Sin carro, publicar una solicitud a mano. Mensaje de ejemplo para `granprix/estacion/1/solicitud` (el formato sale del `contrato.py` del carrito).
  ```json
  {"v": 1, "ts": 1.0, "equipo": 4, "dock": 1, "pose": {"dx": 0.0, "dy": 0.0, "dth": 0.0}, "pieza_trae": null}
  ```
- [ ] Se espera `estacion/1/resultado` con `ok` y `t_cambio`, y el brazo moviéndose. Probar también una pose fuera de 4 cm o 6° (debe rechazar con motivo) y la bandera roja.
- [ ] Anotar qué hace falta aclarar con el docente: turno, contraseña del broker, ACLs. No se afirma que el broker propio imita al oficial.

### Hora 4:45 a 5:30 · Con el ROSCar

Solo si la estación contestó bien sin carro.

- [ ] El carro con `broker` apuntando al broker propio (la propuesta `carrito_oficial_propuesta.yaml` trae `max_reintentos: 2`). Compañeros del ROSCar al mando del carro.
- [ ] Signos de dx, dy, dθ: con el carro desplazado a mano unos 2 cm a la izquierda, comprobar que la cuna que ve el brazo se corrige al lado correcto antes de mover nada con cubo.
- [ ] Primero el carro estacionado a mano en el dock con la estación 1 real. Después una llegada autónoma.
- [ ] Medir en `pit.csv` el error de acople y el tiempo de la estación. No se promete el pit de 10 s.

### Hora 5:30 a 6:00 · Cierre

- [ ] Brazo en reposo, pinza abierta, puerto cerrado, `yahboom_app.service` reiniciado.
- [ ] Copiar CSV, JSON, fotos y video. Marcar cada registro como ensayo físico. Commit y push.
- [ ] Actualizar `configuracion/` con lo medido (nada inventado: lo que no se midió queda en null).
- [ ] Congelar la versión. **El lunes no se estrena ninguna trayectoria nueva.**

## Qué falta medir o aproximar con pruebas

| Dato | Cómo se obtiene | Tiempo | Para qué |
|---|---|---|---|
| Tolerancia de llegada de cada articulación | J06 reducido (hora 0:30) | 45 min | Verificar poses y J12 |
| Altura real del cubo y de agarre | Cinta con el cubo sobre el tablero | 5 min | Pose de agarre |
| Poses P0 a P5 | Consola, una articulación por orden | 40 min | J12 |
| Lectura de la pinza con cubo (J11) | 5 cierres con cubo | 10 min | Detectar agarre |
| Tiempo de cada operación del brazo | `ensayo_intercambio` y consola | Sale solo | Presupuesto del pit |
| Posición de la cruz del dock respecto a la base (`dock_en_base`) | **Medir** con cinta y escuadra, marcas en el piso. Es lo único de la estación que no se enseña | 15 min | Compensar la pose del carro |
| Posición de la cuna en el carro (`cuna_en_carro`) | **Enseñar** con el brazo con el carro en la cruz (`poses_a_mesas`) | 15 min | Dejar la pieza |
| Ubicación real de la cuna (techo o ménsula lateral) | Mirar el carro y decidir con los compañeros del ROSCar | 5 min | El reglamento y la descripción actual no coinciden |
| Poses de las ranuras (1 a 4) y `z_transito` | **Enseñarlas** con el brazo (`reposo` a 3 cm sobre las piezas) | 30 min | Estación |
| Alcance real a la cuna | Probar llegar en vacío a la cuna desde el reposo | Parte de la estación | El modelo dice 16 a 28 cm de radio |
| Margen de acople que el brazo compensa | Desplazar la cuna a mano 1 y 2 cm y repetir | 20 min | Decidir tolerancias del carro |
| TCP del brazo 3 | Solo si se usa MoveIt | No hacer hoy | No es necesario para J12 ni la estación |
| Signos de dx, dy, dθ con el carro | Ver bloque de las 4:45 | 10 min | Integración |

Lo que ya se puede aproximar sin más pruebas es la pinza vacía (1,0 s por acción, brazo 3) y el error de llegada (0,06 a 1,91° en 22 movimientos).

## Qué se deja fuera de hoy

E2 y E3 con intercambio en un pit, la variante con pilas, MoveIt, el pit de 10 s, la tanda de cuatro vueltas y cualquier trayectoria nueva para el lunes.

## Riesgos que conviene tener presentes

- `mesas.json` está completamente en null. Todo el bloque de la estación depende de enseñar y medir poses, lo más lento del día. [Seguro]
- El supervisor y el corredor MQTT de este repositorio nunca corrieron con un broker real, con el piloto del carro ni con el brazo. Es normal que aparezcan fallos de integración en la hora 4. [Seguro]
- Es [Probable] que J12 y la estación consuman más tiempo del planificado. Por eso la integración con el carro solo se intenta si se cumple el corte de las 4:00.
