"""Presupuesto de un pit (≤10 s desde el frenado hasta el arranque) con los tiempos medidos del brazo.

  python -m jetcobot.presupuesto_pit [plantillas/presupuesto_pit.json] [--reserva-moveit 2.0]
Cuenta las operaciones de cada estación con la estrategia real (`app_equipo.estrategia.planificar`) y suma el tiempo
de pinza medido. Dice cuánto queda para movimientos, acople, comunicación y arranque, y qué `reserva_s` de moveit.json
hace falta. Con `t_mover_s` y `otros_s` rellenos da el total. Es aritmética sobre mediciones: no predice el pit real."""
import argparse
import json
from pathlib import Path

from app_equipo.estrategia import INTERCAMBIOS, planificar
from app_equipo.geometria import PoseDock
from banco.tanda import mesa_ficticia


def operaciones():
    """{estación: (movimientos, cierres, aperturas)} según la secuencia de la estrategia."""
    cuenta = {}
    for e in INTERCAMBIOS:
        pasos = planificar(mesa_ficticia(), e, 0, PoseDock(0, 0, 0))
        cuenta[e] = (sum(p.accion == "mover" for p in pasos), sum(p.accion == "cerrar" for p in pasos),
                     sum(p.accion == "abrir" for p in pasos))
    return cuenta


def valor(d, clave, estadistica):
    v = d["pinza"][clave][estadistica]
    return v if isinstance(v, (int, float)) else None


def presupuesto(datos, reserva_moveit=None):
    """Lista por estación con tiempos de pinza (media y máximo medidos), huecos y avisos."""
    limite, filas = datos["limite_pit_s"], []
    cierre_clave = "cerrar_con_pieza_s" if valor(datos, "cerrar_con_pieza_s", "max") is not None else "cerrar_vacio_s"
    t_mover = datos.get("t_mover_s")
    otros = datos.get("otros_s", {})
    otros_total = sum(otros.values()) if otros and all(isinstance(v, (int, float)) for v in otros.values()) else None
    for e, (mov, cierres, aperturas) in operaciones().items():
        fila = {"estacion": e, "movimientos": mov, "cierres": cierres, "aperturas": aperturas, "avisos": []}
        for est in ("media", "max"):
            pinza = cierres * valor(datos, cierre_clave, est) + aperturas * valor(datos, "abrir_s", est)
            fila[f"pinza_{est}_s"] = pinza
            fila[f"queda_{est}_s"] = limite - pinza
        fila["cierre_medido_con"] = "pieza" if cierre_clave == "cerrar_con_pieza_s" else "vacío (J11 pendiente)"
        if reserva_moveit is not None and reserva_moveit < fila["pinza_max_s"]:
            fila["avisos"].append(f"reserva_s={reserva_moveit:g} es menor que los {fila['pinza_max_s']:.1f} s de pinza: "
                                  f"subirla a ≥{fila['pinza_max_s']:.1f} o la comprobación de plazo engaña")
        fila["mover_max_por_movimiento_s"] = (fila["queda_max_s"] - otros_total) / mov if otros_total is not None else None
        if t_mover is not None and otros_total is not None:
            fila["total_s"] = fila["pinza_max_s"] + mov * t_mover + otros_total
            if fila["total_s"] > limite:
                fila["avisos"].append(f"total {fila['total_s']:.1f} s > {limite:g} s")
        elif fila["queda_max_s"] < 0:
            fila["avisos"].append("solo la pinza ya supera el límite")
        filas.append(fila)
    return filas


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("datos", nargs="?", type=Path, default=Path("plantillas/presupuesto_pit.json"))
    p.add_argument("--reserva-moveit", type=float, help="reserva_s actual de moveit.json")
    a = p.parse_args(argv)
    try:
        datos = json.loads(a.datos.read_text(encoding="utf-8"))
        filas = presupuesto(datos, a.reserva_moveit)
    except (OSError, ValueError, KeyError, TypeError) as e:
        p.error(str(e))
    print(f"Límite {datos['limite_pit_s']:g} s por pit; pinza a velocidad API {datos['pinza']['velocidad_api']}")
    for f in filas:
        print(f"E{f['estacion']}: {f['movimientos']} mov, {f['cierres']} cierres, {f['aperturas']} aperturas | pinza {f['pinza_media_s']:.1f} s "
              f"(media) / {f['pinza_max_s']:.1f} s (máx) | quedan {f['queda_max_s']:.1f}–{f['queda_media_s']:.1f} s | cierre medido con {f['cierre_medido_con']}")
        if f["mover_max_por_movimiento_s"] is not None:
            print(f"     tiempo máximo por movimiento: {f['mover_max_por_movimiento_s']:.2f} s")
        if "total_s" in f:
            print(f"     total estimado: {f['total_s']:.1f} s")
        for t in f["avisos"]:
            print("     AVISO", t)
    pend = [k for k, v in datos.get("otros_s", {}).items() if v is None] + (["t_mover_s"] if datos.get("t_mover_s") is None else [])
    if pend:
        print("PENDIENTE de medir:", ", ".join(pend))
    return 1 if any(f["avisos"] for f in filas) else 0


if __name__ == "__main__":
    raise SystemExit(main())
