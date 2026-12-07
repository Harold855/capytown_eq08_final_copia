"""Pasa poses enseñadas con el brazo (ensenar_poses o consola) a configuracion/mesas.json; no mueve el brazo."""
import argparse
import json
from pathlib import Path

from app_equipo.geometria import Punto  # pose del TCP en metros y grados
from .editor_mesas import asignar, cuna_relativa, desde_brazo, guardar, nombres, obtener  # mismas reglas que introducir

# nombre en la plantilla de enseñanza para la cuna (TCP en la base con el carro en la cruz nominal)
CUNA = "cuna_con_carro_en_cruz"


# Nombres de pose que se enseñan en una estación (dock_en_base se mide aparte; la cuna se enseña como TCP).
def nombres_ensenar(estacion):
    return [CUNA if n == "cuna_en_carro" else n for n in nombres(estacion) if n != "dock_en_base"]


# Plantilla vacía con el formato de ensenar_poses y de la consola.
def plantilla(estacion):
    return {"_aviso": f"Poses de E{estacion} para enseñar con el brazo. null = pendiente. Pinza abierta al guardar.",
            "poses": {n: {"angulos_deg": None, "coords": None} for n in nombres_ensenar(estacion)}}


# Copia a mesas.json las poses ya enseñadas. Devuelve (copiadas, omitidas con motivo).
def importar(datos_mesas, estacion, poses, dock_nominal=False):
    copiadas, omitidas = [], []
    for nombre, p in poses.get("poses", {}).items():
        coords = p.get("coords")
        if not coords:
            omitidas.append((nombre, "sin enseñar"))
            continue
        punto = desde_brazo(coords)  # mm y grados -> Punto
        if nombre == CUNA:
            if not dock_nominal:
                omitidas.append((nombre, "falta --dock-nominal (carro en la cruz, sin desviación)"))
                continue
            dock = obtener(datos_mesas, estacion, "dock_en_base")
            if dock is None:
                omitidas.append((nombre, "falta dock_en_base (medirlo antes)"))
                continue
            punto, nombre = cuna_relativa(Punto.desde_lista(dock), punto), "cuna_en_carro"
        asignar(datos_mesas, estacion, nombre, punto)
        copiadas.append(nombre)
    return copiadas, omitidas


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="orden", required=True)
    pl = sub.add_parser("plantilla", help="escribe la plantilla de poses a enseñar")
    pl.add_argument("estacion", type=int, choices=range(1, 5))
    pl.add_argument("salida", type=Path)
    im = sub.add_parser("importar", help="copia las poses enseñadas a mesas.json")
    im.add_argument("estacion", type=int, choices=range(1, 5))
    im.add_argument("poses", type=Path)
    im.add_argument("--mesas", type=Path, default=Path("configuracion/mesas.json"))
    im.add_argument("--dock-nominal", action="store_true", help="la cuna se enseñó con el carro en la cruz y sin desviación")
    a = ap.parse_args(argv)
    if a.orden == "plantilla":
        if a.salida.exists():
            ap.error(f"{a.salida} ya existe; no se sobrescribe")
        a.salida.write_text(json.dumps(plantilla(a.estacion), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print("plantilla escrita en", a.salida)
        return 0
    datos = json.loads(a.mesas.read_text(encoding="utf-8"))
    try:
        copiadas, omitidas = importar(datos, a.estacion, json.loads(a.poses.read_text(encoding="utf-8")), a.dock_nominal)
    except ValueError as error:
        ap.error(str(error))
    if copiadas:
        guardar(a.mesas, datos)
    print("copiadas:", ", ".join(copiadas) or "ninguna")
    for n, m in omitidas:
        print(f"omitida {n}: {m}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
