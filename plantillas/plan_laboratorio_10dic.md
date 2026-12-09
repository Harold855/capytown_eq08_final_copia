# Plan para el laboratorio del 10/12 (6 horas antes de la presentación)

Basado en los CSV de la tanda del 07/12 (`experimentos/roscar_tanda_20261207/`) y en el log del brazo (`experimentos/teach_replay_20261207/evidencia_20261207/`).

## Lo que hay que decidir antes de entrar

1. **¿El carro vuelve a corregir su posición?** Hoy espera quieto y alguien lo acerca a mano. Resultado el 07/12: 1 pit de 16 dentro de 10 s, error antes igual a error después en 16 de 16 (el criterio de mejora del 70 % de la rúbrica no se cumple) y 14 paradas ajustadas a mano. Es una decisión del equipo del ROSCar, con estos números a la vista.
2. **Tiempo de tanda.** 4 vueltas sumaron 16 min 57 s y el límite es 12. Incluso la mejor vuelta (3:02) por cuatro da 12:08. Hace falta bajar a menos de 3:00 por vuelta, y la mayor parte del tiempo perdido es espera en las paradas.
3. **Sesgo de giro.** Los 16 `dth` registrados fueron positivos (media +3,9°, de +1,0 a +5,9°). Revisar `rumbo_ref` y la posición de la cámara antes de seguir ajustando escalas.
4. **Cómo conectar el carro a la red del laboratorio** sin la clave: que el docente lo conecte, o un cable al puerto de red. Borrar el perfil `lab` del carro (`sudo nmcli con delete lab`).
5. **Relojes.** El Pi y la Jetson marcan fechas equivocadas (julio y octubre). Ponerlos en hora antes de grabar evidencia.
6. **Batería del carro** por encima de 8,2 V al empezar (el 07/12 estaba en 6,8 V).

## Cronograma

| Hora | Qué | Criterio |
|---|---|---|
| 0:00 a 0:30 | Relojes, red, `pista_local --reales 1`, una sola copia, batería | Brazo y carro se hacen `ping`, E1 en ESPERANDO |
| 0:30 a 1:30 | **Brazo con el carro parado y desplazado.** `enviar_solicitud.py` con `dx` y `dy` de ±2 y ±3,5 cm y `dth` de ±5°, que son los valores que llegó a tener el carro | Cuántos de 9 a 12 casos dejan el cubo sobre el techo |
| 1:30 a 2:30 | E1 real con el carro llegando por sí solo, 5 repeticiones | `ok` y `t_cambio` del brazo, cubo en el techo |
| 2:30 a 4:00 | Tanda completa con E1 real y E2 a E4 simuladas, cubo repuesto en cada vuelta | Cinco CSV, video por vuelta, bag |
| 4:00 a 5:30 | Segunda tanda o correcciones | Mejor de las dos |
| 5:30 a 6:00 | Congelar, `validar_evidencia.py`, zip, informe con números de los CSV | |

## Reglas

- Declarar con el botón Física cada vez que alguien toque el carro, y declarar la reposición del cubo.
- No arrancar el brazo real sin la estación `--sin-brazo` probada antes. Empezar con el brazo en reposo y la mano en el paro.
- No sacar contraseñas de ningún equipo ni probar logins en máquinas ajenas.
- Los intercambios de E2 y E3 siguen siendo simulados (13,8 a 15,0 s). Con el brazo real solo E1 está probada.
