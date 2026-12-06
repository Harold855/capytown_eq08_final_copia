# Informe de predicción vs resultado · Equipo 4 (máx. 2 páginas)

> Plantilla según el contexto de trabajo (secciones 7 y 10 del HTML oficial); confirmar con el HTML y el docente qué se exige.
> Entregar junto con la evidencia (CSV, ledger, rosbag, videos) y `plantillas/prediccion.json` (solo valores esperados, firmado y congelado) con `plantillas/resultado_real.json` (lo medido). La predicción se firma
> **antes** de la tanda; el resultado real se rellena **después**. Dato ausente: `pendiente:<motivo>`, nunca 0.

**Equipo:** Equipo 4 · **ROSCar:** 1 · **Fecha de la tanda:** … · **Versión del código (hash/ZIP):** … · **Semilla:** …

## 1. Predicción (firmada antes de la tanda)
| Concepto | Valor predicho | Cómo se obtuvo |
|---|---|---|
| Reintentos totales (4 vueltas, 16 pits) | … | Simulador con parámetros medidos |
| Tiempo por vuelta (s) | V1 … V2 … V3 … V4 … | Idem |
| Tiempo de intercambio usado (s) | E1 … E2 … E3 … E4 … representativo … | Medido en laboratorio; si el simulador solo admite un valor, ponderación de los cuatro roles (no representa cada parada) |

Parámetros del ROSCar usados (medidos, no estimados): cd …, ca …, dispersión distancia/giro …, ruido AprilTag …, velocidad …, α … .
Estrategias comparadas: sin pit · pit con reset · pit con recalibración → elegida: … porque …

Firmas: … (nombre, fecha, hora)

## 2. Resultado real
| Concepto | Predicho | Real | Diferencia |
|---|---|---|---|
| Reintentos totales | … | … | … |
| Tiempo por vuelta (s) | … | … | … |
| Pits dentro de 10 s (de 16) | … | … | … |
| Manipulaciones correctas (de 24) | … | … | … |

## 3. Causa raíz de cada intervención o reintento
| Vuelta/estación | Qué ocurrió | Causa raíz | Evidencia (archivo, video, marca de tiempo) |
|---|---|---|---|
| … | … | … | … |

## 4. Error antes y después del pit
Error de acople (dx, dy, dθ) antes y después de cada pit, por estación: tabla o gráfica de `pit.csv`. Comentario sobre sesgos y dispersión.

## 5. Evolución de las escalas
Escalas cd y ca estimadas a lo largo de la tanda y valor inicial frente a final. Comentario.

## 6. Propuesta de mejora
Una o dos mejoras concretas con el dato que las justifica y el efecto esperado en tiempo o reintentos.

## Anexo (si cabe): limitaciones
Qué no se midió o no se pudo validar físicamente, y qué se ejecutó solo en simulación.
