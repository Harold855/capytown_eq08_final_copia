"""Lleva el brazo a una pose moviendo UNA articulación por orden (sin soltar el torque) y guarda lo leído."""
import argparse
import json
import math
import os  # os.replace: escritura atómica del JSON
from pathlib import Path
from time import monotonic, sleep

from jetcobot import control_articular as ca  # reutiliza mover, límites y comprobaciones de J05-J08
from jetcobot.brazo import abrir_brazo
from jetcobot.seguridad import confirmar_zona, protegido  # confirmación SI y parada/cierre garantizados

# paso articular máximo por orden (tope duro)
PASO_MAX_DEG = 10.
# velocidad máxima de la API permitida aquí
VELOCIDAD_MAX = 10


# Grados que le quedan a cada articulación hasta su límite más cercano.
def margenes(angulos, limites):
    return [round(min(a - lo, hi - a), 1) for a, (lo, hi) in zip(angulos, limites)]


# Guarda el JSON de poses de forma atómica (archivo .tmp + os.replace).
def escribir(ruta, datos):
    """Reescribe el archivo de salida de forma atómica."""
    tmp = Path(str(ruta) + ".tmp")
    tmp.write_text(json.dumps(datos, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, ruta)


# Nombres de las poses (P0..P5) que aún no se han guardado.
def pendientes(datos):
    return [n for n, p in datos["poses"].items() if not p.get("angulos_deg")]


# Bucle interactivo de comandos: j N D, estado, guardar P, pendientes, fin.
def sesion(brazo, limites, datos, salida, velocidad, paso_max, pedir=input, mover_=None, imprimir=print,
           reloj=monotonic, esperar=sleep):
    """Bucle de comandos. Devuelve cuando el operador escribe `fin`; lanza ante cualquier anomalía."""
    mover_ = mover_ or ca.mover
    while True:
        orden = pedir("> ").split()
        if not orden:
            continue
        c = orden[0]
        if c == "fin":
            return
        if c == "pendientes":
            imprimir("Pendientes:", ", ".join(pendientes(datos)) or "ninguna")
        elif c == "estado":
            q = ca.leer_seis(brazo.leer_angulos())
            imprimir("Ángulos (°):", q, "| coords:", brazo.leer_coords(), "| pinza:", brazo.leer_pinza())
            imprimir("Margen a los límites (°):", margenes(q, limites))
        elif c == "guardar":
            if len(orden) != 2 or orden[1] not in datos["poses"]:
                imprimir("Uso: guardar <nombre>; nombres:", ", ".join(datos["poses"]))
                continue
            ca.comprobar_inicio(brazo)
            q = ca.leer_seis(brazo.leer_angulos())
            coords = ca.leer_seis(brazo.leer_coords())
            ca.comprobar_limites(q, limites)
            previa = bool(datos["poses"][orden[1]].get("angulos_deg"))
            datos["poses"][orden[1]] = {"angulos_deg": q, "coords": coords}
            escribir(salida, datos)
            imprimir(f"{orden[1]} {'reemplazada' if previa else 'guardada'}: {q} {coords}")
        elif c == "j":
            try:
                joint, delta = int(orden[1]), float(orden[2])
            except (IndexError, ValueError):
                imprimir("Uso: j <1-6> <grados>")
                continue
            if not 1 <= joint <= 6 or not math.isfinite(delta) or not 0 < abs(delta) <= paso_max:
                imprimir(f"Articulación 1–6 y paso de 0 a {paso_max:g}° (en valor absoluto)")
                continue
            ca.comprobar_inicio(brazo)
            q = ca.leer_seis(brazo.leer_angulos())
            objetivo = list(q)
            objetivo[joint - 1] = round(q[joint - 1] + delta, 2)
            ca.comprobar_limites(q, limites)
            ca.comprobar_limites(objetivo, limites)
            r = mover_(brazo, joint, objetivo[joint - 1], velocidad, q, reloj=reloj, esperar=esperar)
            imprimir(f"J{joint}: {q[joint - 1]:.2f}° → {r['angulos'][joint - 1]:.2f}° (pedido {objetivo[joint - 1]:.2f}°, "
                     f"error {r['angulos'][joint - 1] - objetivo[joint - 1]:+.2f}°) | coords {brazo.leer_coords()}")
        else:
            imprimir("Comandos: j N D | estado | guardar P | pendientes | fin")


# CLI: valida, abre el brazo dentro de `protegido`, pide SI y entra en la sesión.
def main(argv=None, pedir=input, abrir=abrir_brazo):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--velocidad", type=int, required=True, help=f"1–{VELOCIDAD_MAX}")
    p.add_argument("--paso-max", type=float, default=5., help=f"grados por orden (hasta {PASO_MAX_DEG:g})")
    p.add_argument("--poses", type=Path, default=Path("plantillas/j12_poses.json"))
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--zona-segura", action="store_true")
    p.add_argument("--salida", type=Path, required=True, help="JSON nuevo con las poses guardadas")
    a = p.parse_args(argv)
    if not a.zona_segura:
        p.error("Se requiere --zona-segura")
    if not 1 <= a.velocidad <= VELOCIDAD_MAX:
        p.error(f"Velocidad limitada a 1–{VELOCIDAD_MAX} (el máximo de jetcobot.json también cuenta)")
    if not math.isfinite(a.paso_max) or not 0 < a.paso_max <= PASO_MAX_DEG:
        p.error(f"Paso entre 0 y {PASO_MAX_DEG:g}°")
    if a.salida.exists():
        p.error("La salida ya existe: nunca se sobrescribe un registro")
    config = json.loads(a.config.read_text(encoding="utf-8"))
    if a.velocidad > config.get("velocidad_max", 100):
        p.error("La velocidad supera velocidad_max de jetcobot.json")
    datos = json.loads(a.poses.read_text(encoding="utf-8"))
    if not isinstance(datos.get("poses"), dict) or not datos["poses"]:
        p.error("El archivo de poses no tiene la clave `poses`")
    limites = config["limites_articulares_deg"]
    brazo = abrir(config)
    with protegido(brazo):
        ca.comprobar_inicio(brazo)
        q0 = ca.leer_seis(brazo.leer_angulos())
        print("Articulaciones iniciales:", q0, "| margen:", margenes(q0, limites))
        confirmar_zona("Zona libre, brazo sujeto a mano, paro físico a mano y movimiento autorizado", pedir)
        a.salida.parent.mkdir(parents=True, exist_ok=True)
        escribir(a.salida, datos)
        sesion(brazo, limites, datos, a.salida, a.velocidad, a.paso_max, pedir)
    print("Pendientes:", ", ".join(pendientes(datos)) or "ninguna")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError, KeyboardInterrupt) as e:
        raise SystemExit("Sesión interrumpida: " + str(e))
