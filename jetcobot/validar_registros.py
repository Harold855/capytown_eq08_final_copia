"""Valida los CSV de laboratorio (geometría, ensayo, pit): columnas, números finitos y «pendiente:<motivo>»."""
import argparse
import csv
import math
import sys
from pathlib import Path

# carpeta plantillas/ (cabeceras esperadas)
PLANTILLAS = Path(__file__).resolve().parents[1] / "plantillas"
# Columnas que deben ser número finito o pendiente:<motivo>.
NUMERICOS = {
    "geometria": ("x_mm", "y_mm", "z_mm", "rx_deg", "ry_deg", "rz_deg", "incertidumbre"),
    "ensayo": ("consigna", "lectura", "velocidad_api", "duracion_s"),
    "pit": ("dx_m", "dy_m", "dtheta_deg", "error_pre_m", "error_post_m", "reintentos", "t_acople_s",
            "t_manipulacion_s", "t_comunicacion_s", "t_pit_total_s")}
# Columnas que no pueden quedar vacías.
OBLIGATORIOS = {"geometria": ("estacion", "brazo_id", "elemento", "marco", "metodo", "fecha", "validado"),
                "ensayo": ("id", "estacion", "version", "resultado"),
                "pit": ("vuelta", "estacion", "resultado")}
# Valores permitidos de la columna resultado.
RESULTADOS = {"ensayo": {"ok", "fallo", "parcial", "cancelado"}, "pit": {"ok", "fallo", "reintento", "cancelado"}}
# un pit de más de 10 s solo da aviso
PIT_MAX_S = 10.


# ¿El dato está marcado como pendiente con motivo?
def pendiente(valor):
    return valor.startswith("pendiente:") and len(valor) > len("pendiente:")


# Lista de (fila, problema); la fila 0 es la cabecera.
def revisar(tipo, ruta):
    """Lista de (fila, texto) con los problemas; fila 0 es la cabecera."""
    esperado = (PLANTILLAS / f"{tipo}.csv").read_text(encoding="utf-8").strip().split(",")
    with open(ruta, newline="", encoding="utf-8") as f:
        lector = csv.reader(f)
        cabecera = next(lector, [])
        if cabecera != esperado:
            return [(0, f"columnas distintas de la plantilla: {esperado}")]
        problemas, vistos = [], set()
        for n, fila in enumerate(lector, 2):
            if len(fila) != len(esperado):
                problemas.append((n, f"{len(fila)} columnas en vez de {len(esperado)}"))
                continue
            d = dict(zip(esperado, (c.strip() for c in fila)))
            if tipo == "ensayo" and d["id"] in vistos:
                problemas.append((n, f"id repetido: {d['id']}"))
            vistos.add(d.get("id"))
            for k, v in d.items():
                if v == "":
                    problemas.append((n, f"{k} vacío: usar pendiente:<motivo>"))
                elif k in NUMERICOS[tipo] and not pendiente(v):
                    try:
                        if not math.isfinite(float(v)):
                            raise ValueError
                    except ValueError:
                        problemas.append((n, f"{k} no es un número finito ni pendiente:<motivo>: {v!r}"))
                elif k in OBLIGATORIOS[tipo] and pendiente(v) and k in ("id", "estacion", "resultado"):
                    problemas.append((n, f"{k} no puede quedar pendiente"))
            if tipo in RESULTADOS and d["resultado"] not in RESULTADOS[tipo] | {""}:
                problemas.append((n, f"resultado debe ser uno de {sorted(RESULTADOS[tipo])}"))
            if tipo == "pit" and not pendiente(d["t_pit_total_s"]) and d["t_pit_total_s"] != "":
                try:
                    if float(d["t_pit_total_s"]) > PIT_MAX_S:
                        problemas.append((n, f"AVISO pit de {d['t_pit_total_s']} s: supera los {PIT_MAX_S:g} s"))
                except ValueError:
                    pass
    return problemas


# CLI: validar_registros {geometria|ensayo|pit} archivo.csv.
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("tipo", choices=sorted(NUMERICOS))
    p.add_argument("archivo", type=Path)
    a = p.parse_args(argv)
    try:
        problemas = revisar(a.tipo, a.archivo)
    except (OSError, UnicodeDecodeError, StopIteration) as e:
        p.error(str(e))
    for n, texto in problemas:
        print(f"fila {n}: {texto}")
    graves = [t for _, t in problemas if not t.startswith("AVISO")]
    print(f"{a.archivo}: {'OK' if not graves else f'{len(graves)} problemas'}")
    return 1 if graves else 0


if __name__ == "__main__":
    sys.exit(main())
