# Informe final · GranPrix Delivery Semiautónomo

Equipo 4 · Robótica – CapyTown · ROSCar (Yahboom MicroROS-Pi5) y JetCobot myCobot 280

## 1. Resumen

Un carrito autónomo recorre un cuadrado de 2 m, se detiene en cuatro estaciones y, en dos de ellas, un brazo cambia la pieza que lleva, todo dentro de 10 s. El carrito completó dos tandas reales con AprilTags, el 04 y el 07/12, y las cuatro vueltas del 07/12 fueron válidas, aunque en más de 12 minutos y con ajustes a mano. El brazo lleva un cubo desde una posición fija hasta el techo del carro, pero **solo se probó la estación 1 y sin el carro conectado**. Este informe usa solo datos medidos y lo no probado queda en blanco.

## 2. Tandas reales del carrito

### Solo ROSCar con AprilTags

| Concepto | 04/12 | 07/12 |
|---|---|---|
| Vueltas completadas | 1 de 4 | **4 de 4** (16 paradas) |
| Tiempo | 11 min 12,9 s | **16 min 57 s**, el límite es 12. Mejor vuelta 3 min 2 s |
| Intervenciones | 6 | **2** resets desde el tablero. Además, 14 de las 16 paradas se ajustaron a mano |
| Pit de E2 y E3 | 14,7 a 15,9 s | 13,8 a 15,0 s, estaciones simuladas |
| Pits dentro de 10 s | Sin dato | **1 de 16**, por la espera del ajuste a mano |
| Error al llegar | 12 a 21° | Hasta 26 cm y 20° al frenar. Registrado tras el ajuste, hasta 3,8 cm y 5,9° |
| Escala de giro | Subió de 0,98 a 1,21 | De 1,00 a 1,19, sin estabilizarse. La de distancia sí se estabilizó |

El piloto del 07/12 no corrige su posición, por eso el error antes y después quedó igual.

### ROSCar con AprilTags y JetCobots

| Concepto | Resultado |
|---|---|
| Vueltas completadas | |
| Tiempo | |
| Intervenciones | |
| Pit de E1 con el brazo real | |
| Pits dentro de 10 s | |
| Piezas entregadas y recibidas | |

## 3. Qué falló y por qué

| Qué se vio | Causa | Qué lo corrige |
|---|---|---|
| Llegaba torcido a casi todas las estaciones | El giro de arranque (0,98) estaba lejos del real (cerca de 1,2) y el carro lo fue aprendiendo en plena tanda | Probar la escala de giro entre 1,00 y 1,15 (1,30 giraba de menos y 0,87 de más) |
| Fuera de tolerancia en 14 de 16 paradas el 07/12 | Sin corrección propia, el error del tramo llega entero a la parada | Mejorar el giro o permitir una corrección corta al llegar |
| Giros débiles y cámara que se corta | Batería por debajo de 7 V | Empezar cada tanda con 8,2 V o más |


## 4. Brazo JetCobot

| Concepto | Resultado |
|---|---|
| Cubo llevado de una posición fija al techo del carro | **3 de 3 ciclos seguidos** con la configuración final. En toda la sesión hubo 14 ciclos correctos y 5 abortados por pinza vacía, todos mientras se reenseñaba el agarre |
| Tiempo dentro del pit (agarrar, soltar y subir) | **7,8 a 8,0 s** sin contar el carro. El ciclo completo con retorno a reposo dura de 12,0 a 12,8 s |

| Tarea | Estado |
|---|---|
| Enlace con el carrito por MQTT | Escrito y probado solo en local |
| Intercambio en E2 y E3 | |
| Pit completo de 10 s con carro y brazo | |

### Fallas del pick & place

| Qué se vio | Causa | Qué lo corrige |
|---|---|---|
| La pinza cerraba vacía (5 de 19 ciclos) | Agarre mal enseñado y pinza no del todo abierta | Reenseñar y abrir la pinza por completo al bajar |
| El agarre no se detectaba | Con cierre a 20 la pinza lee 21 vacía y 22 con cubo | Cierre a 5, que lee 6 y 19 |
| Ciclos de 42 y 51 s y cables enredados | Tránsito con J6 en 153° y giro de muñeca de 174° | Reenseñar con J6 en −68° y J6 fijo |
| El brazo empujaba el cubo | Bajaba directo desde la aproximación | Pose intermedia alta |
| Lectura incompleta tras cada orden | Lectura vacía justo al mover | Reintentar hasta 5 lecturas, sin comprobar en el brazo |
| Brazo y carro sin verse | Redes distintas, ping perdido al 100 % | Ambos en la red del laboratorio |

## 5. Predicción y resultado

| Concepto | Predicción | Solo ROSCar | ROSCar y JetCobots |
|---|---|---|---|
| Reintentos totales (4 vueltas) | | 0 y 2 resets | |
| Tiempo de las 4 vueltas | | 16 min 57 s | |
| Pits dentro de 10 s (de 16) | | 1 de 16 | |
| Piezas entregadas y recibidas (de 24) | | | |

## 6. Mejoras propuestas

1. Girar mejor. Probar la escala de giro en 1,00 y 1,15 y la odometría visual, que da el punto de bono.
2. Corrección al llegar. Permitir una corrección corta dentro de los 2 reintentos del reglamento.
3. Brazo. Probar el enlace con el carro real y medir el pit completo (el brazo usa unos 8 s de los 10), luego E2 y E3.

## 7. Limitaciones

Las dos tandas del carrito usaron estaciones simuladas. Del brazo solo se probó la estación 1, sin carro. Los relojes del carro y de la Jetson están desfasados. No se firmó predicción.
