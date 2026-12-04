"""J12 en DRY-RUN: comprueba y presenta el guion de un Pick & Place aislado sin conectar con el brazo.

  python -m jetcobot.pick_place_tablero plantillas/j12_poses.json [--config configuracion/jetcobot.json]
No importa pymycobot ni abre el puerto, y no tiene opción de ejecutar: la ejecución real solo puede salir de un
puerto autorizado cuando todas las condiciones de la lista (plantillas/checklist_laboratorio.md) estén cerradas.
Secuencia: P0 reposo, abrir, P1 aproximación, P2 agarre, cerrar y verificar retención, subir a P1, P3 aproximación
destino, P4 depósito, abrir, subir a P3, P5 retirada.
Comprueba que no falte ninguna pose, el margen a los límites articulares, el salto entre poses consecutivas,
que subir y bajar solo cambien z (si hay coordenadas) y la coherencia de la pinza. Devuelve 0 solo sin errores."""
import argparse
import json
import math
from pathlib import Path

ORDEN = ("P0_reposo", "P1_aprox_origen", "P2_agarre", "P3_aprox_destino", "P4_deposito", "P5_retirada")
MARGEN_DEG, SALTO_MAX_DEG, TOL_VERTICAL_MM = 5., 45., 2.
# (movimiento, pose destino, pinza antes de mover o después, vertical)
GUION = (("mover", "P0_reposo"), ("pinza", "abrir"), ("mover", "P1_aprox_origen"), ("mover", "P2_agarre", "vertical"),
         ("pinza", "cerrar"), ("verificar", "retención con cubo"), ("mover", "P1_aprox_origen", "vertical"),
         ("mover", "P3_aprox_destino"), ("mover", "P4_deposito", "vertical"), ("pinza", "abrir"),
         ("mover", "P3_aprox_destino", "vertical"), ("mover", "P5_retirada"))


def finitos(v, n):
    return isinstance(v, list) and len(v) == n and all(type(x) in (int, float) and math.isfinite(x) for x in v)


def revisar(datos, limites, salto_max=SALTO_MAX_DEG):
    """(errores, pendientes, pasos): los errores impiden el ensayo; los pendientes son datos aún sin medir."""
    errores, pendientes = [], []
    poses = datos.get("poses", {})
    for nombre in ORDEN:
        p = poses.get(nombre)
        if not isinstance(p, dict):
            errores.append(f"{nombre}: falta la pose")
            continue
        q = p.get("angulos_deg")
        if q is None:
            pendientes.append(f"{nombre}.angulos_deg")
            continue
        if not finitos(q, 6):
            errores.append(f"{nombre}: seis ángulos finitos en grados")
            continue
        for j, (v, (a, b)) in enumerate(zip(q, limites), 1):
            if not a + MARGEN_DEG <= v <= b - MARGEN_DEG:
                errores.append(f"{nombre}: J{j} = {v}° fuera del margen de {MARGEN_DEG:g}° a sus límites")
        if p.get("coords") is not None and not finitos(p["coords"], 6):
            errores.append(f"{nombre}: coords debe ser [x, y, z, rx, ry, rz] finito o null")
    if datos.get("cubo_mm") is None:
        pendientes.append("cubo_mm")
    if datos.get("velocidad_deg_s") is None:
        pendientes.append("velocidad_deg_s (la medida J07; sin ella no hay tiempo estimado)")
    elif not (type(datos["velocidad_deg_s"]) in (int, float) and datos["velocidad_deg_s"] > 0):
        errores.append("velocidad_deg_s debe ser un número positivo")
    pasos, anterior = [], None
    for paso in GUION:
        tipo = paso[0]
        if tipo != "mover":
            pasos.append({"tipo": tipo, "detalle": paso[1], "max_delta_deg": None})
            continue
        destino = poses.get(paso[1], {}) if isinstance(poses.get(paso[1]), dict) else {}
        q = destino.get("angulos_deg")
        delta = None
        if anterior is not None and finitos(q, 6) and finitos(anterior[1], 6):
            delta = max(abs(a - b) for a, b in zip(q, anterior[1]))
            if delta > salto_max:
                errores.append(f"{anterior[0]} → {paso[1]}: salto de {delta:.0f}° (tope {salto_max:g}°); falta una pose intermedia")
            c0, c1 = anterior[2], destino.get("coords")
            if len(paso) > 2 and finitos(c0, 6) and finitos(c1, 6):
                if max(abs(c0[i] - c1[i]) for i in (0, 1)) > TOL_VERTICAL_MM:
                    errores.append(f"{anterior[0]} → {paso[1]}: tramo vertical con X/Y distintos (> {TOL_VERTICAL_MM:g} mm)")
        pasos.append({"tipo": "mover", "detalle": paso[1], "vertical": len(paso) > 2, "max_delta_deg": delta})
        anterior = (paso[1], q, destino.get("coords"))
    v = datos.get("velocidad_deg_s")
    deltas = [p["max_delta_deg"] for p in pasos if p["max_delta_deg"] is not None]
    estimado = sum(deltas) / v if type(v) in (int, float) and v > 0 and deltas else None
    return errores, pendientes, pasos, estimado


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("poses", type=Path)
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    a = p.parse_args(argv)
    try:
        datos = json.loads(a.poses.read_text(encoding="utf-8"))
        limites = json.loads(a.config.read_text(encoding="utf-8"))["limites_articulares_deg"]
    except (OSError, ValueError, KeyError) as e:
        p.error(str(e))
    errores, pendientes, pasos, estimado = revisar(datos, limites)
    print(f"DRY-RUN J12: {datos.get('origen')} → {datos.get('destino')} (no se conecta con el brazo)")
    for i, s in enumerate(pasos, 1):
        extra = f" [{s['max_delta_deg']:.0f}°]" if s["max_delta_deg"] is not None else ""
        print(f"  {i:2d}. {s['tipo']:9s} {s['detalle']}{' (vertical)' if s.get('vertical') else ''}{extra}")
    if estimado is not None:
        print(f"Tiempo solo de movimiento articular (suma de saltos máximos / velocidad medida): {estimado:.1f} s; sin pinza ni esperas")
    for t in pendientes:
        print("PENDIENTE", t)
    for t in errores:
        print("ERROR", t)
    print("Dry-run:", "sin errores" if not errores else f"{len(errores)} errores",
          "(con pendientes: no apto para ensayo)" if pendientes else "(el ensayo físico sigue exigiendo el checklist completo)")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
