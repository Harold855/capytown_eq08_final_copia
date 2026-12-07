# Índice rápido del código · Equipo 4 (JetCobot)

Para buscar algo durante la sustentación: cada archivo, qué hace y sus funciones principales (el detalle está en los comentarios de cada archivo). Los scripts se lanzan con `python3 -m jetcobot.<nombre>` desde la raíz del repositorio, salvo los indicados.

## jetcobot/ · herramientas de laboratorio del brazo

### `jetcobot/ajustar_tcp.py`
Ajuste offline (sin brazo): dónde está en 6_Link el punto que informa el firmware y qué convención usa para rx, ry, rz.

- `extraer`: Saca los pares ángulos/coordenadas de cualquier JSON/CSV de las herramientas.
- `cargar`: Lee las fuentes y junta las muestras.
- `fk`: Pose del enlace 6_Link para unos ángulos (grados).
- `rotacion_firmware`: Rotación del firmware según el orden de ejes probado.
- `angulo_rot`: Ángulo entre dos rotaciones.
- `promedio_rot`: Rotación media (para la rotación fija C entre firmware y enlace).
- `rpy`: Matriz -> roll, pitch, yaw.
- `ajustar`: Mínimos cuadrados: TCP p en 6_Link, desfase b de la base y la convención más constante.
- `fragmento_urdf`: Texto URDF para una COPIA del modelo (nunca el del fabricante).
- `main`: CLI: imprime TCP, desfase, convención y el fragmento URDF.

### `jetcobot/alcance_nominal.py`
Estudio de alcance con el URDF (sin brazo ni ROS): cinemática directa/inversa y casos de tolerancia del carro.

- `rpy_a_matriz`: Roll/pitch/yaw -> matriz 3x3.
- `homogenea`: Matriz 4x4 de una articulación fija del URDF.
- `rotacion_eje`: Rotación de q radianes alrededor de un eje.
- `numeros`: Lee 'x y z' de un atributo URDF.
- `Cadena`: Cadena serie base -> punta del URDF.
- `cuna_en_base`: Misma composición que Mesa.cuna: dock · pose · cuna.
- `casos_tolerancia`: Centro y 8 direcciones a ±4 cm, cada una con ±6°.
- `main`: CLI: --eje elige el eje de la herramienta (+x de 6_Link en este URDF).

### `jetcobot/analizar_articular.py`
Resume los CSV de control_articular: sesgo, repetibilidad, velocidad efectiva y tolerancia candidata por articulación.

- `leer`: Lee y valida los CSV (columnas de control_articular).
- `numero`: float o None si el campo viene vacío.
- `analizar`: Agrupa por (articulación, velocidad) y calcula estadísticas.
- `main`: CLI: imprime la tabla; no escribe en jetcobot.json.

### `jetcobot/brazo.py`
Conecta con el JetCobot real vía pymycobot y lo expone con la interfaz mínima que usa la estrategia (BrazoBajoNivel).

- `lectura`: Normaliza una lectura del firmware: lista de n floats, o None si vino vacía/-1.
- `escalar`: -1 o None del firmware significa «no pude leer» -> None.
- `BrazoPyMyCobot`: Envoltorio de un objeto pymycobot (mc): sus métodos devuelven None ante lecturas vacías.
- `cargar_config`: Lee jetcobot.json y devuelve (ConfigBrazo, datos crudos).
- `config_desde_datos`: Construye ConfigBrazo; exige que todo lo medido esté en el JSON (null = sin medir).
- `abrir_brazo`: Abre la conexión real: puerto/baudios del JSON o de los argumentos.

### `jetcobot/calibrar_pinza.py`
Analiza los datos J09-J11 de la pinza sin hardware; propone umbrales sin tocar jetcobot.json.

- `plantilla`: Crea un CSV con n repeticiones vacías por estado.
- `analizar`: Lectura típica y tolerancia por estado (solo filas confirmadas a la vista); `margen` se suma al error observado.
- `main`: CLI con subcomandos plantilla y analizar.

### `jetcobot/comprobar_modelo.py`
Compara el modelo de MoveIt (URDF, TCP, base) con las coordenadas que informa el firmware, en 8+ poses.

