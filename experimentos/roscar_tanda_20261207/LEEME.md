# Tanda del ROSCar · 07/12/2026 · evidencia `tanda_20260717_222835`

`vueltas.csv`, `pits.csv` e `intervenciones.csv` son los de esa carpeta, tal como salieron del carro. Las fechas internas están mal (el reloj del Pi marca julio), solo sirven para ordenar.

## Lo que dicen los CSV

- 4 vueltas, las cuatro `valida = True`. Tiempos 268,33 / 306,38 / 259,95 / 182,00 s. **Suma 1 016,7 s = 16 min 57 s**, el límite es 12 min. Mejor vuelta 3 min 2 s.
- Intervenciones registradas: 2, las dos resets web (E4 y E2).
- Pit de menos de 10 s: **1 de 16** (`tiempo_pit` de 8,8 a 94,8 s, mediana 23 s). El pit incluye la espera mientras alguien acerca el carro a mano.
- `error_antes` y `error_despues` son **idénticos en las 16 paradas**: el piloto ya no corrige, así que el error de después es el mismo que el medido para aceptar la parada. Ese valor es de 0,6 a 3,8 cm y hasta 5,9°, y no es el error con el que el carro llegó al frenar (hasta 26 cm y 20° según el log). El criterio de la rúbrica de que el error baje en al menos el 70 % de las paradas no se cumple.
- `t_cambio` simulado por estación: E1 7,09–7,82 s, E2 13,93–14,97 s, E3 13,82–14,93 s, E4 6,63–7,01 s.
- Escalas: `cd` 0,95 a 0,963 (cambios finales de 0,3, 0,0, 0,6 y 0,2 %, se estabiliza). `ca` 1,00 a 1,19 (cambios finales de 2,2, 0,3, 2,2 y 0,2 %, sigue creciendo).
- Pose de cada solicitud aceptada (de la estación simulada): `dx` de −2,6 a +3,7 cm, `dy` de −2,5 a +3,2 cm, `dth` de +1,0 a +5,9°, media +3,9°. Los 16 `dth` son positivos, lo que apunta a un sesgo sistemático.

## Qué pasó

- Piloto nuevo (no corrige su posición, espera quieto hasta 90 s, luego falla), `escala_giro_inicial` 1,00, estaciones E1 a E4 simuladas por `pista_local.py` (el brazo real no estuvo conectado).
- La tanda llegó a **FIN: vueltas completas**, con 16 intercambios (4 por vuelta).
- Órdenes desde el tablero en esa tanda: Iniciar, Reset en E4 y Reset en E2 (2 intervenciones web). En una tanda anterior ese mismo día hubo un E-stop.
- En 14 de las 16 paradas el carro llegó fuera de tolerancia (de 5 a 26 cm y hasta 20°, según la primera medición) y esperó con el aviso «acerque el carro a mano». Solo E1 de la vuelta 1 y E3 de la vuelta 3 entraron a la primera. Una parada (E2 de la vuelta 3) llegó a FALLA tras 90 s y se reanudó con Reset.
- Si cada empujón a mano cuenta como intervención física del reglamento, la autonomía sería 0. Lo decide el docente y hay que declararlo. [Probable]

## Duración de los intercambios según el terminal (de «INTERCAMBIO» a «SALIENDO»)

| Estación | Tiempo |
|---|---|
| E1 | 7,1 a 7,9 s |
| E2 | 13,9 a 15,0 s |
| E3 | 13,9 a 15,0 s |
| E4 | 6,7 a 7,0 s |

E2 y E3 pasan de 10 s con tiempos de ejemplo de la estrategia, sin brazo real.

## Para el informe

La nota de «Tanda» puede perderse por pasar de 12 min, y «Autonomía» depende de cómo se cuenten los empujones a mano. Mejorar la llegada a cada parada vale más que cualquier otro ajuste.
