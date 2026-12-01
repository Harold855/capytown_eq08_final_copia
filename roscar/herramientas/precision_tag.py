"""Precisión de la pose del tag a ~28 cm frente a referencias medidas con cinta (posición y ángulo)."""
import argparse
import csv
from datetime import datetime
from math import hypot
import json
from pathlib import Path

from app_equipo.geometria import TOLERANCIA_DEG, TOLERANCIA_M, angulo
from .ver_tag import estadisticas
from .resumen import percentil

CAMPOS = ("hora", "estacion", "condicion", "ref_dx_mm", "ref_dy_mm", "ref_dth_deg",
          "med_dx_mm", "med_dy_mm", "med_dth_deg", "n", "sx_mm", "sy_mm", "sth_deg")
MARGEN = 4  # criterio del equipo: el error de medida debe ser ≤ 1/4 de la tolerancia de aceptación


def fila_desde(estacion, condicion, ref, estadistica, ahora=datetime.now):
    return dict(hora=ahora().isoformat(timespec="seconds"), estacion=estacion, condicion=condicion,
                ref_dx_mm=ref[0], ref_dy_mm=ref[1], ref_dth_deg=ref[2],
                med_dx_mm=round(estadistica["dx"] * 1000, 2), med_dy_mm=round(estadistica["dy"] * 1000, 2),
                med_dth_deg=round(estadistica["dth"], 3), n=estadistica["n"],
                sx_mm=round(estadistica["sx"] * 1000, 2), sy_mm=round(estadistica["sy"] * 1000, 2),
                sth_deg=round(estadistica["sth"], 3))


def analizar(filas, margen=MARGEN):
    """Errores medido − referencia por pose. Devuelve sesgos, p95, máximo y veredicto frente a tolerancia/margen."""
    if not filas:
        raise ValueError("Sin poses medidas")
    ex = [float(f["med_dx_mm"]) - float(f["ref_dx_mm"]) for f in filas]
    ey = [float(f["med_dy_mm"]) - float(f["ref_dy_mm"]) for f in filas]
    eth = [angulo(float(f["med_dth_deg"]) - float(f["ref_dth_deg"])) for f in filas]
    pos = [hypot(x, y) for x, y in zip(ex, ey)]
    limite_mm, limite_deg = TOLERANCIA_M * 1000 / margen, TOLERANCIA_DEG / margen
    r = {"poses": len(filas), "sesgo_dx_mm": sum(ex) / len(ex), "sesgo_dy_mm": sum(ey) / len(ey),
         "sesgo_dth_deg": sum(eth) / len(eth), "pos_p95_mm": percentil(pos, 95), "pos_max_mm": max(pos),
         "ang_p95_deg": percentil([abs(e) for e in eth], 95), "ang_max_deg": max(abs(e) for e in eth),
         "repetibilidad_mm": max(max(float(f["sx_mm"]), float(f["sy_mm"])) for f in filas),
         "condiciones": sorted({f["condicion"] for f in filas}), "estaciones": sorted({int(f["estacion"]) for f in filas}),
         "limite_pos_mm": limite_mm, "limite_ang_deg": limite_deg}
    r["suficiente"] = r["pos_p95_mm"] <= limite_mm and r["ang_p95_deg"] <= limite_deg
    return r


def avisos(r):
    notas = []
    if len(r["condiciones"]) < 2:
        notas.append("solo una condición de iluminación: repetir con otra")
    if r["poses"] < 10:
        notas.append(f"solo {r['poses']} poses; medir al menos 10 variando posición y ángulo")
    if not r["suficiente"]:
        notas.append(f"error p95 {r['pos_p95_mm']:.1f} mm / {r['ang_p95_deg']:.2f}° sobre el límite "
                     f"{r['limite_pos_mm']:.1f} mm / {r['limite_ang_deg']:.2f}°")
    return notas


def sesion(observar, pedir, escribir, estacion, condicion, n):
    """`observar(n)` devuelve las n poses de la estación; `pedir` lee 'dx_mm dy_mm dth_deg' o q."""
    while True:
        texto = pedir("Referencia con cinta 'dx_mm dy_mm dth_deg' (q para terminar): ").strip()
        if texto == "q":
            return
        try:
            ref = tuple(float(v) for v in texto.replace(",", ".").split())
            assert len(ref) == 3
        except (ValueError, AssertionError):
            print("   formato: tres números, por ejemplo: 12 -5 1.5")
            continue
        poses = observar(n)
        if not poses:
            print("   sin poses medidas; no se guardó")
            continue
        escribir(fila_desde(estacion, condicion, ref, estadisticas(poses)))


def escritor(ruta):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)

    def escribir(fila):
        nuevo = not ruta.exists()
        with ruta.open("a", encoding="utf-8", newline="") as archivo:
            w = csv.DictWriter(archivo, fieldnames=CAMPOS)
            if nuevo:
                w.writeheader()
            w.writerow(fila)
    return escribir


def imprimir(r):
    print(f"{r['poses']} poses, estaciones {r['estaciones']}, condiciones {r['condiciones']}")
    print(f"sesgo: dx {r['sesgo_dx_mm']:+.1f} mm  dy {r['sesgo_dy_mm']:+.1f} mm  dth {r['sesgo_dth_deg']:+.2f}°")
    print(f"error de posición p95 {r['pos_p95_mm']:.1f} mm, máx {r['pos_max_mm']:.1f} mm; "
          f"ángulo p95 {r['ang_p95_deg']:.2f}°, máx {r['ang_max_deg']:.2f}°; repetibilidad ≤ {r['repetibilidad_mm']:.1f} mm")
    for nota in avisos(r):
        print("ATENCIÓN:", nota)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="modo", required=True)
    m = sub.add_parser("medir", help="mide poses y las compara con la referencia tecleada")
    m.add_argument("estacion", type=int, choices=(1, 2, 3, 4))
    m.add_argument("--condicion", required=True, help="por ejemplo 'luz_lab' o 'ventana'")
    m.add_argument("--n", type=int, default=10, help="observaciones por pose")
    m.add_argument("--vision", type=Path, default=Path("configuracion/vision.json"))
    m.add_argument("--conexion", type=Path, default=Path("configuracion/ros.json"))
    for s in (m,):
        s.add_argument("--salida", type=Path, default=Path("experimentos/precision_tag.csv"))
    a_ = sub.add_parser("analizar", help="resume un CSV ya medido")
    a_.add_argument("csv", type=Path)
    a = p.parse_args(argv)
    if a.modo == "analizar":
        with a.csv.open(encoding="utf-8", newline="") as archivo:
            r = analizar(list(csv.DictReader(archivo)))
        imprimir(r)
        return 0 if r["suficiente"] else 1
    vision, conexion = (json.loads(f.read_text(encoding="utf-8")) for f in (a.vision, a.conexion))
    from ._nodo import abrir_vision
    io, cerrar = abrir_vision(vision, conexion, "precision_tag_roscar1")

    def observar(n):
        poses = []
        for _ in range(n):
            try:
                poses.append(io.observacion(a.estacion, io.reloj()).pose)
            except Exception as error:
                print("   sin pose:", error)
        return poses
    try:
        sesion(observar, input, escritor(a.salida), a.estacion, a.condicion, a.n)
    finally:
        cerrar()
    with a.salida.open(encoding="utf-8", newline="") as archivo:
        imprimir(analizar(list(csv.DictReader(archivo))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
