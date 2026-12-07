"""Banco sintético: reloj virtual, brazo falso y un circuito completo de 4 vueltas para probar sin hardware (datos no reales)."""
import argparse
from dataclasses import asdict
import json
import sys  # salida de errores
from math import cos, radians, sin
from pathlib import Path

from app_equipo.estrategia import EstrategiaDeCambio
from app_equipo.geometria import Mesa, PoseDock, Punto, angulo, rotar
from roscar.nucleo.carrera import Carrera  # lógica de carrera del código alternativo roscar/
from roscar.nucleo.navegacion import Escalas, Marco  # Escalas cd/ca y marcos de los docks
from roscar.nucleo.tipos import Lectura, Respuesta
from roscar.registro import RegistroTanda  # CSV y tablero de la tanda


# Reloj virtual: avanza solo con paso(); se llama como una función.
class Reloj:
    def __init__(self):
        self.t = 0.

    def __call__(self):
        return self.t

    # Avanza el reloj y devuelve la hora.
    def paso(self, segundos):
        self.t += segundos
        return self.t


# Brazo falso: cada operación tarda `segundos_por_paso` de reloj virtual y siempre confirma.
class BrazoBanco:
    def __init__(self, reloj, segundos_por_paso):
        self.reloj, self.duracion = reloj, segundos_por_paso
        self.acciones = []

    # Caja de trabajo del banco (±30 cm, z entre -12 y 20 cm).
    def validar_recorrido(self, puntos):
        return all(abs(p.x) <= 0.3 and abs(p.y) <= 0.3 and -0.12 <= p.z <= 0.2 for p in puntos)

    def mover(self, punto):
        self.acciones.append(("mover", punto))
        self.reloj.paso(self.duracion)
        return True

    def abrir(self):
        self.acciones.append(("abrir",))
        self.reloj.paso(self.duracion)
        return True

    def cerrar(self):
        self.acciones.append(("cerrar",))
        self.reloj.paso(self.duracion)
        return True


# Mesa de ejemplo con 4+4 ranuras; NO son medidas reales.
def mesa_ficticia():
    return Mesa(Punto(.10, 0, 0, 0), Punto(0, -.08, -.04, 0), Punto(0, 0, .12, 0), .12,
                tuple(Punto(i*.03, .12, 0, 0) for i in range(4)),
                tuple(Punto(i*.03, -.12, 0, 0) for i in range(4)))


# 4 estaciones + carro simulado con escalas reales distintas de las estimadas (cd_real, ca_real).
class Circuito:
    def __init__(self, cd_real=1.03, ca_real=1.02, paso_brazo=.2):
        self.reloj = Reloj()
        self.docks = {1: Marco(0, 0, -90), 2: Marco(1, 0, 0),
                      3: Marco(1, 1, 90), 4: Marco(0, 1, 180)}
        self.real = self.docks[1]
        self.cd_real, self.ca_real = cd_real, ca_real
        self.estaciones = {n: EstrategiaDeCambio(n, mesa_ficticia(),
                          BrazoBanco(self.reloj, paso_brazo), 0, 50, self.reloj) for n in self.docks}
        self.solicitudes = []
        self.pendiente = None
        self.habilitado = True
        self.frenado = True
        self.equipo_prueba = 99

    def carrera(self, **opciones):
        return Carrera(self, self.equipo_prueba, self.docks, Escalas(1, 1, .4, .08),
                       .85, .5, .25, 35, 120, self.reloj, esperar=self.reloj.paso, **opciones)

    def autorizado(self):
        return self.habilitado

    def estado_estacion(self, estacion):
        return "ESPERANDO"

    def detener(self):
        self.frenado = True
        self.pendiente = None

    def confirmar_freno(self):
        self.detener()
        return self.reloj.paso(.01)

    def leer_tag(self, estacion, posterior_a):
        dock = self.docks[estacion]
        dx, dy = rotar(self.real.x - dock.x, self.real.y - dock.y, -dock.rumbo)
        return Lectura(estacion, self.reloj.paso(.06), PoseDock(dx, dy, angulo(self.real.rumbo - dock.rumbo)))

    def desplazar(self, giro, distancia, salida=0.):
        a = angulo(self.real.rumbo + giro * self.ca_real)
        d = distancia * self.cd_real
        self.real = Marco(self.real.x + d*cos(radians(a)), self.real.y + d*sin(radians(a)),
                          angulo(a + salida * self.ca_real))
        self.reloj.paso((abs(giro) + abs(salida)) / 60 + abs(distancia) / .12)

    def ajustar(self, orden):
        self.desplazar(orden.giro_inicial_deg, orden.recta_m, orden.giro_final_deg)

    def intercambiar(self, estacion, pose, trae):
        self.solicitudes.append(estacion)
        resultado = self.estaciones[estacion].cambiar(pose, trae)
        return Respuesta(estacion, self.equipo_prueba, self.reloj.paso(.08),
                         resultado.ok, resultado.pieza_dejo)

    def reset_confirmado(self, pose_mapa):
        self.reloj.paso(.03)
        return True

    def iniciar_tramo(self, tramo):
        self.frenado, self.pendiente = False, tramo
        return self.reloj.paso(.04)

    def esperar_llegada_y_frenar(self, estacion):
        self.desplazar(self.pendiente.giro_deg, self.pendiente.distancia_m)
        return self.confirmar_freno()


# CLI: --vueltas, --json, --registro; resumen 16 pits / 10 s.
def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--vueltas", type=int, choices=range(1, 5), default=4)
    p.add_argument("--json", action="store_true", help="Mostrar una fila por pit con sus mediciones")
    p.add_argument("--registro", type=Path, help="Carpeta nueva para los eventos, el CSV y el tablero")
    args = p.parse_args()
    circuito = Circuito()
    registro = RegistroTanda(args.registro, "banco") if args.registro else None
    carrera = circuito.carrera(registro=registro)
    pits = carrera.ejecutar(args.vueltas)
    if args.json:
        for pit in pits:
            print(json.dumps(pit, default=asdict))
    print(f"Banco sintetico: {len(carrera.cierres)} vueltas, "
          f"{sum(p['completo'] for p in pits)}/{len(pits)} pits completos, "
          f"{sum(p['en_10s'] for p in pits)} dentro de 10 s, "
          f"correcciones: {sum(p['correcciones'] for p in pits)}, "
          f"reintentos: {sum(p['reintentos'] for p in pits)}.",
          file=sys.stderr if args.json else sys.stdout)


if __name__ == "__main__":
    main()
