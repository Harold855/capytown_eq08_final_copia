# Checklist de laboratorio · Equipo 4 · JetCobot

Marcar con fecha y responsable. Una sola persona da órdenes al brazo en cada ensayo. Dato que falta: `pendiente:<motivo>`, nunca 0.
Registros en `plantillas/*.csv`; comprobar con `python -m jetcobot.validar_registros {geometria|ensayo|pit} archivo.csv`.
Orden de ejecución paso a paso: `plantillas/guion_laboratorio.md`.
Para la sustentación: `plantillas/guia_sustentacion_brazo.md`.
Manual del código del brazo: `jetcobot/docs/Manual_codigo_jetcobot_equipo4.pdf`.
Opciones de cada herramienta: `python -m jetcobot.<herramienta> --help`.

## A. Antes de mover nada (cada sesión)
- [ ] Autorización de manipulación vigente y reserva exclusiva del brazo (`sudo fuser -v /dev/ttyUSB0` sin procesos; Fleet Agent sin órdenes).
- [ ] No parar ni cerrar procesos ajenos sin avisar a su responsable.
- [ ] Identidad del brazo y estación (E1–E4), fecha, versión del código (hash o ZIP), responsable y observador.
- [ ] Zona despejada, nadie con las manos cerca de las mordazas, paro físico a mano. `stop()` no certifica parada ni detiene la pinza.
- [ ] Postura inicial y pinza abierta confirmadas a simple vista; `python -m jetcobot.diagnostico` sin movimiento.
- [ ] No liberar torque (no hay recuperación validada).
- [ ] Reloj: las duraciones se miden con reloj monotónico; la Jetson tenía fecha errónea (NTP pendiente).

## B. Medir primero (sin esto no se pasa a movimiento con trayectorias)
Geometría (`plantillas/geometria.csv`, con cinta o regla, método e incertidumbre):
- [ ] Centro de la base al dock y a la cuna (X, Y, Z) con ejes y signos acordados con ROSCar.
- [ ] Centros y lado de las ranuras 1–4 y de las zonas de color; altura de mesa, cuna y tránsito.
- [ ] Referencia de la altura de 45 cm (¿desde qué superficie?).
- [ ] Largo de pinza cerrada hasta el punto de agarre, apertura real de mordazas, lado y masa del cubo (25 mm es nominal).
- [ ] Fotos etiquetadas con escala visible.

TCP y modelo:
- [ ] ≥8 poses seguras variadas (cada articulación ≥15°) con ángulos y coordenadas guardados; `ajustar_tcp` y luego `comprobar_modelo`.
- [ ] No aplicar correcciones de 26 mm ni editar el URDF/SRDF del fabricante; las propuestas se registran y se revisan.

## C. Pinza y articulaciones (`plantillas/ensayo.csv`)
- [ ] J11: cinco cierres con cubo real, misma consigna y velocidad, soporte/fixture, retención comprobada tras elevar y trasladar.
- [ ] Consigna y lectura separadas (orden 100 → lectura 99); tolerancia justificada con datos.
- [ ] J06–J08 con `control_articular`: repetibilidad, error y tiempos por velocidad; la tolerancia sale de J06, no se afloja para aprobar. Error de J1 ya observado: 0,68–0,86°.
- [ ] Nada se escribe en `jetcobot.json` con estimaciones.

## D. Planificación (en la Jetson, sin ejecutar)
- [ ] Escena real cargada (mesa, carro, bandejas, envolvente adjunta de pinza y pieza); sin ella, la validez solo detecta autocolisión.
- [ ] `velocidad_articular_rad_s` medida antes de usar el respaldo articular (que no conserva la orientación del cubo).
- [ ] B5-05-R2: varias semillas y ramas; `kinematics_solver_timeout` 0,05–0,1 s en una copia de la configuración; guardar muestras y fracción de cada intento.
- [ ] Estado inicial y final explícitos en cada tramo; subida, bajada y retirada en cartesiano recto.
- [ ] Ejecutar solo por el puerto autorizado; confirmar la interfaz con el docente.

## E. J12 · primer Pick & Place (solo si B, C y D están cerrados)
- [ ] P0 reposo, P1 aproximación al origen, P2 agarre, P3 aproximación al destino, P4 depósito, retirada a altura segura.
- [ ] Primer intento sin pieza y a baja velocidad; después con cubo.
- [ ] Objetivo: ≥5 ciclos correctos seguidos; registrar también los fallos y video. Si falla, documentar la causa, no subir velocidad ni forzar ángulos.

## F. Integración (viernes)
- [ ] Transformaciones dock/ROSCar/brazo por estación; signos de dx, dy, dθ acordados con C.
- [ ] E1/E4 primero, E2/E3 después; inventario y ranuras reconciliados tras cada fallo.
- [ ] Pit conjunto con ROSCar 1 (`plantillas/pit.csv`): t_acople, t_manipulación, t_comunicación y t_pit_total ≤ 10 s por pit completo. Máximo 2 reintentos de acople; bandera roja y paro por la infraestructura del curso.
- [ ] Contrato oficial, rol, cancelación y reanudación confirmados con el docente.

## G. Salida del laboratorio
- [ ] CSV/JSON originales, rosbag y videos; distinguir ensayo de tanda oficial.
- [ ] ZIP de código y configuración + paquete del modelo; `unzip -t`, SHA-256 en ambos extremos y copia en Descargas antes de irse.
- [ ] Versión mínima funcional congelada; el lunes no se estrena ninguna trayectoria nueva.
- [ ] Datos del ROSCar 1 (escalas cd/ca, dispersión, velocidad, AprilTag, α, acople, reset) para el simulador y la predicción firmada.
