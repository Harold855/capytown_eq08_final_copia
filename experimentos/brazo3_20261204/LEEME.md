# Brazo 3 · 04/12/2026 · datos de la sesión con la consola

Brazo 3 (Jetson 172.32.1.7, DOMAIN_ID 72). La columna `hora` de los CSV sale del reloj de la Jetson, que está mal (marca ~21:00; la sesión fue hacia las 18:00): solo sirve para ordenar los pasos. Todo es del brazo 3, no del brazo del 03/12.

- `errores_llegada_consola.csv`: 22 pasos articulares ordenados desde la consola (copiados del registro de la sesión; el original está en la Jetson, `experimentos/consola_brazo3/registro_*.jsonl`). **No es J06**: son 1–4 datos por celda, sin repeticiones controladas. Sirven para orden de magnitud, no para fijar una tolerancia.
- Pinza (de la consola, velocidad 10): orden 20 → lectura 22 en 1,00 s; orden 100 → lectura 97 en 1,00 s. Con la pinza abierta la lectura es 97–98.
- Reposo leído por `diagnostico`: ángulos [0,52; −0,43; 0,26; −1,75; 0,43; −43,94], pose [52,7; −63,7; 409,1; −92,7; −43,9; −87,2], lecturas de ~37 ms, 0/20 fallos.
- Los J06 de las seis articulaciones **no se completaron** (ver `bitacora/estado_20261204.md`).
