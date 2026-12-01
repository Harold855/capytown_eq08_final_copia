"""Declara una intervención en la carpeta de una tanda en curso (intervenciones.csv)."""
import argparse
import csv
from pathlib import Path
from time import time

from roscar.registro import INTERVENCIONES, ORIGENES_INTERVENCION

TIPOS = ("fisica", "web", "teleoperacion", "software")


def declarar(carpeta, tipo, origen, descripcion, ts=None):
    if tipo not in TIPOS or origen not in ORIGENES_INTERVENCION or not descripcion.strip():
        raise ValueError(f"tipo en {TIPOS}, origen en {ORIGENES_INTERVENCION} y una descripción")
    ruta = Path(carpeta) / "intervenciones.csv"
    if not ruta.is_file():
        raise FileNotFoundError(f"No existe {ruta}: indicar la carpeta de la tanda")
    with ruta.open("a", encoding="utf-8", newline="") as archivo:
        csv.DictWriter(archivo, fieldnames=INTERVENCIONES).writerow(
            dict(ts=time() if ts is None else ts, tipo=tipo, origen=origen, descripcion=descripcion))


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("carpeta", type=Path)
    p.add_argument("tipo", choices=TIPOS)
    p.add_argument("descripcion")
    p.add_argument("--origen", choices=ORIGENES_INTERVENCION, default="web")
    a = p.parse_args(argv)
    try:
        declarar(a.carpeta, a.tipo, a.origen, a.descripcion)
    except (ValueError, FileNotFoundError) as error:
        p.error(str(error))
    print("intervención declarada. Declárala también en el tablero del curso.")


if __name__ == "__main__":
    main()
