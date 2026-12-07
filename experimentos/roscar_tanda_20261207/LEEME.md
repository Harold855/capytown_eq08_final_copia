# Tanda del ROSCar · 07/12/2026 · datos leídos del terminal

Resumen calculado a mano desde el terminal del carro (evidencia `tanda_20260717_222835`, la fecha del Pi está mal). Los tiempos exactos están en `vueltas.csv` y `pits.csv` de esa carpeta, que no se han visto. Confirmar con ellos antes de entregar.

## Qué pasó

- Piloto nuevo (no corrige su posición, espera quieto hasta 90 s, luego falla), `escala_giro_inicial` 1,00, estaciones E1 a E4 simuladas por `pista_local.py` (el brazo real no estuvo conectado).
- La tanda llegó a **FIN: vueltas completas**, con 16 intercambios (4 por vuelta).
- Duración, de «ESPERA → CUENTA» a «FIN»: 1 019,7 s, es decir unos 17 min. El reglamento da 12 min como máximo para las cuatro vueltas. [Seguro, contado de las marcas del terminal]
- Órdenes desde el tablero en esa tanda: Iniciar, Reset en E4 y Reset en E2 (2 intervenciones web). En una tanda anterior ese mismo día hubo un E-stop.
- En 14 de las 16 paradas el carro llegó fuera de tolerancia (de 5 a 26 cm y hasta 20°, según la primera medición) y esperó con el aviso «acerque el carro a mano». Solo E1 de la vuelta 1 y E3 de la vuelta 3 entraron a la primera. Una parada (E2 de la vuelta 3) llegó a FALLA tras 90 s y se reanudó con Reset.
- Si cada empujón a mano cuenta como intervención física del reglamento, la autonomía sería 0. Lo decide el docente y hay que declararlo. [Probable]

## Duración de los intercambios (simulados, de «INTERCAMBIO» a «SALIENDO»)

| Estación | Tiempo |
|---|---|
| E1 | 7,1 a 7,9 s |
| E2 | 13,9 a 15,0 s |
| E3 | 13,9 a 15,0 s |
| E4 | 6,7 a 7,0 s |

E2 y E3 pasan de 10 s con tiempos de ejemplo de la estrategia, sin brazo real.

## Para el informe

La nota de «Tanda» puede perderse por pasar de 12 min, y «Autonomía» depende de cómo se cuenten los empujones a mano. Mejorar la llegada a cada parada vale más que cualquier otro ajuste.
