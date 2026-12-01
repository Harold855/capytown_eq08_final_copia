"""Resume pits.csv de una o varias tandas: tiempos por estación y fase, fallos y reserva_s sugerida."""
import argparse
import csv
import json
from math import ceil
from statistics import median

FASES = ("acoplar_s", "esperar_s", "intercambiar_s", "confirmar_s", "salir_s")
POST_SOLICITUD = ("intercambiar_s", "confirmar_s", "salir_s")


def numero(texto):
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


def leer(rutas):
    filas = []
    for ruta in rutas:
        with open(ruta, encoding="utf-8", newline="") as archivo:
            filas += [{**f, "_tanda": str(ruta)} for f in csv.DictReader(archivo)]
    return filas


def percentil(valores, p):
    """Rango más cercano; con pocos datos equivale al máximo."""
    orden = sorted(valores)
    return orden[min(len(orden) - 1, ceil(p / 100 * len(orden)) - 1)] if orden else None


def estadistica(valores):
    v = [x for x in valores if x is not None]
    return {"n": len(v), "mediana": median(v), "p95": percentil(v, 95), "max": max(v)} if v else None


def post_solicitud(fila):
    partes = [numero(fila.get(c)) for c in POST_SOLICITUD]
    return None if any(p is None for p in partes) else sum(partes)


def resumir(filas):
    por_estacion = {}
    for f in filas:
        por_estacion.setdefault(int(f["estacion"]), []).append(f)
    salida = {"pits": len(filas), "fallidos": [], "estaciones": {}}
    for f in filas:
        if f.get("error"):
            salida["fallidos"].append({"tanda": f["_tanda"], "vuelta": f["vuelta"],
                                       "estacion": f["estacion"], "error": f["error"]})
    for n, grupo in sorted(por_estacion.items()):
        duraciones = [numero(f["duracion_s"]) for f in grupo]
        medidas = [d for d in duraciones if d is not None]
        post = estadistica([post_solicitud(f) for f in grupo])
        salida["estaciones"][n] = {
            "pits": len(grupo), "medidos": len(medidas),
            "fuera_de_10s": sum(d > 10 for d in medidas),
            "sin_reset": sum(f.get("reset_confirmado") == "False" for f in grupo if not f.get("error")),
            "rechazos": sum(int(numero(f.get("rechazos_previos")) or 0) for f in grupo),
            "duracion": estadistica(duraciones),
            "fases": {c: estadistica([numero(f.get(c)) for f in grupo]) for c in FASES},
            "reserva_s_sugerida": None if post is None else min(9.5, ceil(post["p95"] * 2 + 1) / 2)}
    return salida


def presupuesto_sugerido(filas, margen=1.15, pit_s=10.):
    """Tope por fase = p95 observado × margen. Si la suma excede el pit, el diseño no cabe en el presupuesto."""
    fases = {}
    for nombre in FASES:
        s = estadistica([numero(f.get(nombre)) for f in filas])
        if s:
            fases[nombre[:-2]] = round(s["p95"] * margen, 2)
    total = round(sum(fases.values()), 2)
    return {"presupuesto_fases_s": fases, "suma_s": total, "pit_s": pit_s, "cabe": total <= pit_s}


def imprimir(r):
    print(f"{r['pits']} pits, {len(r['fallidos'])} fallidos")
    print("est  pits  >10s  sin_reset  rechazos  duración(med/p95/max)   reserva_s sugerida")
    for n, e in r["estaciones"].items():
        d = e["duracion"]
        dur = "—" if d is None else f"{d['mediana']:.2f}/{d['p95']:.2f}/{d['max']:.2f}"
        print(f"E{n}   {e['pits']:4d}  {e['fuera_de_10s']:4d}  {e['sin_reset']:9d}  {e['rechazos']:8d}  {dur:22s}  {e['reserva_s_sugerida'] or '—'}")
        for fase, s in e["fases"].items():
            if s:
                print(f"       {fase:15s} med {s['mediana']:.2f}  p95 {s['p95']:.2f}  max {s['max']:.2f}")
    for f in r["fallidos"]:
        print(f"FALLO vuelta {f['vuelta']} E{f['estacion']}: {f['error']}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pits_csv", nargs="+")
    p.add_argument("--presupuesto", action="store_true", help="proponer topes por fase para roscar1.json")
    a = p.parse_args(argv)
    filas = leer(a.pits_csv)
    imprimir(resumir(filas))
    if a.presupuesto:
        print(json.dumps({"presupuesto": presupuesto_sugerido(filas)}, indent=2))


if __name__ == "__main__":
    main()
