#!/usr/bin/env python3
"""Calcula el offset_cruz de una estación desde UNA medida: la lectura del tablero y una regla.

Con el carro en ESPERA (sin pulsar Iniciar) y viendo el tag, en cualquier posición:
  1. Anota «Último tag» del tablero: dx y dy en cm y dth en grados.
  2. Mide con la regla dónde queda el centro de la cruz visto desde el carro: adelante en cm
     (negativo si queda detrás), izquierda en cm (negativo si queda a la derecha) y grados que
     debe girar el carro para alinearse con la cruz.

    python3 calcular_offset_cruz.py --estacion 1 --tag 4.5 -5.5 11.3 --regla 12 -3 0

Imprime los tres números de esa estación y la línea completa para el YAML (con decimales).
Fórmula: offset = R ∘ X, con R la pose del carro en el marco del tag (la lectura) y X la cruz
vista desde el carro (la regla). Es la que usa Piloto._marco_tag.
"""
import argparse
import math


def componer(a, b):
    """Pose b expresada en el marco de a. Poses (x, y, th en radianes)."""
    x, y, th = a
    return (x + math.cos(th) * b[0] - math.sin(th) * b[1],
            y + math.sin(th) * b[0] + math.cos(th) * b[1],
            th + b[2])


def offset_cruz(tag, regla):
    """tag y regla: (adelante o dx cm, izquierda o dy cm, grados). Devuelve [cm, cm, grados]."""
    r = (tag[0] / 100, tag[1] / 100, math.radians(tag[2]))
    x = (regla[0] / 100, regla[1] / 100, math.radians(regla[2]))
    ox, oy, oth = componer(r, x)
    deg = math.degrees(math.atan2(math.sin(oth), math.cos(oth)))
    return [round(ox * 100, 1), round(oy * 100, 1), round(deg, 1)]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--estacion", type=int, choices=(1, 2, 3, 4), required=True)
    ap.add_argument("--tag", type=float, nargs=3, required=True, metavar=("DX_CM", "DY_CM", "DTH_DEG"))
    ap.add_argument("--regla", type=float, nargs=3, required=True, metavar=("ADELANTE_CM", "IZQUIERDA_CM", "GRADOS"))
    a = ap.parse_args(argv)
    o = offset_cruz(a.tag, a.regla)
    print(f"E{a.estacion}: offset_cruz = {o}")
    lista = [0.0] * 12
    lista[3 * (a.estacion - 1):3 * a.estacion] = [float(v) for v in o]
    print("offset_cruz: [" + ", ".join(f"{v:.1f}" for v in lista) + "]   # las otras estaciones en 0.0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