- `angulo_entre`: Diferencia de orientación entre dos cuaterniones.
- `huella`: SHA-256 de los archivos: si cambian, la comprobación deja de valer.
- `muestra`: Una pose: firmware frente a modelo (error de posición y de orientación).
- `evaluar`: Diagnóstico: error constante (TCP/base), variable (longitudes/offsets) o de convención de ángulos.
- `capturar`: Pide n poses al operador y lee dos veces para asegurar que el brazo está quieto.
- `modelo_valido`: (ok, motivo): ¿existe la comprobación, pasó y es de estas mismas configuraciones?
- `main`: CLI: captura, evalúa y guarda experimentos/modelo_moveit.json; --analizar reevalúa sin brazo.
- `imprimir`: Resumen del diagnóstico.

### `jetcobot/consola.py`
Consola web de laboratorio (solo 127.0.0.1 + token): estado, PARO, articulaciones, pinza, poses y J12 paso a paso, con exportación CSV.

- `ErrorConsola`: Error de validación: se muestra al operador y no mueve nada.
- `Parada`: Se lanza si el operador pulsa PARO a mitad de un movimiento.
- `BrazoInterrumpible`: Envoltorio del brazo: tras PARO, la siguiente lectura lanza Parada y quien mueve ordena stop().
- `mover_angulos`: Mueve las 6 articulaciones a la vez (send_angles) y espera a que queden quietas; ante fallo ordena stop().
- `Consola`: Estado y órdenes de la consola; la usa el servidor HTTP (manejador).
- `McSimulado`: Brazo simulado con los métodos de pymycobot, para --simulado y las pruebas.
- `manejador`: Crea el manejador HTTP: GET / y /api/estado y /api/exportar; POST /api/<orden>.
- `main`: CLI: --simulado o --zona-segura; escucha en 127.0.0.1 y muestra la URL con token.

### `jetcobot/control_articular.py`
Mueve UNA articulación con send_angle y registra tiempos, sesgo y repetibilidad (J05-J08) en CSV/JSON.

- `leer_seis`: Valida una lectura de 6 valores finitos; si no, lanza «Lectura incompleta/no valida».
- `leer_con_reintentos`: Reintenta (5 x 20 ms) las lecturas vacías que el firmware da tras una orden.
- `comprobar_inicio`: Antes de mover: servos activos, brazo y pinza quietos y pinza abierta (lectura 95-100).
- `comprobar_limites`: Rechaza si alguna articulación queda a menos de `margen` grados de su límite.
- `mover`: Ordena el movimiento y mide cuándo arranca y cuándo queda quieta; `referencia`: ángulos antes de mover.
- `serie`: Ida y vuelta entre el ángulo inicial y el objetivo, por velocidad y repetición; `mover_` se inyecta en pruebas.
- `resumir`: Por velocidad y sentido: error medio (sesgo), repetibilidad, velocidad efectiva y llegadas.
- `main`: CLI: valida argumentos, confirma con SI y escribe CSV/JSON nuevos (nunca sobrescribe).

### `jetcobot/diagnostico.py`
Diagnóstico del brazo: lee latencia, ruido, pose, pinza y límites sin mover (opcional: un movimiento corto cronometrado).

- `pose6`: Convierte las coordenadas del firmware a Punto; nótese el orden: yaw=rz, rx, ry.
- `latencia`: Repite una lectura n veces: mediana, p95, máximo y fallos.
- `dispersion`: Ruido: desviación estándar de cada componente con el brazo quieto.
- `cerca_de_limites`: Números (1-6) de las articulaciones cerca de su límite.
- `leer_limites`: Límites articulares del firmware, o None si no los expone.
- `diagnosticar`: Solo lectura: devuelve (informe, fallos críticos).
- `probar_movimiento`: Opcional (--mover): sube dz_mm y vuelve; con --pinza abre y cierra vacía.
- `main`: CLI; --mover exige --zona-segura y confirmar SI.
- `imprimir`: Resumen legible en pantalla.

### `jetcobot/editor_mesas.py`
(sin descripción)

- `nombres`: Nombres de las poses de una estación según su rol.
- `parsear_pose`: 'x y z rx ry rz' (mm y grados) -> Punto.
- `desde_brazo`
- `asignar`: Escribe la pose en el JSON como [x,y,z,rx,ry,rz] en metros y grados.
- `obtener`
- `faltan`
- `guardar`: Guarda con copia .bak y escritura atómica.
- `revisar_estacion`: (faltan, errores, avisos): poses pendientes, inclinación, caja de trabajo, separación y tránsito.
- `clave`: ----------------------------------------------- secuencias cartesianas → configuraciones articulares
- `secuencias`: Secuencias reposo -> traslados -> reposo de cada ranura (y de los casos extremos).
- `puntos_de_secuencia`
- `cargar_articulares`
- `revisar_articulares`: Qué puntos aún no tienen configuración articular verificada con el brazo.
- `cerca`
- … y 9 más

