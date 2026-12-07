# GranPrix Delivery · ROSCar 1 y estaciones JetCobot

> **Índice rápido del código:** `INDICE_CODIGO.md`. **Manual del brazo:** `jetcobot/docs/Manual_codigo_jetcobot_equipo4.pdf` (y `.docx`, `.md`). **Estructura:** ver `ESTRUCTURA.md`. El programa del carro es `carrito/` (probado en el ROSCar real); `roscar/` es código alternativo sin uso en la carrera.

Base de trabajo del grupo actual para programar el carro y ensayar las cuatro estaciones. [Repositorio base](https://github.com/codeplai/GranPrix/tree/285c82966a2de1d3b4eb39a64bad1415a14212db).

## Primer ensayo en laptop

Desde esta carpeta, con Python 3.12, se puede ensayar E2 y después una tanda completa. El banco usa un reloj virtual, cuatro brazos ficticios y un modelo cinemático del carro.

```sh
python -m banco.estacion 2 --ranura 0 --pose 0.02 -0.01 4
python -m banco.tanda --vueltas 4
python -m banco.tanda --vueltas 4 --json > pits_sinteticos.jsonl
python -m banco.tanda --vueltas 4 --registro resultados/tanda_01
python -m http.server 8000 --bind 127.0.0.1 --directory resultados/tanda_01
```

El primer comando imprime los puntos de aproximación, agarre, depósito y retirada, con sus tiempos ficticios. La tanda empieza atracada en E1 con cuna vacía, cuatro ranuras por bandeja y los brazos en reposo con pinza abierta. La simulación de carrera entrega poses geométricas. La prueba de visión independiente genera imágenes y pasa los píxeles por el detector real de OpenCV.

Con `--registro` se crea una carpeta nueva por tanda con `eventos.jsonl`, los cinco CSV, `estado.json` e `index.html`. El [tablero local](http://127.0.0.1:8000/) (ver la sección de evidencia) muestra sus seis bloques. Los tiempos del banco son virtuales y no constituyen evidencia. `pits.csv` incluye cada pit fallido, tiempo de visión, espera de estación, intercambio, reset y salida; los tiempos sin movimiento confirmado se dejan vacíos.

Para ejecutar todos los tests del equipo en un entorno virtual de la laptop, incluidas visión y compatibilidad de mensajes, usar los siguientes comandos. Sin las dependencias opcionales, el resumen identifica las pruebas omitidas.

```sh
python -m pip install -r requirements-pruebas.txt
python -m unittest discover -s tests -v
```

Para repetir también la suite de contrato del curso, instalar las dependencias de desarrollo de su copia local en ese entorno.

```sh
python -m pip install "./vendor/granprix/pc-race[dev]"
python -m pytest -q vendor/granprix/pc-race/tests/contrato
```

## Orden de trabajo en laboratorio (ROSCar 1)

Todas las herramientas se ejecutan desde la raíz del repositorio con `python -m roscar.herramientas.<nombre>`. La parte con ROS de cada una se probó contra un `rclpy` sustituto (`tests/ros_falso.py`), no con ROS real.

**Preparación**
1. `verificar --parcial` lista lo que falta medir en `configuracion/` y detecta valores incoherentes (`entrada_mux` distinta de `topico_equipo`, docks repetidos, tags duplicados, sintonización por encima de los límites, topes por fase que suman más que el pit, marcos o evidencia por debajo del mínimo del reto). Sin `--parcial` falla mientras haya `null` obligatorios; los topes por fase (`presupuesto`) son opcionales. `roscar.adaptador_ros.laboratorio` aplica la misma revisión antes de mover el robot.
2. `preflight` mide frecuencia y desfase de reloj de `/odom` y de la imagen, que la odometría hable de los marcos configurados, que la entrada del mux tenga suscriptor y que nadie más publique en ella. Con `--camera-info <tópico> --escribir-vision` guarda `K`, `dist` y `tamano_px` sin pisar valores ya medidos (`--forzar` los sobrescribe).
3. `prueba_seguridad caducidad|enlace|manual` (con el robot en zona libre y paro físico a mano) mide cuánto tarda en quedar en reposo tras dejar de publicar en la entrada del mux, tras perder el enlace (`/granprix/enlace` en falso) o tras una acción manual como cortar el broker o la bandera roja. El firmware conserva la última orden: si el mux no emite cero, la prueba termina en FALLA. Resultados en `experimentos/seguridad.csv`; límites: 1,0 s para la caducidad y 1,5 s (vigilante del curso) para enlace y manual.

**Caracterización y visión**

4. `caracterizar --sesion <nombre>` guía ensayos de recta y giro alternando el sentido, pide el valor medido con cinta o transportador y guarda `experimentos/caracterizacion.csv` junto con la odometría. Imprime `cd` y `ca` (total y por sentido). Exige velocidad, giro y límites (`limites` de `roscar1.json` o `--limite-lineal` y `--limite-angular`); los ensayos se limitan a 1 m y 180°.
5. `calibrar_camara capturar --salida fotos` guarda un cuadro con cada Enter si el tablero de ajedrez se ve completo, e indica cuántas zonas de la imagen ya cubrió. `calibrar_camara calibrar --imagenes fotos --cuadro-mm <lado medido> --escribir-vision` calcula `K` y distorsión, informa el RMS (≤ 0,5 px) y la cobertura, y solo escribe `vision.json` si no hay avisos. Se necesitan 10 o más imágenes.
6. `ver_tag <estación>` imprime la pose en vivo respecto al dock y, al final, media, desviación y cuántas observaciones caen dentro de 4 cm y 6°. Sirve para comprobar signos de las transformaciones.
7. `precision_tag medir <estación> --condicion <luz>` compara la pose del tag a ~28 cm con referencias de cinta tecleadas (`dx_mm dy_mm dth_deg`) y guarda `experimentos/precision_tag.csv`. `precision_tag analizar <csv>` resume sesgo, p95 y repetibilidad; el criterio del equipo es un error p95 ≤ 1/4 de la tolerancia de aceptación (1 cm y 1,5°), con al menos 10 poses y dos condiciones de iluminación. Ese margen es una decisión del equipo, no una regla del curso.

**Tanda y análisis**

8. `roscar.adaptador_ros.laboratorio --puente <módulo> --registro resultados/<tanda>` ejecuta la tanda y graba la evidencia (ver abajo). `--sin-video` y `--sin-bag` desactivan esas grabaciones.
9. `resumen resultados/*/pits.csv` calcula por estación la mediana, el p95 y el máximo de cada fase, los pits fuera de 10 s, los que quedaron sin reset, los rechazos y una `reserva_s` sugerida. Con `--presupuesto` propone topes por fase para `roscar1.json` (p95 × 1,15) y avisa si no caben en 10 s.
10. `convergencia resultados/*/pits.csv` aplica el criterio de la rúbrica: error después < error antes en al menos el 70 % de las paradas (se informa también la fracción solo de las que llegaron fuera de tolerancia) y escalas `cd` y `ca` convergentes (los últimos 4 cambios ≤ 1 % y sin crecer). Se niega a analizar filas del banco: solo los datos del laboratorio prueban convergencia física.
11. `verificar_evidencia resultados/<tanda>` comprueba un video legible por vuelta (≥ 640×480, ≥ 15 fps, con la duración de la vuelta), que cada tópico requerido del bag tenga mensajes contados en el SQLite (no solo en `metadata.yaml`), los cinco CSV con su encabezado, sensores a ≥ 80 % de 10 Hz y 4 pits por vuelta válida.
12. `declarar_intervencion resultados/<tanda> <tipo> "<descripción>"` añade una fila a `intervenciones.csv` durante la tanda (tipos `fisica`, `web`, `teleoperacion`, `software`; origen `web` o `juez`). Declárala también en el tablero del curso.

## Evidencia, tablero y comunicación con Race Control

`RegistroTanda` crea una carpeta nueva por tanda (nunca sobrescribe) con `eventos.jsonl`, `estado.json`, `index.html` y los cinco CSV del reto: `sensores.csv` (odometría, IMU y batería a 10 Hz; las columnas de IMU y batería quedan vacías si `imu` y `bateria` no están en `ros.json`), `vueltas.csv` (inicio, fin, tiempo, cuatro sectores, intervenciones y si fue válida según esta máquina; Race Control decide la oficial), `pits.csv`, `intervenciones.csv` y `mensajes.csv`. Además, `GrabadorVideo` escribe `videos/lapNN.mp4` con la vuelta y el tiempo superpuestos a 15 fps y `GrabadorBag` ejecuta `ros2 bag record` de toda la tanda en `bags/tanda` con los tópicos de `configuracion/evidencia.json`. Se publican `/tag/pose` (`PoseStamped` en el marco del dock), `/pit/medicion` y `/pit/calibracion` (`std_msgs/String` con JSON): los nombres vienen de la referencia del reto y los tipos son del equipo, así que deben confirmarse con el `grabador` del curso. `mensajes.csv` contiene lo que pasa por el adaptador: solicitud, resultado, estado de las estaciones, turno, bandera, enlace y los mensajes del carrito; no es una captura completa del broker.

Para ver el tablero se sirve la carpeta de la tanda y se abre en el navegador:

```sh
python -m http.server 8000 --bind 127.0.0.1 --directory resultados/<tanda>
```

El tablero tiene seis bloques y se actualiza cada 0,5 s: Control, Cronometraje (vuelta n/4, última, mejor, delta y cuatro sectores con colores F1), Estaciones (estado, pit y error antes/después), Carrito (pieza, escalas, velocidad lineal y angular, batería, latencia de intercambio), Banderas y Intervenciones (contador y bitácora). Es de solo lectura: los botones están deshabilitados porque las órdenes las envía el tablero del curso por `/granprix/orden`, y no puede detener el carro. El video en vivo lo ofrece el tablero del curso.

`Comunicador` genera los mensajes del carrito con la forma del contrato oficial (se validan en las pruebas con los modelos del docente): un `pit_ok` por pit completado, un `reintento` por cada corrección adicional o rechazo previo, un `vuelta` al cerrar el pit de E4 (inicio = llegada a E1, fin = salida de E4, `estaciones` = pits completados) con hora de pared, e `intervencion` si se declara. La telemetría sale a 4 Hz con pose (`x`, `y`, `yaw_deg`, `w_rad_s`), velocidad y batería, y no se interrumpe durante el pit: Race Control da por fuera de línea al carro tras 3 s sin telemetría. Todo se entrega al puente con `publicar_carrito(canal, carga)`.

## Límites, presupuesto y reset

- `limites` en `roscar1.json` fija las velocidades máximas del ROSCar 1. El `Ejecutor` rechaza una sintonización por encima y cualquier mando que supere el límite antes de publicarlo; el laboratorio no arranca con límites en `null`.
- `presupuesto.pit_s` es el presupuesto global (10 s). `presupuesto_fases_s` fija el tope de `acoplar`, `esperar`, `intercambiar`, `confirmar` y `salir` (la suma no puede pasar de `pit_s`; una fase en `null` no se vigila). Una fase que lo excede genera el evento `fase_excedida` y queda en `fases_excedidas` de `pits.csv`, sin abortar una manipulación en curso. El acople sí se aborta si el pit agota su presupuesto antes de solicitar.
- El reset `map → odom` lo publica el propio equipo (`ros.json`: `"reset": "tf"`): `T_map_odom = T_map_base_medida · inv(T_odom_base)` con la odometría en reposo, y se confirma comprobando que `map → base_link` en el árbol TF coincide con la pose medida (1 cm y 1°). Con `"reset": "puente"` se usa en su lugar el servicio del puente. Los nombres de los marcos son `marcos` en `ros.json`. Antes del primer reset se publica la identidad, y no debe haber otro publicador de `map → odom`.

> **Estado del trabajo del brazo:** `bitacora/estado_20261204.md` (avance estimado, resultados del brazo 3, pendientes y riesgos).

## JetCobot · trabajo de estación

**Poses.** Una pose es `[x, y, z, rx, ry, rz]`: `x`, `y`, `z` y los tres ángulos del TCP. En `configuracion/mesas.json` se guarda en metros y grados; las herramientas la muestran y la piden en milímetros y grados, como el brazo. Se sigue aceptando la forma heredada `[x_m, y_m, z_m, yaw_deg]`, que usa la inclinación `rx, ry` configurada en `jetcobot.json`. `dock_en_base` es la pose ideal del origen del carro en la base del brazo; `cuna_en_carro`, el punto de agarre de la pieza en el marco del ROSCar 1; las ranuras de entrega y recepción están en el marco del brazo, y `reposo` fija el plano de tránsito (`z_transito`). Medir con el TCP y la inclinación que se usarán en carrera.

**Herramientas** (desde la raíz, `python -m jetcobot.<nombre>`; se probaron contra un brazo simulado que habla como pymycobot, no con el JetCobot real). Antes, completar `configuracion/jetcobot.json` (velocidad, tolerancias, lecturas de la pinza abierta, vacía y con pieza, área de trabajo e inclinación); `roscar.herramientas.verificar` lo revisa.

1. `diagnostico` por omisión consulta la API, latencia, ruido, TCP, pinza y límites articulares del firmware. El ensayo de banco físico `--mover --zona-segura` ejecuta un desplazamiento corto y, con `--pinza`, prueba la pinza vacía. Aborta la secuencia ante el primer fallo, incluida una lectura crítica previa, y guarda el resultado en `experimentos/diagnostico_jetcobot.json`.
2. `editor_mesas mostrar|introducir|asistente|cuna-desde-tcp|revisar|planificar|verificar` (ver abajo).
3. `comprobar_modelo`: con el brazo en 8 o más poses variadas (a mano, o con otra herramienta), lee `get_angles` y `get_coords` y compara con la cinemática directa de MoveIt (`/compute_fk`) para los mismos ángulos. Informa error de posición y de orientación y diagnostica el tipo de fallo: un desfase casi constante apunta al TCP o al marco base del URDF; una posición correcta con orientación distinta, a una convención distinta de `rx, ry, rz`; un error variable, a longitudes u offsets de articulación. Guarda `experimentos/modelo_moveit.json` con la huella de `moveit.json` y `jetcobot.json`: si cualquiera cambia, la comprobación deja de valer. `planificar` y el ensayo con MoveIt la exigen (`--sin-modelo` la omite, y lo avisa). Sin esta comprobación, que MoveIt planifique solo demuestra que la secuencia es válida **para el modelo**, no para el brazo real.
4. El cronómetro (`app_equipo.cronometro`): `Cronometro` mide vueltas y márgenes contra un plazo, y `PuertoCronometrado` envuelve cualquier puerto y mide cada `validar_recorrido`, `mover`, `abrir` y `cerrar` sin alterar su comportamiento. Sirve para repartir el tiempo del intercambio entre operaciones y fijar el tope de la fase `intercambiar` del pit.

**Ensayos de laboratorio (estación 1, desde el 02/12).** Todas exigen `--zona-segura`, piden confirmación `SI` antes de mover, nunca sobrescriben un registro y cierran el puerto al terminar. Velocidades por encima de 10 solo con `--permitir-hasta N`, que no puede superar `velocidad_max`.
- `control_articular --joint J --delta D --salida experimentos/jetcobot/J06_j1.json` mueve una articulación con `send_angle` y registra inicio de movimiento, reposo (primera lectura quieta), ángulo final, error y desviación de las demás articulaciones; corta en cuanto se detiene. `--repeticiones N` (J06) hace ida y vuelta N veces; `--velocidades 10 30 50` (J07) barre velocidades; `--tolerancia` (J08) fija el error que cuenta como llegada. Deltas de más de 2° requieren `--amplio` (hasta 30°). Escribe un CSV por movimiento (con los seis ángulos y las coordenadas finales) y un JSON con sesgo, repetibilidad, velocidad media y resolución temporal (≈ una lectura, unos 74 ms).
- `ensayo_pinza --estado vacia --consigna 20 --rep 1 --guardar` mide la pinza sin esperas fijas: `t_reposo` es el tiempo mecánico y `t_confirmado` cuándo se dio por estable. `--barrido 10 30 50 --orden-abrir 100 --orden-cerrar 20 --repeticiones 5` cierra y abre a cada velocidad y escribe `J11b_pinza_velocidad.csv`; `--con-pieza` lo repite con el cubo en un soporte.
- `ajustar_tcp FUENTES...` (sin brazo): con los pares ángulos–coordenadas de esos registros y el URDF local calcula dónde está, en `6_Link`, el punto que informa el firmware, un posible desfase de la base y la convención de `rx, ry, rz` (la que deja constante la rotación entre ejes). Propone un enlace fijo para el URDF del equipo y, si el ajuste es válido, imprime el fragmento URDF (`<joint type="fixed">` hijo de `6_Link`) para una copia del modelo, no para el del fabricante. Necesita 8 o más poses que muevan todas las articulaciones al menos 15°.
- `jetcobot.json` separa la orden de la lectura de la pinza (`pinza.orden_abrir`, `pinza.orden_cerrar`, `pinza.velocidad`; en J09 la orden 100 se lee 99) y expone `estable_s` y `periodo_s` (con lecturas de unos 37 ms, `periodo_s` puede ser 0).
- `modelo_jetcobot/` es la descripción URDF y la configuración MoveIt del fabricante copiadas de la Jetson, sin cambios. Su `ros2_control` usa `mock_components`: con ese paquete MoveIt no mueve el brazo real, y sus límites de velocidad están en cero, así que los tiempos de las trayectorias no son reales hasta cargar los de J07.

**Resultados del 02/12 (registros en `experimentos/` y `bitacora/`).** J09: abierta, orden 100 → lectura 99; J10: vacía, orden 20 → 19–20; ambas a velocidad 10, con 1,3 s y 1,9 s medidos con el método anterior (cota superior). J05: la articulación 1 con órdenes de ±2° se movió 1,1–1,3° y se detuvo a los ~0,6 s: error de unos 0,8°, mayor que la tolerancia de 0,5° usada. Ajuste preliminar del TCP con tres poses casi iguales (`TCP_ajuste_preliminar_20261202.json`): el firmware informa un punto unos 17 mm más allá del origen de `6_Link` sobre su eje x, con los ejes rotados `rpy(−90°, 0, −90°)` respecto a `6_Link`; no es concluyente hasta medir 8 poses variadas.

**Poses de las mesas (`editor_mesas`).**
- `mostrar E2` lista las poses de la estación como `[x, y, z, rx, ry, rz]` y marca las que faltan.
- `introducir 2 entrega3 "x y z rx ry rz"` escribe una pose tecleada en mm y grados. `asistente 2 --desde-brazo` permite capturar el TCP para reposo y bandejas, todos en la base del JetCobot. `dock_en_base` se mide como marco planar de la cruz y se introduce manualmente. `cuna_en_carro` se introduce en la base del ROSCar. Alternativamente, con el carro en la cruz y orientación nominal, `cuna-desde-tcp 2 "x y z rx ry rz" --dock-nominal` convierte una lectura TCP de la cuna usando la inversa de `dock_en_base`. Roll y pitch conservan la inclinación de agarre, bajo el supuesto de una mesa y un carro nivelados.
- `revisar 2` comprueba poses pendientes, inclinación, caja de trabajo, separación de ranuras, plano de tránsito y cuna en los extremos, y **falla** mientras falte (a) una configuración articular verificada con el brazo para cada punto de la secuencia (`verificar`) o (b) una planificación vigente en MoveIt para cada caso, hecha con las poses actuales (`planificar`). `--sin-articular` y `--sin-trayectorias` relajan cada exigencia cuando no aplica (por ejemplo, sin MoveIt instalado).
- `planificar 2 --ranuras 1 2 --extremos` planifica cada intercambio en MoveIt 2 (el brazo no se mueve) y escribe `experimentos/mesas_trayectorias.json`, un registro por estación con la huella de sus poses. Empieza cada caso en la IK de reposo, encadena las aproximaciones y retiradas en su orden original y rechaza un salto articular o un estado inválido. Cada tramo va en línea recta; si MoveIt no la completa y `permitir_articular` está activo, el tramo se resuelve por espacio articular (ver *Planificación híbrida*) y se anota `modo` y `fraccion_cartesiana` en el JSON. `--extremos` añade los desplazamientos axiales y giros extremos para cada ranura seleccionada. Exige `comprobar_modelo`.
- `verificar 2 --zona-segura` mueve el brazo por la secuencia (la cinemática inversa la resuelve el firmware), lee dónde quedó y qué ángulos tiene, y guarda el error residual en `configuracion/mesas_articulares.json`. Se detiene en el primer fallo (el brazo no llega, el firmware rechaza el punto o una articulación queda a menos de 3° de su límite). Solo esta orden prueba que el brazo real alcanza cada punto. Exige zona libre, carro en el dock y paro a mano.

**Estrategia (`app_equipo`).**
1. Construir una instancia por estación y tanda con `app_equipo.preparar.preparar(brazo, estaciones, numero, ranura_confirmada, plazo_supervisor_s)`. El supervisor invoca `cambiar(pose, pieza_trae)`. E1 carga A, E2 cambia A por B, E3 cambia B por C y E4 descarga C. El resultado confirma la maniobra después de la retirada final.
2. **Confirmación.** `mover()` y `abrir()` deben devolver `True` solo cuando la operación terminó, o lanzar una excepción. Un retorno `None` ya no cuenta como éxito: la maniobra se detiene con «sin confirmar» y queda bloqueada hasta reconciliar. `exigir_confirmacion=False` restablece el comportamiento anterior y solo debe usarse si el docente confirma que el puerto oficial bloquea hasta terminar y lanza ante cualquier fallo. `cerrar()` devuelve `True` solo con el agarre confirmado; `False`, `None` o cualquier otro valor detienen la secuencia.
3. **Plazo interrumpible.** Antes de cada operación la estrategia pasa al puerto el tiempo restante (`plazo_s`) y un `threading.Event` (`cancelar`), solo si el puerto declara esos parámetros. Una operación bloqueante debe terminar al vencer el plazo o al activarse el evento. `interrumpir()` puede llamarse desde otro hilo (el supervisor) para cortar la maniobra; la estrategia no suelta torque ni congela el brazo, que es acción del supervisor.
4. **Adaptadores.** El puerto serie de diagnóstico comprueba velocidad entre 1 y 100 y hasta el `velocidad_max` configurado, y valida consignas de pinza entre 0 y 100. Comprueba el plazo y la cancelación antes de enviar. `PuertoConTrayectorias` (en `jetcobot/`, no en `app_equipo`) entrega a un puerto autorizado el `RobotTrajectory` aprobado por MoveIt 2. Antes de cada movimiento comprueba que la geometría de la escena y el inicio articular siguen vigentes, y solo confirma el paso cuando el puerto confirma la ejecución y coincide el estado articular final. Tras planificar, suma la duración de las trayectorias más `reserva_s` (pinza) y **no mueve el brazo** si no caben en el tiempo que le queda a la maniobra.

   **Hipótesis a confirmar con el docente.** Ese puerto autorizado (`estado_articular`, `ejecutar_trayectoria`) no existe en la documentación del curso, que define un `BrazoJetCobot` con mover, abrir, cerrar y soltar torque, dice que el supervisor es el único con acceso al brazo y despliega solo `/opt/granprix/app_equipo`. Por eso la carrera no debe depender de `PuertoConTrayectorias`: `tests/test_despliegue.py` comprueba que `app_equipo` no importe nada de `jetcobot`, `roscar` ni ROS. Con el puerto oficial, MoveIt sirve como **validador previo** de las poses (`planificar`), no como ejecutor.
5. Tras un fallo parcial, `ultimo_registro` indica el último paso confirmado. El brazo queda bloqueado para una nueva maniobra de esa instancia. Tras una interrupción o reinicio, revisar físicamente cuna, pinza, ranuras y postura, y comunicar la ranura reconciliada antes de abrir otra instancia. El índice es local a esta tanda y supone una ranura de entrega y recepción coordinadas por intercambio.

Para probar en PC las poses que enseñe el equipo, añadir `--mesas configuracion/mesas.json` al ensayo de estación. Para la primera sesión física conviene empezar por E1 con una cuna fija a la altura medida del ROSCar 1. E2 y E3 permiten cronometrar después la maniobra doble completa. El plazo del brazo lo define el supervisor. El objetivo de 10 s corresponde al pit entero.

### Análisis de J06–J08 y plantilla de predicción

`python -m jetcobot.analizar_articular resultados/J06_*.csv` resume los CSV de `control_articular` por articulación y velocidad de la API: sesgo de ida y de vuelta, repetibilidad, velocidad efectiva (°/s y rad/s, mediana y mínima), movimientos de otras articulaciones y una tolerancia candidata que cubre el error máximo observado (solo con ≥10 movimientos). Es evidencia, no calibración: no escribe en `jetcobot.json` ni en `moveit.json`; la velocidad en rad/s sirve para `velocidad_articular_rad_s` solo tras decidir con qué velocidad de la API se trabaja. `plantillas/informe_2_paginas.md` (y `.pdf`) es el informe de dos páginas con los datos reales disponibles (tanda del ROSCar del 04/12 y mediciones del brazo 3; lo no medido figura como pendiente). `plantillas/prediccion.json` y `plantillas/informe_prediccion.md` son la plantilla de la predicción firmada y del informe de dos páginas; siguen el contexto del equipo y deben contrastarse con el HTML oficial.

### Presupuesto del pit

`python -m jetcobot.presupuesto_pit --reserva-moveit 2.0` cuenta las operaciones de cada estación con la estrategia real y suma el tiempo de pinza medido (`plantillas/presupuesto_pit.json`, velocidad API 10: abrir 1,34 s de media y 1,60 s de máximo, cerrar vacío 1,94 s). Con eso, E2 y E3 gastan 6,5–7,1 s solo en pinza de los 10 s del pit y dejan 2,9–3,5 s para 13 movimientos, frenado, acople, comunicación y arranque; E1 y E4 gastan 3,3–3,5 s. El cierre con pieza (J11) aún no está medido. `moveit.json` reserva 2 s para la pinza, menos de lo que necesitan E2/E3: subir `reserva_s` (≥7,1) o la comprobación de plazo engaña. Rellenando `t_mover_s` y `otros_s` con mediciones da el total y el tiempo máximo por movimiento. Es aritmética sobre mediciones, no una predicción del pit real.

### Plan de medición del TCP

`python -m jetcobot.plan_poses_tcp --inicio <6 ángulos de diagnostico>` imprime la lista de órdenes de `control_articular` (una estrella de ±18° por articulación, 12 movimientos, 13 poses) que cumple lo que exige `ajustar_tcp` (≥8 poses, ≥15° por articulación) sin liberar torque, y omite las que no dejen margen de 5° a los límites. No mueve el brazo; cada orden pide su confirmación. Al final, `ajustar_tcp resultados/tcp/*.csv`. Con datos sintéticos (también con ruido de 0,1°/0,1 mm) la estrella recupera el TCP y la convención; con el brazo real lo dirá `ajustar_tcp`.

### J12 en dry-run

`python -m jetcobot.pick_place_tablero plantillas/j12_poses.json` comprueba y presenta el guion del primer Pick & Place sin conectar con el brazo: poses completas, margen a los límites, saltos entre poses (tope 45°), tramos verticales y orden de la pinza. Con la plantilla sin rellenar solo informa de lo pendiente. No ejecuta nada; el ensayo físico exige el checklist de `plantillas/checklist_laboratorio.md`.

### MoveIt 2 y cronometraje del intercambio

Completar `configuracion/moveit.json`: `grupo` (`arm_group`), los seis nombres articulares y `base` (`dummy`) vienen ya rellenos del SRDF/URDF del fabricante (el SRDF declara el `virtual_joint` hacia `base_link`, pero la raíz del URDF es `dummy`: `fk_tcp` falla si `base` no coincide con el marco que devuelve MoveIt). Falta el enlace del TCP calibrado del modelo de laboratorio (`roscar.herramientas.verificar` lo revisa). Cargar la escena de la estación en `move_group`, con la mesa, el carro, las bandejas y sus geometrías de colisión. Configurar sus IDs en `objetos_requeridos` y una envolvente adjunta que cubra pinza abierta, cerrada y pieza. Se usan los servicios de escena, IK, cinemática directa, camino cartesiano y validez de estado (`/get_planning_scene`, `/compute_ik`, `/compute_fk`, `/compute_cartesian_path` y `/check_state_validity`). `reserva_s` es el tiempo que se reserva a la pinza al comprobar que la trayectoria cabe; `escala_velocidad` alarga las trayectorias (0,15 las hace unas 6,7 veces más lentas) y debe fijarse con las mediciones. [Servicio cartesiano de MoveIt 2](https://github.com/moveit/moveit_msgs/blob/ros2/srv/GetCartesianPath.srv). `abrir_moveit` no inicia ni cierra `rclpy` si ya hay un contexto, y acepta un nodo y una función de espera ajenos para convivir con un executor propio.

**Planificación híbrida.** En los registros de laboratorio el camino cartesiano de P2→P3 quedó entre 64 % y 78 % completo porque los dos destinos exigen configuraciones distintas del brazo (J2 de −108° a +4°, J3 de +92° a −127°): ninguna recta del TCP las une. `planificar` prueba primero la recta cartesiana. Si MoveIt devuelve una fracción menor que 1 y `permitir_articular` es `true`, pide la IK del destino sembrada con el estado anterior, interpola en el espacio articular con un paso máximo de `paso_articular_rad` (menor que `salto_max_rad`) y valida cada muestra con `/check_state_validity`. Reglas:

- Los tramos que solo cambian la altura (bajada y subida sobre la pieza) **nunca** se resuelven por articulaciones: si fallan en cartesiano, se rechaza la secuencia.
- Un tramo articular **no es una recta del TCP**. Solo se garantiza que las muestras no colisionan con la escena cargada y que cada salto articular está por debajo de `salto_max_rad`; no se comprueba la caja de trabajo entre muestras. Por eso el JSON de `planificar` anota `modo` y `fraccion_cartesiana` en cada tramo, y la consola avisa de cuántos son articulares: revisar el barrido del TCP antes de ejecutarlos.
- `velocidad_articular_rad_s` queda en `null` a propósito: el URDF y `joint_limits` del fabricante traen velocidades en cero y los registros no la miden. Mientras esté en `null`, `verificar` lo lista como pendiente y `PlanificadorMoveIt` rechaza la configuración. Medirla con `control_articular` y escribir la velocidad efectiva (no se reescala con `escala_velocidad`); define la duración de los tramos articulares y, con ella, la comprobación de `reserva_s`. `paso_articular_rad` = 0,05 rad es un valor de diseño (un tercio de `salto_max_rad`), no una medición.
- Con `permitir_articular: false` el comportamiento es el anterior: cualquier tramo incompleto inhibe la secuencia.

Observaciones de los registros que no se corrigen en el código: el `kinematics_solver_timeout` de 0,005 s del modelo del fabricante es corto para KDL (probar 0,05–0,1 s en una **copia** de `kinematics.yaml`; `modelo_jetcobot/` no se modifica); `move_group` termina con segmentation fault (−11) al cerrarlo con Ctrl-C, un problema de cierre de MoveIt 2 Humble sin relación con el plan; y `ros2_control` del paquete usa `mock_components`, así que MoveIt con ese paquete no mueve el brazo real (la ejecución pasa por el puerto del supervisor). Usar `allow_trajectory_execution:=false` y un entorno ROS aislado (dominio propio, `ROS_LOCALHOST_ONLY=1`); no cargar espacios de trabajo de otros grupos.

Orden recomendado antes de cualquier ensayo con MoveIt:

```sh
python -m jetcobot.diagnostico
python -m jetcobot.comprobar_modelo -n 10
python -m jetcobot.editor_mesas planificar 2 --ranuras 1 2 --extremos
python -m jetcobot.editor_mesas verificar 2 --zona-segura
python -m jetcobot.editor_mesas revisar 2
```

Ensayo de un intercambio, con cronometraje por operación:

```sh
python -m jetcobot.ensayo_intercambio 2 --ranura 1 --pose 0.02 -0.01 4 --plazo-s 6 --salida resultados/e2_banco
python -m jetcobot.ensayo_intercambio 2 --mesas configuracion/mesas.json --pose 0.02 -0.01 4 --plazo-s 6 --brazo-directo --zona-segura --salida resultados/e2_directo
```

Guardan `intercambio.json` y `operaciones.csv` con validación, movimientos, pinza, tiempo acumulado y margen del brazo, y avisan si `validar_recorrido` consume más del 25 % del plazo. El modo de banco usa geometría y tiempos sintéticos. `--brazo-directo` ejecuta la estrategia con `PuertoConfirmado` sobre el brazo, sin supervisor ni MoveIt: es la forma de medir el tiempo real del intercambio sin depender de la API hipotética. `--puerto-supervisor modulo` usa `PuertoConTrayectorias` y un módulo del equipo con `abrir_puerto(nodo, estacion)`; esa API, el modelo y la escena de laboratorio quedan por conectar y probar en ROS 2.

## ROSCar 1 · trabajo del subequipo del carro

- Completar `configuracion/roscar1.json` con el número del equipo asignado, los cuatro docks en el marco mapa, las velocidades validadas, la entrada verificada de `twist_mux`, la ganancia y la envolvente de acople. El límite de giro se aplica a cada pivote comandado cerca de la mesa. Cada parada envía tres ceros separados por el periodo de 0,05 s. Para el cronometraje del pit se conserva la marca física de reposo confirmada después del primer envío.
- La solicitud usa un objetivo de 3,5 cm y 5° frente al límite de aceptación de 4 cm y 6°. Se registra una corrección inicial y hasta dos reintentos, con un máximo de tres correcciones. Si el docente contabiliza dos maniobras totales, fijar `max_correcciones` en 2. Se espera `ESPERANDO` hasta 3 s dentro del presupuesto global. Si el estado de la estación es desconocido, por defecto el carro no solicita y falla al agotar la espera. `permitir_sin_estado` (en `false`) permite, si se activa, una primera solicitud tras 0,25 s con autorización de carrera; activarlo solo tras comprobar en laboratorio que el puente publica estados. Tras esperar se vuelve a medir. Ante un rechazo previo comprobado se permite volver a medir y solicitar de nuevo hasta dos veces. Se exige un historial completo hasta el resultado y que la estación no haya iniciado el intercambio. Ante un resultado incierto el carro se detiene y pide reconciliar las piezas.
- Mantener la sintonización existente del controlador. Para estimar las escalas residuales, registrar una sesión con iguales superficie y consigna, usando las columnas CSV `robot,sesion,tipo,comandado,medido`, robot `1`, tipo `recta_m` o `giro_deg` y ángulos con signo. `python -m banco.calibrar mediciones.csv --sesion pista_seca_01` devuelve la mediana, cantidad y rango de cada escala para esa sesión. En carrera se actualizan por EMA con paso limitado y con la primera observación de llegada, anterior a los ajustes del pit.
- Completar `configuracion/vision.json` con intrínsecos, resolución, distorsión, lado real e ID de cada tag36h11 y transformaciones homogéneas 4×4. En `A_desde_B` la matriz transforma coordenadas de B a A. El marco óptico usa x derecha, y abajo, z adelante. El tag usa x derecha e y arriba visto de frente. El dock coincide con la pose nominal de la base del carro y z apunta arriba. El detector refina esquinas a nivel subpíxel, estima candidatos con IPPE y comprueba su reproyección y compatibilidad con el plano. `max_altura_m` y `max_inclinacion_deg` se pueden ajustar globalmente o por estación. Verificar signos, escala y estabilidad con desplazamientos conocidos, también cerca de una vista frontal del tag planar.
- Para ensayar la ráfaga con fotos en orden de captura, ejecutar `python -m banco.medir_imagen 2 E2_01.png E2_02.png E2_03.png`. El script asigna marcas de tiempo a 30 Hz para ese ensayo. En carrera, conectar `ObservadorAprilTag.observacion` al callback de visión y suministrar un iterador de capturas con sus marcas monotónicas originales y un plazo de lectura. Por defecto, la estimación requiere tres cuadros coherentes dentro de 0,25 s y usa la marca del cuadro más antiguo aceptado para validar su frescura.
- La máquina de tanda usa los eventos de freno, arranque, llegada y falla. Dentro de un pit, la submáquina usa acople, disponibilidad, intercambio, confirmación de pose y salida. Verifica el retorno vacío a E1 después de E4. Si falta el reset, registra el pit como incompleto y usa la pose del AprilTag medida después del intercambio para la salida relativa autorizada.
- El tiempo de pit se mide desde el primer reposo confirmado hasta el primer movimiento de salida confirmado. Una reserva opcional por estación, por ejemplo `reserva_s: {"2": 5.0}` si se han medido cinco segundos para completar E2 después de solicitar, impide iniciar ese intercambio sin tiempo suficiente. Por omisión la reserva está vacía. El pit conserva el resultado medido y el cumplimiento de 10 s por separado, incluso si el intercambio ya estaba en curso al vencer el presupuesto.

## Enlace con el ROS del laboratorio

`RosDelCurso` publica `geometry_msgs/Twist` en la entrada verificada del mux, recibe `nav_msgs/Odometry` y `sensor_msgs/Image`, y ejecuta la visión de ráfaga. `roscar.adaptador_ros.laboratorio` mantiene los callbacks ROS en un ejecutor separado. Se necesita ROS 2 con `rclpy`, `cv_bridge` y los tipos instalados del puente del docente. Completar `configuracion/ros.json` con el tópico de imagen y la entrada efectiva del mux. `sellos` es `origen` (sello del mensaje, descartado fuera de `plazo_io_s`) o `llegada` (hora local de recepción) si los relojes difieren; un sello en cero usa la hora de llegada. Si la visión falla, el error informa cuántos mensajes se descartaron por sello.

El módulo de enlace, que debe corresponder al puente del laboratorio, exporta `conectar(nodo, receptor)`. Sus callbacks llaman a `actualizar_carrera`, `actualizar_enlace`, `actualizar_estacion` y `actualizar_resultado` de `RosDelCurso`. El objeto devuelto implementa `publicar_solicitud(estacion, equipo, pose, trae)`, `publicar_carrito(canal, carga)` (canales `evento`, `vuelta` y `telemetria`, con la carga ya conforme al contrato) y, solo con `"reset": "puente"`, `reset(pose)`. El reset devuelve un futuro cuyo resultado sea el booleano confirmado, o `None` si el servicio no está disponible. Solo debe activarse `historial_ordenado=True` cuando el puente acredite la asociación del resultado y el orden y la continuidad de los estados desde el envío hasta la respuesta. Una lectura aislada de `ESPERANDO` no acredita ese historial.

```sh
python -m roscar.adaptador_ros.laboratorio --puente modulo_del_laboratorio --registro resultados/pit_prueba
```

El lanzador espera fase activa, bandera verde, turno y enlace antes de ejecutar. La revisión pública del docente describe el puente local pero carece de sus mensajes y servicios instalados. El módulo de enlace y la prueba con robot y puente reales quedan pendientes de esa versión. [Arquitectura docente del carrito](https://github.com/codeplai/GranPrix/blob/main/docs/arquitectura/03-microros-pi5-carrito.md).

## Seguridad de las herramientas físicas

- `jetcobot/seguridad.py`: `abrir_brazo` se niega si otro proceso tiene abierto el puerto serie (revisa `/proc`; no cierra procesos ajenos). Los procesos de otros usuarios no son inspeccionables: comprobar también con `sudo fuser -v /dev/ttyUSB0` (el Fleet Agent puede reabrir el puerto).
- Toda herramienta que mueve el brazo (`diagnostico --mover`, `editor_mesas` verificación física, `ensayo_intercambio --brazo-directo`) exige escribir `SI` tras confirmar zona libre y brazo sujeto.
- Ante error o Ctrl+C se ordena `detener()` y siempre se cierra la conexión (`protegido`). Las herramientas de solo lectura cierran sin ordenar parada.
- Límite: la orden de parada del firmware no certifica que el brazo se detuvo y no detiene la pinza. Mantener el paro físico a mano.

## Versión de Python

La Jetson usa Python 3.10. Las herramientas del JetCobot y los tests se verifican también con 3.10. El contrato oficial de `vendor/granprix/pc-race` usa `StrEnum` (Python ≥ 3.11), por lo que `test_contrato` y `test_comunicacion` se saltan en 3.10; deben correrse en el PC con Python 3.11 o superior y pydantic 2.

## Simulación MoveIt de la cuna (integrante 2, 03/12/2026)

`experimentos/moveit_20261203/` (todo PROVISIONAL, solo simulación): `jetcobot_con_tcp.urdf` es una copia del modelo del fabricante con `tcp_firmware` (x = 16,65 mm) y `tcp_agarre` (x = 126,65 mm, pinza de 110 mm medida con regla); `moveit.json` usa `"tcp": "tcp_firmware"`, por lo que MoveIt debe cargar esa copia y no el URDF original. `validar_cuna.py` da 18/27 trayectorias con la cuna a 11 cm; los 9 fallos son todos `dy = -40 mm` y el descenso vertical queda en 0 %. Causa sin confirmar: un cálculo offline (`alcance_nominal --eje x`, TCP 126,65 mm, radio 140 mm, z = -48 mm) deja la IK al límite (error 11,5 mm / 2,6° con margen de 3°; margen 5° a 120 mm y 8,8° a 160 mm), lo que apunta a límite articular o rama de IK [Probable], pero no descarta la colisión de la caja de pinza (11,4 × 7 × 7 cm, sin medir). La velocidad de 0,5 del YAML es inventada: las duraciones simuladas no sirven para el pit de 10 s. No cambiar la ménsula de 11 a 9 cm sin probarlo físicamente.

### Enseñanza de poses sin soltar el torque

`python -m jetcobot.ensenar_poses --zona-segura --velocidad 5 --salida experimentos/<sesión>/poses_j12.json` lleva el brazo a una pose moviendo una articulación por orden (`j N grados`, ≤ `--paso-max`, tope 10°, velocidad ≤ 10, margen de 5° a los límites) y guarda con `guardar P2_agarre` los ángulos y coordenadas **leídos** en una copia de `plantillas/j12_poses.json`. Exige servos habilitados, brazo y pinza en reposo y pinza abierta antes de cada paso; cualquier anomalía detiene el brazo y termina. No acciona la pinza ni envía coordenadas. Probado con un brazo simulado (`tests/test_ensenar_poses.py`), no con el real.

### Consola web de laboratorio del JetCobot

`python -m jetcobot.consola --zona-segura --tolerancia-llegada <J06> [--salto-max 50]` (o `--simulado` para probarla sin brazo) sirve en la Jetson una página para el trabajo de laboratorio: estado a 2,5 Hz, **PARO** siempre visible (también con Esc), armado con una casilla de confirmación y el botón «Armar 120 s» (caduca a los 120 s y hay que volver a confirmar), registro grande con filtros y botón «Exportar CSV» (`registro_1.csv`, `registro_2.csv`…, también en la Jetson), articulaciones de una en una (paso ≤ 10°, velocidad ≤ 10, 5° de margen, pinza abierta), pinza con lectura final y tiempo mecánico (sirve para J11), guardado de las poses P0–P5 con los ángulos leídos, y el pick & place J12 **un paso por clic**, solo si el dry-run de `pick_place_tablero` está limpio. El agarre se verifica con `pinza.con_pieza` de `jetcobot.json` o, mientras falte J11, con confirmación visual. Escucha solo en `127.0.0.1` con token y comprobación de `Host`; desde la laptop se entra por túnel: `ssh -L 8090:127.0.0.1:8090 jetson@<IP>` y la URL que imprime. Registro y poses de cada sesión en `experimentos/consola/`.

Es una herramienta de laboratorio, no el programa de carrera: según la consigna, en la tanda la estación del equipo es el único worker del brazo y mover desde una web cuenta como intervención. El diseño sale de nuestras herramientas y del guion, no de la página de otro grupo. Probada con el brazo simulado (`tests/test_consola.py`, incluido un navegador sin errores de consola), no con el brazo real.

Notas de la consola tras la primera prueba con el brazo 3 (04/12): la pinza ya en posición (lectura 97 con la orden 100) no se vuelve a enviar; una orden espera hasta 1 s a que termine la lectura periódica de estado en vez de fallar con «Ocupado»; `--salto-max` (por omisión 45°, hasta 90°) fija el salto articular máximo entre poses de J12 y se decide conscientemente: la referencia del modelo ya pide 70–96° desde el reposo del fabricante, así que P0 debe ser una pose intermedia, no el reset.

### Simulador oficial de la predicción

El HTML del docente trae el simulador completo. Por parada: `tiempo de pit = tiempo de intercambio (+ 4 s si hay reintento)`; entre paradas gira (`φ/ca`, a 0,5 rad/s) y avanza (`L/cd`, a 0,10 m/s) con la escala que el controlador **cree** tener, mientras el carrito real tiene un error de escala (`sd`, `sa`) y ruido por tramo y por giro. Llega bien si el error de posición ≤ tolerancia (cm) y el de rumbo ≤ 6°. Estrategias: sin pit (a ciegas, la pieza cae si llega fuera de tolerancia), con reset de pose (la cámara mide con ruido `tag` y el siguiente tramo parte de esa pose) y con reset y recalibración (además `cd += α·(medido/comandado − cd)`, igual para `ca`). Una llegada fuera de tolerancia obliga a reacoplar (+4 s). La tabla promedia 40 corridas con semillas `semilla·1000 + n`; un solo `semilla` es una corrida. El simulador no modela fallos del brazo: el único dato del brazo es el tiempo de intercambio. `plantillas/prediccion.json` sigue ahora los nombres de sus parámetros.

`python -m roscar.herramientas.simulador_prediccion --tswap 6 --semilla 28 --vueltas 4` es un port a Python de ese simulador (mismo generador mulberry32 y mismo orden de llamadas al azar): una semilla da la misma corrida que la página, comprobado con tres corridas leídas de capturas (tiempo total, llegadas, error y rumbo de la última llegada y la tabla de 40 corridas). Calcula además los reintentos totales y el tiempo de cada vuelta, que la página no muestra, y con `--estrategia` y `--json` sirve para rellenar `plantillas/prediccion.json`. Los parámetros del carrito (escalas, ruidos, α) los miden los compañeros del ROSCar.

### carrito/ · código del carrito del Equipo 4

`carrito/` contiene el paquete ROS 2 `granprix_carrito`, sus herramientas y el manual (`carrito/docs/`), tal como los entregaron los integrantes del ROSCar el 05/12/2026, sin cambios de código. `tests/test_carrito.py` corre su `pytest` dentro de la suite (21 pruebas con OpenCV 4.x; con 5.x se saltan las de visión). Las decisiones pendientes y las diferencias con el reglamento están en `carrito/NOTAS_REVISION.md`; `carrito_oficial_propuesta.yaml` es una propuesta, no la configuración usada.

### Supervisor de estación provisional (carrito ↔ brazo)

`jetcobot/supervisor_estacion.py` (núcleo sin MQTT) y `jetcobot/supervisor_mqtt.py` (corredor con `paho`) unen el contrato del curso con `app_equipo`: reciben `granprix/estacion/<n>/solicitud` del carrito, validan turno, dock, bandera, estado y pose (≤ 4 cm y 6°), llaman a `estrategia.cambiar(pose, pieza_trae)` y publican `estado` (retenido, con último testamento `OFFLINE`) y `resultado` (`ok`, `pieza_dejo`, `t_cambio`, `motivo`). Bandera roja, broker perdido más de 3 s o un cambio de más de `--t-max-cambio-s` cortan la maniobra y ordenan `detener()`; **nunca sueltan el torque** (el documento del curso lo pide en bandera roja, pero no hay recuperación validada: decidirlo con el docente). Tras un corte la estrategia queda en «requiere revisión» y rechaza solicitudes hasta reconciliar cuna, pinza y bandejas.

```bash
# banco, contra el broker local de la pista del carrito (`carrito/herramientas/pista_local.py --equipo 4 --sin-estaciones`)
python -m jetcobot.supervisor_mqtt --estacion 2 --broker 127.0.0.1 --simulado
# brazo real: exige jetcobot.json y la mesa de la estación completos, --zona-segura y confirmar SI
python -m jetcobot.supervisor_mqtt --estacion 1 --broker 127.0.0.1 --brazo-directo --zona-segura --mesas configuracion/mesas.json
```

Probado con mensajes construidos con el `contrato.py` real del carrito, un brazo simulado y un cliente MQTT de mentira (`tests/test_supervisor_estacion.py`: 4 vueltas × 4 estaciones, rechazos con motivo, tiempo máximo, bandera roja, broker perdido, errores de la estrategia). **No** se ha probado con un broker real, con el piloto del carrito corriendo ni con el brazo. Es provisional: el supervisor oficial es del curso, su interfaz del brazo (`BrazoJetCobot`) no está confirmada con el docente, y cuando exista solo se entrega `app_equipo/`. La contraseña del broker va en `GRANPRIX_MQTT_CLAVE`.
