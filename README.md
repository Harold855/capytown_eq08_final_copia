# GranPrix Delivery · ROSCar 1 y estaciones JetCobot

Base de trabajo del grupo actual para programar el carro y ensayar las cuatro estaciones. Los 89 archivos comunes de `vendor/granprix` corresponden a la revisión docente. La implementación, los ensayos y las configuraciones del equipo se escribieron para este proyecto. La sintonización real del ROSCar 1 pertenece a su grupo y se incorpora al medir en laboratorio. [Repositorio del docente](https://github.com/codeplai/GranPrix/tree/285c82966a2de1d3b4eb39a64bad1415a14212db).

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

Con `--registro` se crea una carpeta nueva por tanda con `eventos.jsonl`, `pits.csv` e `index.html`. El [tablero local](http://127.0.0.1:8000/) muestra el origen de las mediciones, la fase, el tiempo de cada vuelta y el acumulado, y el margen de los pits. Los tiempos del banco son virtuales y no constituyen evidencia. El CSV incluye cada pit fallido, tiempo de visión, espera de estación, intercambio, reset y salida. Los tiempos sin movimiento confirmado se dejan vacíos.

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

Todas las herramientas se ejecutan desde la raíz del repositorio con `python -m roscar.herramientas.<nombre>`.

1. `verificar --parcial` lista lo que falta medir en `configuracion/` y detecta valores incoherentes (por ejemplo `entrada_mux` distinta de `topico_equipo`, docks repetidos o tags duplicados). Sin `--parcial` falla mientras haya `null`. `roscar.adaptador_ros.laboratorio` aplica la misma revisión antes de mover el robot.
2. `preflight` mide, durante unos segundos, la frecuencia y el desfase de reloj de `/odom` y de la imagen, que la entrada del mux tenga suscriptor y que nadie más publique en ella. Con `--camera-info <tópico> --escribir-vision` guarda `K`, `dist` y `tamano_px` en `vision.json` sin pisar valores ya medidos (`--forzar` los sobrescribe).
3. `caracterizar --sesion <nombre>` guía los ensayos de recta y giro, alternando el sentido. Tras cada movimiento pide el valor medido con cinta o transportador y lo guarda en `experimentos/caracterizacion.csv` junto con la odometría. Al terminar imprime `cd` y `ca` (total y por sentido). Fijar antes `velocidad_m_s` y `giro_rad_s`, o pasarlos con `--velocidad` y `--giro-rad-s`; los ensayos se limitan a 1 m y 180°.
4. `ver_tag <estación>` imprime la pose en vivo del carro respecto al dock y, al final, media, desviación y cuántas observaciones caen dentro de 4 cm y 6°. Sirve para comprobar signos de las transformaciones y la repetibilidad de la visión antes de acoplar.
5. `roscar.adaptador_ros.laboratorio` ejecuta la tanda y escribe `eventos.jsonl`, `pits.csv` y el tablero.
6. `resumen resultados/*/pits.csv` calcula por estación la mediana, el p95 y el máximo de cada fase, los pits fuera de 10 s, los que quedaron sin reset, los rechazos y una `reserva_s` sugerida (p95 de intercambio, confirmación y salida con margen).

La parte con ROS de estas herramientas se probó contra un `rclpy` sustituto (`tests/ros_falso.py`), no con ROS real.

## JetCobot · trabajo de estación

1. En `configuracion/mesas.json` se enseña cada mesa por separado. Cada punto es `[x_m, y_m, z_m, yaw_deg]`. `dock_en_base` expresa la pose ideal del origen del carro en la base del brazo. `cuna_en_carro` expresa el punto de agarre de la pieza en el marco del ROSCar 1. Las ranuras de entrega y recepción se expresan directamente en el marco del brazo. Medir con el TCP y la inclinación de herramienta que se usarán en carrera.
2. Enseñar un plano de tránsito con espacio libre y la posición de reposo en ese plano. Comprobar alcance y trayectorias desde reposo con el puerto del curso. La envolvente rectangular del brazo ficticio solo sirve para estudiar la secuencia.
3. Construir una instancia por estación y tanda con `app_equipo.preparar.preparar(brazo, estaciones, numero, ranura_confirmada, plazo_supervisor_s)`. El supervisor invoca `cambiar(pose, pieza_trae)`. E1 carga A, E2 cambia A por B, E3 cambia B por C y E4 descarga C. El resultado confirma la maniobra después de la retirada final.
4. El adaptador del brazo implementa `validar_recorrido`, `mover`, `abrir` y `cerrar` mediante el objeto del curso. Debe validar el camino completo desde la postura inicial, incluidas cinemática, colisiones e inclinación, y confirmar la finalización de cada acción o señalar fallo. `cerrar()` devuelve `True` solo si confirma que sostiene la pieza. El adaptador debe traducir la señal real de agarre a ese valor. Ante `vacia` o una confirmación ausente, la estrategia detiene la secuencia y pide reconciliar el estado físico. El supervisor conserva el control del turno, la cancelación, el torque y los plazos de llamadas bloqueadas. Las firmas concretas de ese puerto y el mecanismo de carga se confirman con la versión instalada en el laboratorio.
5. Tras un fallo parcial, `ultimo_registro` indica el último paso confirmado. El brazo queda bloqueado para una nueva maniobra de esa instancia. Tras una interrupción o reinicio, revisar físicamente cuna, pinza, ranuras y postura, y comunicar la ranura reconciliada antes de abrir otra instancia. El índice es local a esta tanda y supone una ranura de entrega y recepción coordinadas por intercambio.

Para probar en PC las poses que enseñe el equipo, añadir `--mesas configuracion/mesas.json` al ensayo de estación. Para la primera sesión física conviene empezar por E1 con una cuna fija a la altura medida del ROSCar 1. E2 y E3 permiten cronometrar después la maniobra doble completa. El plazo del brazo lo define el supervisor. El objetivo de 10 s corresponde al pit entero.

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

El módulo de enlace, que debe corresponder al puente del laboratorio, exporta `conectar(nodo, receptor)`. Sus callbacks llaman a `actualizar_carrera`, `actualizar_enlace`, `actualizar_estacion` y `actualizar_resultado` de `RosDelCurso`. El objeto devuelto implementa `publicar_solicitud(estacion, equipo, pose, trae)` y `reset(pose)`. El reset devuelve un futuro cuyo resultado sea el booleano confirmado, o `None` si el servicio no está disponible. Solo debe activarse `historial_ordenado=True` cuando el puente acredite la asociación del resultado y el orden y la continuidad de los estados desde el envío hasta la respuesta. Una lectura aislada de `ESPERANDO` no acredita ese historial.

```sh
python -m roscar.adaptador_ros.laboratorio --puente modulo_del_laboratorio --registro resultados/pit_prueba
```

El lanzador espera fase activa, bandera verde, turno y enlace antes de ejecutar. La revisión pública del docente describe el puente local pero carece de sus mensajes y servicios instalados. El módulo de enlace y la prueba con robot y puente reales quedan pendientes de esa versión. [Arquitectura docente del carrito](https://github.com/codeplai/GranPrix/blob/main/docs/arquitectura/03-microros-pi5-carrito.md).

## Estado de verificación

Se ejecutaron en PC los ensayos de estación, tanda y contrato. La tanda nominal usa escalas reales **del modelo** de 1,03 y 1,02 y 0,2 s virtuales por acción del brazo. La batería incluye 15 combinaciones de escalas en cuatro vueltas, límite exacto de 10 s, cambios parciales, inventario agotado, pérdida de permiso, reset fallido, tags caducados y validación de una pose desde imágenes sintéticas.

Quedan pendientes las medidas del grupo actual, la unión con las APIs instaladas, la prueba del paro físico y la del primer pit integrado. La copia docente aportada describe el supervisor y el puente del carro y aporta el contrato y PC-Race. El equipo dispone aquí de los puntos de conexión para esa integración. Las configuraciones de laboratorio llevan `null` en los campos por medir. Los valores de ejemplo viven en `banco/` y `tests/`.

Documentación del curso incluida en [estación JetCobot](vendor/granprix/docs/arquitectura/02-jetcobot-estacion.md), [carrito MicroROS-Pi5](vendor/granprix/docs/arquitectura/03-microros-pi5-carrito.md) y [contrato MQTT](vendor/granprix/docs/arquitectura/00-contrato-mqtt.md).
