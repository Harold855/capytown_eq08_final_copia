"""Analiza los CSV de `control_articular` (J06–J08): sesgo, repetibilidad, velocidad efectiva y tolerancia candidata.

  python -m jetcobot.analizar_articular resultados/J06_*.csv [--salida analisis.json]
Agrupa por articulación y velocidad de la API. Todo es EVIDENCIA de esos movimientos, no calibración: no escribe en
jetcobot.json ni en moveit.json. La tolerancia candidata cubre el error máximo observado (no se afloja para aprobar) y
solo se propone con ≥10 movimientos por articulación; la velocidad en rad/s es la mediana medida a esa velocidad de la
API y vale solo para ella (la API no usa grados/s). La resolución de las lecturas subestima la velocidad en
movimientos cortos."""
import argparse
import csv
import json
from math import ceil, radians
from pathlib import Path
from statistics import mean, median, pstdev

MIN_MOVIMIENTOS = 10


def leer(rutas):
    filas = []
    for r in rutas:
        with open(r, newline="", encoding="utf-8") as f:
            for fila in csv.DictReader(f):
                if not {"joint", "velocidad", "sentido", "error_deg", "delta_real_deg", "t_inicio_mov_s", "t_reposo_s"} <= fila.keys():
                    raise ValueError(f"{r}: no es un CSV de control_articular")
                filas.append(fila)
    if not filas:
        raise ValueError("Sin movimientos que analizar")
    return filas


def numero(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def analizar(filas):
    grupos = {}
    for f in filas:
        grupos.setdefault((int(f["joint"]), int(f["velocidad"])), []).append(f)
    por_junta = {}
    for (j, v), g in sorted(grupos.items()):
        err = [numero(f["error_deg"]) for f in g]
        vel = []
        for f in g:
            ti, tr, d = numero(f["t_inicio_mov_s"]), numero(f["t_reposo_s"]), numero(f["delta_real_deg"])
            if None not in (ti, tr, d) and tr > ti and d != 0:
                vel.append(abs(d) / (tr - ti))
        sentidos = {s: [e for e, f in zip(err, g) if f["sentido"] == s] for s in ("ida", "vuelta")}
        res = [numero(f.get("resolucion_s")) for f in g if numero(f.get("resolucion_s")) is not None]
        por_junta.setdefault(j, {})[v] = {
            "n": len(g), "error_medio_deg": mean(err), "error_max_abs_deg": max(map(abs, err)),
            "repetibilidad_deg": pstdev([numero(f["final_deg"]) for f in g]) if len(g) > 1 else None,
            "sesgo_ida_deg": mean(sentidos["ida"]) if sentidos["ida"] else None,
            "sesgo_vuelta_deg": mean(sentidos["vuelta"]) if sentidos["vuelta"] else None,
            "velocidad_mediana_deg_s": median(vel) if vel else None, "velocidad_min_deg_s": min(vel) if vel else None,
            "velocidad_mediana_rad_s": radians(median(vel)) if vel else None,
            "t_reposo_mediana_s": median(numero(f["t_reposo_s"]) for f in g),
            "resolucion_lectura_s": median(res) if res else None,
            "otros_max_deg": max((numero(f.get("otros_max_deg")) or 0.) for f in g),
            "llegadas": sum(str(f.get("llegada")) == "True" for f in g)}
    resumen = {}
    for j, velocidades in por_junta.items():
        n = sum(d["n"] for d in velocidades.values())
        maximo = max(d["error_max_abs_deg"] for d in velocidades.values())
        resumen[j] = {"movimientos": n, "error_max_abs_deg": maximo,
                      "tolerancia_candidata_deg": ceil(maximo * 10) / 10 if n >= MIN_MOVIMIENTOS else None,
                      "nota_tolerancia": "cubre el error máximo observado" if n >= MIN_MOVIMIENTOS
                      else f"insuficiente: {n} movimientos (mínimo {MIN_MOVIMIENTOS})",
                      "velocidades_api": velocidades}
    avisos = []
    for j, r in resumen.items():
        for v, d in r["velocidades_api"].items():
            if d["otros_max_deg"] > 1.:
                avisos.append(f"J{j} v{v}: otras articulaciones se movieron hasta {d['otros_max_deg']:.1f}°")
            if d["velocidad_mediana_deg_s"] is None:
                avisos.append(f"J{j} v{v}: sin tiempos válidos para la velocidad")
            if d["llegadas"] == 0 and d["n"] >= 3:
                avisos.append(f"J{j} v{v}: ningún movimiento llegó a la tolerancia del ensayo")
    return {"articulaciones": resumen, "avisos": avisos,
            "advertencia": "Evidencia de estos movimientos; no es calibración ni se escribe en la configuración."}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv", nargs="+", type=Path)
    p.add_argument("--salida", type=Path)
    a = p.parse_args(argv)
    try:
        r = analizar(leer(a.csv))
    except (OSError, ValueError, KeyError) as e:
        p.error(str(e))
    for j, d in r["articulaciones"].items():
        cand = d["tolerancia_candidata_deg"]
        print(f"J{j}: {d['movimientos']} mov, error máx {d['error_max_abs_deg']:.2f}°, tolerancia candidata "
              f"{'—' if cand is None else f'{cand:.1f}°'} ({d['nota_tolerancia']})")
        for v, g in d["velocidades_api"].items():
            vel = g["velocidad_mediana_deg_s"]
            vel_rad = g["velocidad_mediana_rad_s"]
            print(f"   v{v}: n={g['n']} sesgo ida {g['sesgo_ida_deg']:+.2f}° vuelta {g['sesgo_vuelta_deg']:+.2f}° "
                  f"repet. {g['repetibilidad_deg']:.2f}° | {'—' if vel is None else f'{vel:.1f}'} °/s "
                  f"({'—' if vel is None else f'{vel_rad:.3f}'} rad/s) | reposo {g['t_reposo_mediana_s']:.2f} s")
    for t in r["avisos"]:
        print("AVISO", t)
    print(r["advertencia"])
    if a.salida:
        a.salida.parent.mkdir(parents=True, exist_ok=True)
        with a.salida.open("x", encoding="utf-8") as f:
            json.dump(r, f, indent=2, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
