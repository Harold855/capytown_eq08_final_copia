"""Estima las escalas del carro (cd distancia, ca giro) como mediana de medido/comandado en una sesión de mediciones."""
import argparse
import csv
import json
from math import isfinite
from statistics import median


# filas: CSV con robot, sesion, tipo (recta_m|giro_deg), comandado y medido; devuelve cd y ca (mediana, n, mín, máx).
def estimar(filas, sesion):
    grupos = {"recta_m": [], "giro_deg": []}
    for fila in filas:
        if fila["robot"] != "1" or fila["sesion"] != sesion:
            continue
        tipo = fila["tipo"]
        if tipo not in grupos:
            raise ValueError(f"Tipo de medición desconocido: {tipo}")
        comando, real = float(fila["comandado"]), float(fila["medido"])
        if not (isfinite(comando) and isfinite(real)) or comando == 0 or real / comando <= 0:
            raise ValueError("Revisar la unidad, el signo y el desplazamiento medido")
        grupos[tipo].append(real / comando)
    if not all(grupos.values()):
        raise ValueError("La sesión requiere medidas de recta y giro")
    return {clave: {"mediana": median(grupos[tipo]), "n": len(grupos[tipo]),
                    "min": min(grupos[tipo]), "max": max(grupos[tipo])}
            for clave, tipo in (("cd", "recta_m"), ("ca", "giro_deg"))}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("csv")
    p.add_argument("--sesion", required=True)
    args = p.parse_args()
    with open(args.csv, encoding="utf-8-sig", newline="") as archivo:
        print(json.dumps(estimar(csv.DictReader(archivo), args.sesion), indent=2))
