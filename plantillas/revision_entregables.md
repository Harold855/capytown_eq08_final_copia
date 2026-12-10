# Revisión del repositorio contra los entregables del reto (sección 10 del HTML)

Repositorio revisado: `Proyecto_Final_Robotica-main` (zip, sin `.git`). 63 archivos.

| Entregable del reto | Estado | Qué falta o qué hacer |
|---|---|---|
| Repositorio `capytown_eqNN_final`, fork de `granprix-esan`, con tag `v1.0-final` | No verificable | El zip no trae `.git`. Crear el tag y comprobar nombre y fork en GitHub. El README todavía dice `NN` |
| Carpetas `carrito/` y `estacion/` | Hecho | |
| `vendor/granprix` sin modificar | Falta | La carpeta no está. El README dice que es un submódulo, pero no hay `.gitmodules` |
| `deploy.sh` probado en las 4 Jetson | Parcial | El script existe, pero no hay prueba en ninguna Jetson. Despliega `supervisor_provisional`, con poses provisionales, y no el `estacion_brazo.py` probado. El reto pide que cada Jetson haga `git pull` del tag y lance el programa. El script empuja por `rsync` desde un PC |
| README con integrantes, IP del carrito, URL del tablero, sensores y odometría visual | Falta | Ver `plantillas/readme_declaraciones.md` |
| Predicción firmada | Falta | No hay archivo. El informe dice que no se firmó |
| Evidencia, sección 9 | Falta | Solo hay 3 CSV de la tanda del 04/12 (`tanda_20260717_201208`, 1 vuelta). El README cita `tanda_20260717_222835` pero esa carpeta no está. `validar_evidencia.py` da 4 faltantes (sensores.csv, mensajes.csv, lap01.mp4 y el bag) |
| `informe.pdf` de 2 páginas | Casi | `informe_1.pdf` tiene 2 páginas. Renombrarlo. Faltan la tabla de error antes y después del pit con la evolución de las escalas, y la causa raíz de cada intervención |
| Tablero web con los bloques de la sección 8 | Hecho (sin revisar en operación) | `web/tablero.html` está en el paquete |
| Pruebas | 13 de 67 fallan | Con el piloto entregado, las de simulación terminan en FALLA, porque el carro no corrige. Las de visión fallan con OpenCV 5.1. El README dice 47 pruebas en verde |

## Lo que la rama aporta

- Los 3 CSV de la tanda de 4 vueltas: `experimentos/roscar_tanda_20261207/` (`vueltas.csv`, `pits.csv`, `intervenciones.csv`). Copiarlos como `evidencia/tanda_20260717_222835/`.
- Log del brazo y script con la apertura de pinza antes de bajar: `experimentos/teach_replay_20261207/evidencia_20261207/`.
- Informe editable en `.md` y `.docx`: `plantillas/informe_2_paginas.*`.
- `plantillas/readme_declaraciones.md`, `plantillas/hoja_estacion.md`, `plantillas/plan_laboratorio_10dic.md` y `plantillas/preparacion_defensa.md`.

## Lo que ninguna rama puede aportar

Los videos por vuelta, el bag, `sensores.csv` y `mensajes.csv` de la tanda de 4 vueltas están en el Pi (`/root/granprix_evidencia/tanda_20260717_222835`). Hay que copiarlos desde ahí y subirlos a la plataforma del curso si no caben en el repositorio.
