"""Genera la lista de movimientos (estrella de ±amplitud por articulación) que necesita ajustar_tcp; no mueve el brazo."""
import argparse
import json
from pathlib import Path

# margen a límites 5°; paso máx. 30°; cada articulación debe variar 15°; mínimo 8 poses
MARGEN_DEG, MAX_DELTA_DEG, MIN_VARIACION_DEG, MIN_POSES = 5., 30., 15., 8


# Devuelve (pasos de control_articular, poses resultantes, avisos).
def plan(inicio, limites, amplitud=18., carpeta="resultados/tcp", velocidad=5):
    """(pasos, poses, avisos). Un paso = una orden de control_articular; `poses` son las alcanzadas (incluida la inicial)."""
    if len(inicio) != 6 or not MIN_VARIACION_DEG <= amplitud <= MAX_DELTA_DEG:
        raise ValueError(f"Seis ángulos iniciales y amplitud entre {MIN_VARIACION_DEG:g} y {MAX_DELTA_DEG:g}°")
    for j, (v, (a, b)) in enumerate(zip(inicio, limites), 1):
        if not a + MARGEN_DEG <= v <= b - MARGEN_DEG:
            raise ValueError(f"La pose inicial deja J{j} sin margen de {MARGEN_DEG:g}° a sus límites")
    pasos, poses, avisos, recorrido = [], [list(inicio)], [], [0.] * 6
    for j in range(6):
        for signo in (1, -1):
            meta = inicio[j] + signo * amplitud
            a, b = limites[j]
            if not a + MARGEN_DEG <= meta <= b - MARGEN_DEG:
                avisos.append(f"J{j + 1} {signo * amplitud:+g}°: sin margen a los límites, se omite")
                continue
            q = list(inicio)
            q[j] = round(meta, 2)
            poses.append(q)
            recorrido[j] += amplitud
            nombre = f"tcp_J{j + 1}_{'mas' if signo > 0 else 'menos'}"
            pasos.append({"joint": j + 1, "delta_deg": signo * amplitud, "objetivo_deg": q[j], "nombre": nombre,
                          "comando": f"python -m jetcobot.control_articular --joint {j + 1} --delta {signo * amplitud:g} "
                                     f"--amplio --velocidad {velocidad} --zona-segura --salida {carpeta}/{nombre}.json"})
    for j, v in enumerate(recorrido, 1):
        if v < MIN_VARIACION_DEG:
            avisos.append(f"J{j} no alcanzaría {MIN_VARIACION_DEG:g}° de variación: el ajuste no será fiable en ella")
    if len(poses) < MIN_POSES:
        avisos.append(f"solo {len(poses)} poses distintas; se necesitan {MIN_POSES}")
    return pasos, poses, avisos


# CLI: --inicio con los 6 ángulos actuales (de diagnostico).
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--inicio", type=float, nargs=6, required=True, metavar="J", help="ángulos actuales (°), de `diagnostico`")
    p.add_argument("--amplitud", type=float, default=18.)
    p.add_argument("--velocidad", type=int, default=5)
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--carpeta", default="resultados/tcp")
    p.add_argument("--salida", type=Path)
    a = p.parse_args(argv)
    try:
        limites = json.loads(a.config.read_text(encoding="utf-8"))["limites_articulares_deg"]
        pasos, poses, avisos = plan(a.inicio, limites, a.amplitud, a.carpeta, a.velocidad)
    except (OSError, ValueError, KeyError) as e:
        p.error(str(e))
    print(f"{len(pasos)} movimientos (ida y vuelta cada uno), {len(poses)} poses distintas")
    for i, s in enumerate(pasos, 1):
        print(f"{i:2d}. [ ] comprobar zona libre y {s['comando']}")
    print(f"Al terminar: python -m jetcobot.ajustar_tcp {a.carpeta}/*.csv")
    for t in avisos:
        print("AVISO", t)
    if a.salida:
        a.salida.parent.mkdir(parents=True, exist_ok=True)
        with a.salida.open("x", encoding="utf-8") as f:
            json.dump({"inicio": a.inicio, "amplitud": a.amplitud, "pasos": pasos, "avisos": avisos}, f, indent=2, ensure_ascii=False)
    return 1 if avisos else 0


if __name__ == "__main__":
    raise SystemExit(main())
