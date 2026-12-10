"""Poses enseñadas de una estación: carga, valida y dice qué falta. No mueve nada."""
import json
from pathlib import Path

# Qué recibe y qué entrega cada estación (E1 carga A, E2 cambia A por B, E3 cambia B por C, E4 descarga C).
ROLES = {
    1: {"recibe": None, "entrega": "A"},
    2: {"recibe": "A", "entrega": "B"},
    3: {"recibe": "B", "entrega": "C"},
    4: {"recibe": "C", "entrega": None},
}
RANURAS = 4  # una por vuelta
# Límites de articulación del myCobot 280 (grados) y margen que se exige al enseñar.
LIMITES = [(-168, 168), (-135, 135), (-150, 150), (-145, 145), (-165, 165), (-180, 180)]
MARGEN_DEG = 3.0


def angulos_validos(a):
    """Seis números dentro de los límites con margen."""
    if not isinstance(a, (list, tuple)) or len(a) != 6:
        return False
    try:
        return all(lo + MARGEN_DEG <= float(v) <= hi - MARGEN_DEG for v, (lo, hi) in zip(a, LIMITES))
    except (TypeError, ValueError):
        return False


def _lugares(datos, estacion):
    """Pares (nombre, lugar) que el rol necesita: la cuna y las 4 ranuras de lo que recibe o entrega."""
    rol = ROLES[estacion]
    lug = [("cuna", datos.get("cuna"))]
    if rol["entrega"]:
        lug += [(f"almacen{i + 1}", (datos.get("almacen") or [None] * RANURAS)[i] if i < len(datos.get("almacen") or []) else None)
                for i in range(RANURAS)]
    if rol["recibe"]:
        lug += [(f"recepcion{i + 1}", (datos.get("recepcion") or [None] * RANURAS)[i] if i < len(datos.get("recepcion") or []) else None)
                for i in range(RANURAS)]
    return lug


def faltantes(datos, estacion):
    """Lista de poses que faltan o son inválidas. Vacía si la estación se puede arrancar."""
    f = []
    if not angulos_validos(datos.get("reposo")):
        f.append("reposo")
    for nombre in ("transito", "espera"):  # opcionales: si están, deben ser válidas
        if datos.get(nombre) is not None and not angulos_validos(datos[nombre]):
            f.append(nombre)
    for nombre, lugar in _lugares(datos, estacion):
        for clave in ("sobre", "pose"):
            if not isinstance(lugar, dict) or not angulos_validos(lugar.get(clave)):
                f.append(f"{nombre}.{clave}")
    p = datos.get("pinza") or {}
    for k in ("abrir", "cerrar", "vacia", "con_pieza", "tol"):
        if p.get(k) is None:
            f.append(f"pinza.{k}")
    return f


def cargar(ruta, estacion):
    """Lee el JSON de poses. Lanza ValueError si el archivo no es de esa estación o faltan poses."""
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    if int(datos.get("estacion", estacion)) != estacion:
        raise ValueError(f"{ruta} es de la estación {datos.get('estacion')}, no de la {estacion}")
    f = faltantes(datos, estacion)
    if f:
        raise ValueError("Faltan o son inválidas estas poses: " + ", ".join(f))
    return datos


def plantilla(estacion):
    """JSON vacío con todas las poses de la estación en null."""
    rol = ROLES[estacion]
    vacia = {"sobre": None, "pose": None}
    d = {
        "_aviso": "Poses enseñadas con el brazo. null = pendiente. Ángulos en grados. 'sobre' queda unos 4 a 5 cm sobre 'pose'.",
        "estacion": estacion, "vel": 30, "vel_fino": 15, "vel_pinza": 50, "t_suelta": 0.5,
        "pinza": {"abrir": 100, "cerrar": 5, "vacia": None, "con_pieza": None, "tol": None},
        "reposo": None, "transito": None, "espera": None,
        "cuna": dict(vacia),
    }
    if rol["entrega"]:
        d["almacen"] = [dict(vacia) for _ in range(RANURAS)]
    if rol["recibe"]:
        d["recepcion"] = [dict(vacia) for _ in range(RANURAS)]
    return d