### `jetcobot/ensayo_intercambio.py`
Ejecuta un intercambio E1-E4 completo (banco, puerto del supervisor o brazo directo) y guarda JSON/CSV con tiempos.

- `ensayar`: Corre cambiar() con cronómetro y arma el informe (operaciones, margen, avisos).
- `guardar`: Escribe intercambio.json y operaciones.csv en una carpeta nueva.
- `main`: CLI: banco por omisión; --brazo-directo (con --zona-segura) usa el brazo real.

### `jetcobot/ensayo_pinza.py`
Mide la pinza sin mover el brazo: lectura final y tiempo mecánico por orden, o barrido de velocidades (J09-J11).

- `leer_valor`: Lectura de pinza válida (0-100) o error.
- `comprobar_reposo`: El brazo y la pinza deben estar quietos antes de ordenar.
- `confirmar`: Pide escribir SI.
- `medir`: Ordena la pinza; t_reposo = primera lectura de la racha final quieta; t_confirmado = cuando la racha es estable.
- `barrido`: Cierra y abre por cada velocidad y repetición; se detiene al primer fallo.
- `resumir_barrido`: Mediana y máximo de t_reposo por (acción, velocidad).
- `escritor_exclusivo`: Abre un CSV nuevo (modo «x»: no sobrescribe) y devuelve su función de escritura.
- `limite_velocidad`: Tope de velocidad: 10 salvo --permitir-hasta, sin pasar de velocidad_max del JSON.
- `main`: CLI: una medición (--estado/--consigna) o un barrido (--barrido).

### `jetcobot/ensenar_poses.py`
Lleva el brazo a una pose moviendo UNA articulación por orden (sin soltar el torque) y guarda lo leído.

- `margenes`: Grados que le quedan a cada articulación hasta su límite más cercano.
- `escribir`: Guarda el JSON de poses de forma atómica (archivo .tmp + os.replace).
- `pendientes`: Nombres de las poses (P0..P5) que aún no se han guardado.
- `sesion`: Bucle interactivo de comandos: j N D, estado, guardar P, pendientes, fin.
- `main`: CLI: valida, abre el brazo dentro de `protegido`, pide SI y entra en la sesión.

### `jetcobot/moveit.py`
Planifica con MoveIt 2 (servicios IK, FK, camino cartesiano y validez); sirve de validador de poses, no ejecuta en el brazo real.

- `TramoPlaneado`: modo/fraccion: se anota si el tramo fue recto («cartesiano») o articular.
- `posiciones`: Posiciones articulares (rad) de las articulaciones pedidas.
- `cercanas`: ¿Dos configuraciones articulares están a menos de `tolerancia`?
- `temporizar`: Alarga los tiempos de la trayectoria por `factor` (escala de velocidad).
- `solo_z`: Tramos solo verticales (subir/bajar) nunca se resuelven por espacio articular.
- `pose_ros`: Punto del equipo -> mensaje Pose de ROS.
- `cuaternion`: Orientación (rx, ry, rz) -> cuaternión, igual que usa el firmware.
- `validar_datos`: Revisa moveit.json sin ROS: grupo, articulaciones, TCP, envolvente y límites.
- `PlanificadorMoveIt`: Cliente de los servicios de move_group (IK, FK, camino cartesiano, validez de estado, escena).
- `abrir_moveit`: Contexto que crea el planificador (y el nodo si no se da) y lo cierra al salir.
- `duracion_s`: Segundos que tardaría la secuencia planificada.
- `PuertoConTrayectorias`: HIPÓTESIS: ejecuta por un puerto autorizado las trayectorias que aprobó MoveIt (la API oficial no existe aún).

### `jetcobot/pick_place_tablero.py`
Dry-run del primer pick & place (J12): revisa poses y guion paso a paso SIN conectar con el brazo.

- `finitos`: ¿Lista de n números finitos?
- `revisar`: Devuelve (errores, pendientes, pasos, tiempo estimado); la consola ejecuta J12 solo si no hay errores.
- `main`: CLI: imprime el guion y los pendientes; código 0 solo sin errores.

