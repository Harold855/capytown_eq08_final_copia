"""Medir una foto o una ráfaga guardada con la calibración del ROSCar 1."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import cv2
from roscar.vision import CamaraDock


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("estacion", type=int, choices=range(1,5))
    p.add_argument("imagenes", type=Path, nargs="+")
    p.add_argument("--config", type=Path, default=Path("configuracion/vision.json"))
    args = p.parse_args()
    datos = json.loads(args.config.read_text(encoding="utf-8"))
    rafaga = datos.pop("rafaga", {})
    por_estacion = datos.pop("estaciones")[f"E{args.estacion}"]
    camara = CamaraDock(**(datos | por_estacion))
    def leer():
        for n, ruta in enumerate(args.imagenes, start=1):
            img = cv2.imread(str(ruta), cv2.IMREAD_GRAYSCALE)
            if img is None:
                p.error(f"No se pudo abrir {ruta}")
            yield n / 30, img
    if len(args.imagenes) == 1:
        pose = camara.medir(next(leer())[1])
    else:
        _, pose = camara.medir_rafaga(leer(), 0., **rafaga)
    print(json.dumps(asdict(pose)))


if __name__ == "__main__":
    main()
