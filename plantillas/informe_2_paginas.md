# Informe final · GranPrix Delivery Semiautónomo

Equipo 4 · Robótica – CapyTown · ROSCar (Yahboom MicroROS-Pi5) y JetCobot myCobot 280

## 1. Resumen

Un carrito autónomo recorre un cuadrado de 2 m, se detiene en cuatro estaciones y, en dos de ellas, un brazo cambia la pieza que lleva, todo dentro de 10 s. El carrito ya completó una tanda real con AprilTags el 04/12 y dejó claro qué corregir. El brazo ya lleva un cubo desde una posición fija hasta el techo del carro, pero **solo está probada la estación 1 y sin el carro conectado**. Este informe usa solo datos medidos y lo que falta aparece como pendiente.

## 2. Tanda real del carrito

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

## 3. Qué falló y por qué

| Qué se vio | Causa | Qué lo corrige |
|---|---|---|
| Llegaba torcido a casi todas las estaciones | El giro de arranque (0,98) estaba lejos del real (cerca de 1,2) y el carro lo fue aprendiendo en plena tanda | Arrancar con la escala de giro cerca de 1,15 (1,30 giraba de menos y 0,87 de más) |
| Corregía una y otra vez hacia el mismo lado | La cámara está girada 7,5° y el carro creía estar torcido | Compensar esos 7,5° en la configuración |
| No encontraba el marcador al llegar | Llegaba desalineado y el marcador salía del campo de la cámara (unos 52°) | Barrido más amplio y llegada mejor alineada |
| Vaivén a izquierda y derecha en la cruz | Una escala de giro mal puesta (se probó 0,87) | Volver a 0,98 o usar la aprendida |
| Conexión perdida y puerto ocupado | Quedaban programas viejos y dos copias del carro | Cerrar todo y relanzar en orden |
| Giros débiles y cámara que se corta | Batería por debajo de 7 V | Empezar cada tanda con 8,2 V o más |

El error de unos 15° no está explicado del todo. Puede venir del giro o de la deriva durante los 2 m de avance, y es lo principal que falta entender.

## 4. Brazo JetCobot

El pick & place se enseñó a mano, llevando el brazo a cada pose y guardando lo que lee, y luego se repite igual.

| Concepto | Resultado |
|---|---|
| Cubo llevado de una posición fija al techo del carro | **3 de 3 ciclos seguidos** con la configuración final. En toda la sesión hubo 14 ciclos correctos y 5 abortados por pinza vacía, todos mientras se reenseñaba el agarre |
| Tiempo dentro del pit (agarrar, soltar y subir) | **7,9 a 8,0 s**, sin contar el carro |
| Ciclo completo con retorno a reposo | 12,4 a 12,5 s |
| Pinza con cierre a 5 | Vacía lee 6 y con cubo lee 19, así que se detecta el agarre |
| Pinza con cierre a 20 | Vacía lee 21 y con cubo 22, no se distingue |
| Error al llegar a una posición (04/12) | De 0,06° a 1,91° en 22 movimientos de 10°. Los peores son J4 y J6 |
| Incidente | J6 dio una vuelta y enredó los cables. Se rearmó la cabeza y se reenseñó la pose de tránsito |

| Tarea | Estado |
|---|---|
| Pick & place de E1 con cubo | Hecho |
| Enlace con el carrito por MQTT | Escrito y probado solo en local, falta el carro real |
| Intercambio en E2 y E3 | Pendiente, nunca se probó |
| Pit completo de 10 s con carro y brazo | Pendiente, el brazo usa unos 8 s y la medición del carro suma varios más |

## 5. Predicción y resultado

| Concepto | Predicción | Real |
|---|---|---|
| Reintentos totales (4 vueltas) | Pendiente | Pendiente |
| Tiempo por vuelta | Pendiente | 1 vuelta válida en 11 min 12,9 s |
| Pits dentro de 10 s (de 16) | Pendiente | Carro en E2 y E3 entre 14,7 y 15,9 s con estaciones simuladas. Brazo en E1 entre 7,9 y 8,0 s sin carro |
| Piezas entregadas y recibidas (de 24) | Pendiente | Pendiente con el carro. El brazo hizo 3 de 3 en E1 sin carro |

## 6. Mejoras propuestas

1. Girar mejor. Probar la escala de giro en 1,00 y 1,15, y usar el giroscopio o la odometría visual, que además da el punto de bono.
2. Reintentos. Bajar a 2 los reintentos automáticos de acople, como pide el reglamento.
3. Pit con brazo real. Medir el pit completo con carro y brazo juntos, porque el brazo usa unos 8 s de los 10.
4. Brazo. Probar el enlace con el carro real, luego E2 y E3, y repetir la medición de articulaciones tras el desarme de la cabeza.

## 7. Limitaciones

Los datos del carrito salen de una sola tanda con estaciones simuladas. El 07/12 el carro cambió, ya no corrige su posición y espera quieto hasta 90 s antes de fallar, y todavía no hay una tanda limpia de cuatro vueltas. Del brazo solo se probó la estación 1, sin carro, con el cubo puesto a mano y a velocidad alta (60). El reloj de la Jetson está desfasado y sus horas no se usan como evidencia. Falta firmar la predicción.