### `jetcobot/plan_poses_tcp.py`
Genera la lista de movimientos (estrella de ±amplitud por articulación) que necesita ajustar_tcp; no mueve el brazo.

- `plan`: Devuelve (pasos de control_articular, poses resultantes, avisos).
- `main`: CLI: --inicio con los 6 ángulos actuales (de diagnostico).

### `jetcobot/presupuesto_pit.py`
Reparte los 10 s del pit con los tiempos medidos de la pinza y cuenta las operaciones de cada estación.

- `operaciones`: Cuenta (movimientos, cierres, aperturas) de cada estación.
- `valor`: Valor medido (media o máx.) o None si aún está pendiente.
- `presupuesto`: Tiempo de pinza por estación, hueco que queda para movimientos/acople/comunicación y reserva_s necesaria.
- `main`: CLI: lee plantillas/presupuesto_pit.json.

### `jetcobot/seguridad.py`
Salvaguardas comunes de las herramientas que mueven el brazo: puerto exclusivo, confirmación y parada garantizada.

- `ocupantes_puerto`: Busca en /proc/*/fd qué procesos tienen abierto el puerto serie.
- `exigir_puerto_libre`: Falla si otro proceso usa el puerto; avisa si no pudo inspeccionar a todos (usar sudo fuser).
- `confirmar_zona`: Exige escribir SI (zona libre y paro a mano); `pedir` se inyecta en las pruebas.
- `protegido`: Garantiza detener() ante error/Ctrl+C y siempre cerrar la conexión.

### `jetcobot/supervisor_estacion.py`
Supervisor de estación PROVISIONAL (sin MQTT): valida solicitudes del carrito y llama a la estrategia; corta ante bandera roja, broker caído o tiempo máximo.

- `ConfigSupervisor`: Parámetros: estación, equipo aceptado en laboratorio, tolerancias (4 cm, 6°) y tiempo máximo del cambio.
- `SupervisorEstacion`: Máquina de estados LIBRE -> ESPERANDO -> CAMBIANDO -> LISTA; recibe mensajes y devuelve publicaciones.

### `jetcobot/supervisor_mqtt.py`
Corredor MQTT del supervisor provisional: conecta SupervisorEstacion con el broker (paho) y elige brazo simulado o real.

- `cliente_paho`: Crea el cliente MQTT (paho 1.x o 2.x) con usuario y último testamento OFFLINE.
- `correr`: Bucle principal: callbacks de conexión/mensaje y publicación de lo que devuelve sup.paso().
- `main`: CLI: --simulado o --brazo-directo (+ --zona-segura); crea estrategia y supervisor.

### `jetcobot/validar_fk_local.py`
Valida la cinemática directa de MoveIt contra poses conocidas (solo consultas, sin mover el brazo).

- `main`: Pide la FK de cada pose a MoveIt y compara con lo esperado.

### `jetcobot/validar_ik_local.py`
Valida la cinemática inversa (IK) de MoveIt contra una cadena propia del URDF; no ejecuta trayectorias.

- `CadenaJetCobot`: Cadena de alcance_nominal cuya FK toma el eje x de 6_Link como eje de la herramienta.
- `estado`: Arma el RobotState para unos ángulos.
- `consultar`: Llama a un servicio y espera la respuesta.
- `fk_moveit`: FK de MoveIt para los ángulos q.
- `eje_x`: Eje x de la herramienta a partir del cuaternión de la pose.
- `xyz`: Posición de la pose como vector.
- `main`: Compara IK/FK de MoveIt con la cadena propia en casos de prueba.

### `jetcobot/validar_registros.py`
Valida los CSV de laboratorio (geometría, ensayo, pit): columnas, números finitos y «pendiente:<motivo>».

- `pendiente`: ¿El dato está marcado como pendiente con motivo?
- `revisar`: Lista de (fila, problema); la fila 0 es la cabecera.
- `main`: CLI: validar_registros {geometria|ensayo|pit} archivo.csv.

### `jetcobot/validar_trayectoria_local.py`
Trayectoria cartesiana preliminar con MoveIt (solo planificación, sin hardware).

- `main`: Planifica reposo -> aproximación -> agarre -> ... con /compute_cartesian_path y guarda el resultado.

### `jetcobot/validar_trayectoria_r1.py`
Trayectoria cartesiana preliminar con MoveIt (solo planificación, sin hardware).

- `main`: Planifica reposo -> aproximación -> agarre -> ... con /compute_cartesian_path y guarda el resultado.

## app_equipo/ · estrategia desplegable (solo biblioteca estándar)

### `app_equipo/adaptador.py`
Puerto del brazo con confirmación física: un retorno normal significa que la operación terminó de verdad.

- `BrazoBajoNivel`: Lo mínimo que hay que preguntarle al brazo (implementado por jetcobot/brazo.py).
- `ConfigBrazo`: Tolerancias, lecturas de la pinza, área de trabajo y velocidades; sale de jetcobot.json.
- `PuertoConfirmado`: Implementa PuertoManiobra: espera la confirmación física y ordena detener() ante fallo.

### `app_equipo/cronometro.py`
Cronómetro por vueltas y puerto que mide la duración de cada operación del brazo.

- `Cronometro`: Reloj inyectable: guarda cada vuelta con su duración y el acumulado.
- `PuertoCronometrado`: Envuelve un puerto y mide validar_recorrido, mover, abrir y cerrar sin cambiar su comportamiento.

### `app_equipo/estrategia.py`
Estrategia del cambio de pieza E1-E4: planifica la secuencia y la ejecuta por el puerto del brazo con confirmaciones.

- `PuertoManiobra`: Interfaz del brazo que usa la estrategia: validar_recorrido, mover, abrir, cerrar (True = confirmado).
- `Paso`: Un paso del plan: acción (mover/abrir/cerrar), punto y detalle.
- `ResultadoCambio`: Lo que devuelve cambiar(): ok, pieza_dejo, t_cambio y el error si falló.
- `planificar`: Plan de un cambio: por cada traslado (cuna->recepción, entrega->cuna) 8 pasos, y al final el reposo.
- `EstrategiaDeCambio`: Una instancia por estación y tanda; `ranura` cuenta las vueltas ya hechas (0-4).

### `app_equipo/geometria.py`
(sin descripción)

- `finitos`: ¿Todos son números reales finitos (sin NaN/inf)?
- `angulo`: Normaliza un ángulo a [-180, 180).
- `rotar`: Gira el vector (x, y) un ángulo en grados (antihorario).
- `PoseDock`: Pose del carrito en el marco del dock: dx, dy (m) y dth (°), como en el contrato MQTT.
- `Punto`: yaw = rz; rx, ry = inclinación de la herramienta (opcionales).
- `formatear`: Texto legible (mm y grados).
- `Mesa`: Poses de una estación: dock en la base del brazo, cuna en el carrito, reposo, tránsito y 4+4 ranuras.
- `cargar_mesa`: Construye la Mesa desde mesas.json; falla si faltan poses o hay ranuras repetidas (no admite pilas).

### `app_equipo/preparar.py`
Construir la estrategia a partir de las mediciones de la estación seleccionada.

- `preparar`

### `app_equipo/puerto.py`
Piezas comunes del puerto: interrupción y paso de argumentos opcionales (plazo, cancelar).

- `Interrumpido`: El supervisor cortó la maniobra.
- `comprobar_envio`: Antes de enviar una orden: lanza si hay cancelación o no queda plazo.
- `aceptados`: Filtra `opciones` a las que la función acepta (un puerto sin plazos sigue funcionando).

## banco/ · pruebas sintéticas (datos virtuales)

### `banco/calibrar.py`
Estima las escalas del carro (cd distancia, ca giro) como mediana de medido/comandado en una sesión de mediciones.

- `estimar`: filas: CSV con robot, sesion, tipo (recta_m|giro_deg), comandado y medido; devuelve cd y ca (mediana, n, mín, máx).

### `banco/estacion.py`
Corre un intercambio de una estación en el banco sintético y muestra los pasos.

- `main`: CLI: estación, --ranura y --pose (dx dy dth).

### `banco/medir_imagen.py`
Mide la pose del carro en una imagen con el código alternativo roscar/vision.

- `main`: CLI: una o varias imágenes de la estación -> pose del carro (dx, dy, dth); varias usan la ráfaga de vision.json.

### `banco/tanda.py`
Banco sintético: reloj virtual, brazo falso y un circuito completo de 4 vueltas para probar sin hardware (datos no reales).

- `Reloj`: Reloj virtual: avanza solo con paso(); se llama como una función.
- `BrazoBanco`: Brazo falso: cada operación tarda `segundos_por_paso` de reloj virtual y siempre confirma.
- `mesa_ficticia`: Mesa de ejemplo con 4+4 ranuras; NO son medidas reales.
- `Circuito`: 4 estaciones + carro simulado con escalas reales distintas de las estimadas (cd_real, ca_real).
- `main`: CLI: --vueltas, --json, --registro; resumen 16 pits / 10 s.

## Otros scripts del brazo

### `control_reintentos.py`
Ejecuta control_articular repitiendo solo las LECTURAS vacías del firmware (las órdenes nunca se repiten).

- `Reintentos`: Envuelve el objeto pymycobot: las lecturas vacías (None, -1, []) se reintentan hasta 3 veces.
- `abrir`: Abre el brazo normal y sustituye `mc` por el envoltorio.

### `roscar/herramientas/simulador_prediccion.py`
Port a Python del simulador oficial (pestaña Simulador): reintentos totales y tiempo por vuelta para la predicción firmada.

- `Parametros`: Los parámetros ajustables de la página: errores de escala, ruidos, alfa, tolerancia, tiempo de intercambio, vueltas y semilla.
- `mulberry32`: Generador pseudoaleatorio de la página: misma semilla -> misma corrida.
- `Azar`: Números uniformes y normales (Box-Muller) con el mismo orden de llamadas que la página.
- `wrap`: Normaliza un ángulo a (-pi, pi].
- `simular`: Una corrida: tramo (giro + avance con escalas estimadas) y pit en cada dock.
- `tiempos_por_vuelta`: Duración de cada vuelta.
- `comparar`: Tabla de las tres estrategias promediando 40 corridas (semillas semilla·1000+n).
- `main`: CLI: tabla de las tres estrategias, o una corrida con --estrategia/--json.

### `roscar/herramientas/verificar.py`
Revisa qué falta o es inválido en los JSON de configuracion/ (null = sin medir); no mueve nada.

- `pendientes`: Rutas de los campos obligatorios todavía en null.
- `completo`: ¿No queda ningún null obligatorio?
- `invalidos_roscar`: Valores incoherentes de roscar1.json (código alternativo del carro).
- `invalidos_ros`: Tópicos y dominios ROS.
- `invalidos_vision`: Cámara y tags.
- `invalidos_evidencia`: Carpeta y archivos de evidencia.
- `invalidos_jetcobot`: jetcobot.json: velocidades, tolerancias y lecturas de pinza distinguibles.
- `invalidos_moveit`: moveit.json: grupo, articulaciones y parámetros de planificación.
- `invalidos_mesas`: mesas.json: poses y ranuras de cada estación.
- `revisar`: Devuelve {archivo: (pendientes, inválidos)}.
- `bloqueos`: Lo que impide correr la carrera (las mesas del brazo no cuentan).
- `main`: CLI: `--parcial` solo informa lo pendiente.

## Configuración y datos

| Archivo | Qué contiene |
|---|---|
| `configuracion/jetcobot.json` | Puerto, baudios, límites articulares y lo que se mide del brazo (`null` = sin medir) |
| `configuracion/mesas.json` | Poses de las 4 estaciones (dock, cuna, reposo, tránsito, 4 entregas y 4 recepciones) |
| `configuracion/moveit.json` | Parámetros de MoveIt: grupo, articulaciones, TCP, planificación |
| `configuracion/medidas_fisicas_aprox.json` | Medidas a cinta del 04/12 (cubo, pinza, carro, cuna, tablero J12) |
| `configuracion/j12_referencia_modelo.json` | Articulaciones del modelo para el pick & place (referencia, no órdenes) |
| `plantillas/` | Guion y checklist de laboratorio, CSV de captura, predicción, informe y guía de sustentación |
| `experimentos/`, `bitacora/` | Datos de las sesiones y estado del trabajo |

## Qué NO tiene comentarios nuevos

- `roscar/` (código alternativo del carro, salvo `simulador_prediccion.py` y `verificar.py`): ya tiene descripciones de módulo.
- `carrito/` (código del equipo del carro, entregado por ellos) y `vendor/` (repositorio del curso, sin modificar).
- `tests/` y `modelo_jetcobot/` (modelo del fabricante, sin cambios).
