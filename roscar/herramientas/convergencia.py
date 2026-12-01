"""Convergencia física: ¿baja el error tras el pit en ≥ 70 % de las paradas y las escalas se estabilizan?"""
import argparse
import csv
from math import hypot
import json
from pathlib import Path

from app_equipo.geometria import TOLERANCIA_DEG, TOLERANCIA_M, angulo

UMBRAL_MEJORA = .70


def numero(texto):
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


def errores(fila, momento):
    """(posición m, ángulo °) de la medición 'antes' o 'despues'; None si falta."""
    dx, dy, dth = (numero(fila.get(f"{momento}_{c}")) for c in ("dx", "dy", "dth"))
    return None if None in (dx, dy, dth) else (hypot(dx, dy), abs(angulo(dth)))


def normalizado(pos_ang):
    """Error en unidades de tolerancia: 1,0 es justo el límite de 4 cm o 6°."""
    return max(pos_ang[0] / TOLERANCIA_M, pos_ang[1] / TOLERANCIA_DEG)


def mejora(filas):
    """Fracción de paradas con menor error después que antes, con y sin las que ya llegaron dentro de tolerancia."""
    pares = []
    for f in filas:
        a, d = errores(f, "antes"), errores(f, "despues")
        if a is not None and d is not None:
            pares.append((normalizado(a), normalizado(d)))
    if not pares:
        raise ValueError("Ninguna parada tiene error antes y después")
    fuera = [(a, d) for a, d in pares if a > 1.]
    frac = lambda lista: sum(d < a for a, d in lista) / len(lista) if lista else None
    return {"paradas": len(pares), "mejoran": sum(d < a for a, d in pares), "fraccion": frac(pares),
            "paradas_fuera_de_tolerancia": len(fuera), "fraccion_solo_fuera": frac(fuera),
            "error_antes_medio": sum(a for a, _ in pares) / len(pares),
            "error_despues_medio": sum(d for _, d in pares) / len(pares)}


def escala_converge(serie, k=4, tol=.01):
    """Convergente si los últimos k cambios relativos son ≤ tol y no se alejan (el último no supera al primero)."""
    s = [v for v in serie if v is not None]
    if len(s) < k + 1:
        return {"estado": "insuficiente", "puntos": len(s)}
    cambios = [abs(b - a) / abs(a) for a, b in zip(s[-k - 1:-1], s[-k:])]
    ok = max(cambios) <= tol and cambios[-1] <= cambios[0] + 1e-12
    return {"estado": "converge" if ok else "no converge", "puntos": len(s), "inicial": s[0], "final": s[-1],
            "cambio_max": max(cambios), "cambio_ultimo": cambios[-1]}


def analizar(filas, k=4, tol=.01, incluir_banco=False):
    if not incluir_banco and any(f.get("origen") == "banco" for f in filas):
        raise ValueError("El CSV contiene datos del banco simulado: no prueban convergencia física (use --incluir-banco para ensayar)")
    orden = sorted(filas, key=lambda f: (numero(f.get("vuelta")) or 0, numero(f.get("estacion")) or 0))
    r = {"mejora": mejora(orden),
         "cd": escala_converge([numero(f.get("cd")) for f in orden], k, tol),
         "ca": escala_converge([numero(f.get("ca")) for f in orden], k, tol)}
    m = r["mejora"]
    r["cumple_mejora"] = m["fraccion"] >= UMBRAL_MEJORA
    r["cumple_escalas"] = r["cd"]["estado"] == "converge" and r["ca"]["estado"] == "converge"
    r["cumple"] = r["cumple_mejora"] and r["cumple_escalas"]
    return r


def imprimir(r):
    m = r["mejora"]
    print(f"error después < antes en {m['mejoran']}/{m['paradas']} paradas ({m['fraccion']:.0%}; mínimo {UMBRAL_MEJORA:.0%})")
    if m["fraccion_solo_fuera"] is not None:
        print(f"  solo las {m['paradas_fuera_de_tolerancia']} que llegaron fuera de tolerancia: {m['fraccion_solo_fuera']:.0%}")
    print(f"  error medio (en tolerancias) antes {m['error_antes_medio']:.2f}, después {m['error_despues_medio']:.2f}")
    for nombre in ("cd", "ca"):
        e = r[nombre]
        detalle = f"{e['inicial']:.3f} → {e['final']:.3f}, cambio máx {e['cambio_max']:.1%}" if "inicial" in e else f"{e['puntos']} puntos"
        print(f"escala {nombre}: {e['estado']} ({detalle})")
    print("RESULTADO:", "cumple" if r["cumple"] else "NO cumple")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("pits_csv", nargs="+", type=Path)
    p.add_argument("--k", type=int, default=4, help="últimos cambios que deben ser pequeños")
    p.add_argument("--tol", type=float, default=.01, help="cambio relativo máximo por actualización")
    p.add_argument("--incluir-banco", action="store_true")
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    filas = []
    for ruta in a.pits_csv:
        with ruta.open(encoding="utf-8", newline="") as archivo:
            filas += list(csv.DictReader(archivo))
    try:
        r = analizar(filas, a.k, a.tol, a.incluir_banco)
    except ValueError as error:
        p.error(str(error))
    print(json.dumps(r, indent=2)) if a.json else imprimir(r)
    return 0 if r["cumple"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
