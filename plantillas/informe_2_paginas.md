# Informe final · GranPrix Delivery Semiautónomo

Equipo 4 · Robótica – CapyTown · ROSCar (Yahboom MicroROS-Pi5) y JetCobot myCobot 280 (brazo 3) · Datos al 07/12/2026

## 1. Resumen

Un carrito autónomo recorre un cuadrado de 2 m, se detiene en cuatro estaciones y, en dos de ellas, un brazo cambia la pieza que lleva, todo dentro de 10 s. El carrito ya completó una tanda real con AprilTags el 04/12 y dejó claro qué corregir. El brazo ya se maneja y se mide con seguridad, pero **todavía no hay un intercambio de pieza real**. Este informe usa solo datos medidos y lo que falta aparece como pendiente.

## 2. Tanda real del carrito (04/12)

| Concepto | Resultado |
|---|---|
| Vueltas válidas | **1 de 4** (tiempo registrado 11 min 12,9 s) |
| Intervenciones humanas | **6** |
| Estaciones | Las cuatro simuladas, sin brazo real conectado |
| Velocidad de avance | 0,12 m/s, mientras el reglamento permite 0,20 |
| Pit de E2 y E3 | 14,7 a 15,9 s, sobre los 10 s permitidos |
| Error al llegar a la estación | 12 a 21° en casi todas las paradas. El peor tramo (E1 a E2, vuelta 1) llegó a 35,7 cm y 51,7° |
| Escala de distancia (cd) | Se estabilizó cerca de 0,97 |
| Escala de giro (ca) | Subió de 0,98 a 1,21 y no se estabilizó |

Según la rúbrica, con una sola vuelta válida la tanda vale 0 de 4 y con 6 intervenciones la autonomía vale 0 de 3. Pit, estación, evidencia y tablero siguen sin confirmarse con datos reales.

## 3. Qué falló y por qué

| Qué se vio | Causa | Qué lo corrige |
|---|---|---|
| Llegaba torcido a casi todas las estaciones | El giro de arranque (0,98) estaba lejos del real (cerca de 1,2) y el carro lo fue aprendiendo en plena tanda | Arrancar con la escala de giro en 1,20 |
| Corregía una y otra vez hacia el mismo lado | La cámara está girada 7,5° y el carro creía estar torcido | Compensar esos 7,5° en la configuración |
| No encontraba el marcador al llegar | Llegaba desalineado y el marcador salía del campo de la cámara (unos 52°) | Barrido más amplio y llegada mejor alineada |
| Vaivén a izquierda y derecha en la cruz | Una escala de giro mal puesta (se probó 0,87) | Volver a 0,98 o usar la aprendida |
| Conexión perdida y puerto ocupado | Quedaban programas viejos y dos copias del carro | Cerrar todo y relanzar en orden |
| Giros débiles y cámara que se corta | Batería por debajo de 7 V | Empezar cada tanda con 8,2 V o más |

El error de unos 15° no está explicado del todo. Puede venir del giro o de la deriva durante los 2 m de avance, y es lo principal que falta entender.

## 4. Brazo JetCobot (brazo 3)

Estas son las mediciones del 04/12. Sirven como orden de magnitud porque son pocos datos y no se pueden fijar como tolerancia definitiva.

| Concepto | Valor |
|---|---|
| Comunicación con el brazo | Lectura en 37 ms y 0 fallos en 20 lecturas |
| Pinza | Una acción tarda 1,0 s, más rápido que el otro brazo (1,3 a 1,9 s) |
| Error al llegar a una posición | De 0,06° a 1,91° en 22 movimientos de 10°. Los peores son J4 y J6 |
| Paro de emergencia por software | Cortó el movimiento en 6 de 6 intentos |
| Cubo y pinza | Cubo de 30 mm y pinza abierta de 59 mm |
| Tablero de prueba | Cubo a 222 mm y casilla a (153, 155) mm de la base, con unos 10 mm de duda |

| Tarea | Estado |
|---|---|
| Control seguro desde una página web, con paro y confirmación | Hecho |
| Repetibilidad de las seis articulaciones | Pendiente de repetir con el arreglo de lecturas |
| Agarre con cubo | Pendiente de medir |
| Pick & place sobre el tablero | Pendiente, 0 % real |
| Intercambio en E2 y E3 con el carro y pit de 10 s o menos | Pendiente, nunca se probó con cubo ni con carro |
| Conexión con el carrito | Probada solo en simulación |

## 5. Predicción y resultado

| Concepto | Predicción | Real |
|---|---|---|
| Reintentos totales (4 vueltas) | Pendiente | Pendiente |
| Tiempo por vuelta | Pendiente | 1 vuelta válida en 11 min 12,9 s |
| Pits dentro de 10 s (de 16) | Pendiente | E2 y E3 entre 14,7 y 15,9 s, con estaciones simuladas |
| Piezas entregadas y recibidas (de 24) | Pendiente | Pendiente, depende del brazo |

## 6. Mejoras propuestas

1. Girar mejor. Arrancar con la escala de giro en 1,20 y probar el giroscopio o la odometría visual, que además da el punto de bono.
2. Reintentos. Bajar a 2 los reintentos automáticos de acople, como pide el reglamento.
3. Pit con brazo real. Medir el intercambio con el brazo 3 antes de culpar al carrito por los 15 s.
4. Brazo. Repetir las seis articulaciones, medir el agarre con cubo y ensayar E1 y E4 antes del intercambio.

## 7. Limitaciones

Casi todo lo del carrito sale de una sola tanda con estaciones simuladas. Del brazo hay mediciones de laboratorio, pero ningún pick & place ni intercambio reales. El reloj de la Jetson está desfasado y sus horas no se usan como evidencia. Falta firmar la predicción y completar este informe con la siguiente tanda.
