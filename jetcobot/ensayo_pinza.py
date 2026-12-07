"""Mide la pinza sin mover el brazo: lectura final y tiempo mecánico por orden, o barrido de velocidades (J09-J11)."""
import argparse
import csv
import json
import math
import os  # os.replace: guardado atómico del CSV
from pathlib import Path
from time import monotonic, sleep

from jetcobot.brazo import abrir_brazo
from jetcobot.calibrar_pinza import CAMPOS, ESTADOS  # columnas del CSV J09-J11 y estados (abierta, vacia, con_pieza)

# Columnas del CSV del barrido (una fila por acción cerrar/abrir).
CAMPOS_BARRIDO = ("ciclo", "accion", "consigna", "velocidad", "con_pieza", "lectura_inicial", "lectura_final",
                  "t_inicio_mov_s", "t_reposo_s", "t_confirmado_s", "muestras")
# por encima de 10 hace falta --permitir-hasta
VELOCIDAD_LIBRE = 10   # por encima hace falta --permitir-hasta


# Lectura de pinza válida (0-100) o error.
def leer_valor(brazo):
    valor = brazo.leer_pinza()
    if valor is None or not math.isfinite(valor):
        raise RuntimeError("Lectura de pinza invalida")
    if not 0 <= valor <= 100:
        raise RuntimeError("Lectura fuera de rango")
    return valor


# El brazo y la pinza deben estar quietos antes de ordenar.
def comprobar_reposo(brazo):
    if brazo.mc.is_moving() != 0:
        raise RuntimeError("Estado del brazo no seguro")
    if brazo.mc.is_gripper_moving() != 0:
        raise RuntimeError("Pinza en movimiento o estado desconocido")


# Pide escribir SI.
def confirmar(mensaje, pedir=input):
    if pedir(mensaje + " [SI/no]: ").strip() != "SI":
        raise RuntimeError("Ensayo cancelado")


# Ordena la pinza; t_reposo = primera lectura de la racha final quieta; t_confirmado = cuando la racha es estable.
def medir(brazo, consigna, velocidad, plazo=5.0, reloj=monotonic, esperar=sleep, periodo=0.,
          estables=3, tol_estable=1.0, cambio_min=2.0):  # estables: lecturas quietas seguidas; tol_estable: unidades de pinza; cambio_min: cambio mínimo para dar la orden por efectiva
    """Ordena la pinza y devuelve tiempos (s, desde la orden) y lecturas.

    t_reposo_s: primera lectura de la racha final quieta (|Δ| ≤ tol_estable y sin movimiento);
    t_confirmado_s: cuando la racha alcanza `estables` lecturas. La resolución es el tiempo de una lectura."""
    comprobar_reposo(brazo)
    inicial = leer_valor(brazo)
    t0 = reloj()
    brazo.enviar_pinza(consigna, velocidad)
    muestras, inicio_mov, racha = [], None, []
    while reloj() - t0 < plazo:
        t = reloj() - t0
        valor = leer_valor(brazo)
        mov = brazo.mc.is_gripper_moving()
        if mov not in (0, 1):
            raise RuntimeError("Estado de pinza desconocido")
        muestras.append((round(t, 4), valor, mov))
        if inicio_mov is None and (mov == 1 or abs(valor - inicial) >= 1):
            inicio_mov = t
        if mov == 0 and (not racha or abs(valor - racha[0][1]) <= tol_estable):
            racha.append((t, valor))
        else:
            racha = [(t, valor)] if mov == 0 else []
        if len(racha) >= estables:
            if abs(valor - inicial) < cambio_min:
                raise RuntimeError("Cambio de lectura no confirmado")
            if brazo.mc.is_moving() != 0:
                raise RuntimeError("Movimiento articular inesperado")
            return {"lectura_inicial": inicial, "lectura_final": valor, "t_inicio_mov_s": inicio_mov,
                    "t_reposo_s": racha[0][0], "t_confirmado_s": t, "muestras": muestras}
        esperar(periodo)
    raise RuntimeError("Estabilizacion no confirmada")


# Cierra y abre por cada velocidad y repetición; se detiene al primer fallo.
def barrido(brazo, velocidades, orden_abrir, orden_cerrar, repeticiones, escribir, con_pieza=False, medir_=medir):
    """Para cada velocidad y repetición: cerrar y abrir. Escribe una fila por acción. Se detiene al primer fallo."""
    ciclo = 0
    for v in velocidades:
        for _ in range(repeticiones):
            ciclo += 1
            for accion, consigna in (("cerrar", orden_cerrar), ("abrir", orden_abrir)):
                r = medir_(brazo, consigna, v)
                escribir({"ciclo": ciclo, "accion": accion, "consigna": consigna, "velocidad": v,
                          "con_pieza": con_pieza, **{k: r[k] for k in CAMPOS_BARRIDO if k in r and k != "muestras"},
                          "muestras": json.dumps(r["muestras"])})


# Mediana y máximo de t_reposo por (acción, velocidad).
def resumir_barrido(filas):
    """Mediana y máximo de t_reposo por (acción, velocidad)."""
    from statistics import median
    grupos = {}
    for f in filas:
        grupos.setdefault((f["accion"], int(float(f["velocidad"]))), []).append(float(f["t_reposo_s"]))
    return {f"{a}@{v}": {"n": len(t), "mediana_s": median(t), "max_s": max(t)} for (a, v), t in sorted(grupos.items())}


# Abre un CSV nuevo (modo «x»: no sobrescribe) y devuelve su función de escritura.
def escritor_exclusivo(ruta, campos):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    archivo = ruta.open("x", newline="", encoding="utf-8")
    w = csv.DictWriter(archivo, fieldnames=campos)
    w.writeheader()

    def escribir(fila):
        w.writerow(fila)
        archivo.flush()
    return escribir, archivo


# Tope de velocidad: 10 salvo --permitir-hasta, sin pasar de velocidad_max del JSON.
def limite_velocidad(p, args, datos):
    tope = args.permitir_hasta or VELOCIDAD_LIBRE
    if tope > min(100, datos.get("velocidad_max", 100)):
        p.error("--permitir-hasta supera velocidad_max de jetcobot.json")
    return tope


# CLI: una medición (--estado/--consigna) o un barrido (--barrido).
def main(argv=None, pedir=input, abrir=abrir_brazo):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--estado", choices=ESTADOS)
    p.add_argument("--rep", type=int, choices=range(1, 6))
    p.add_argument("--consigna", type=int)
    p.add_argument("--velocidad", type=int, default=10)
    p.add_argument("--guardar", action="store_true")
    p.add_argument("--barrido", type=int, nargs="+", metavar="VEL", help="velocidades a barrer cerrando y abriendo")
    p.add_argument("--orden-abrir", type=int)
    p.add_argument("--orden-cerrar", type=int)
    p.add_argument("--repeticiones", type=int, default=5)
    p.add_argument("--con-pieza", action="store_true", help="barrido con el cubo en el soporte entre los dedos")
    p.add_argument("--salida", type=Path, default=Path("experimentos/jetcobot/J11b_pinza_velocidad.csv"))
    p.add_argument("--permitir-hasta", type=int, help=f"autoriza velocidades por encima de {VELOCIDAD_LIBRE}")
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--zona-segura", action="store_true")
    args = p.parse_args(argv)
    if not args.zona_segura:
        p.error("Se requiere --zona-segura")
    datos = json.loads(args.config.read_text(encoding="utf-8"))
    tope = limite_velocidad(p, args, datos)

    if args.barrido:
        if args.orden_abrir is None or args.orden_cerrar is None:
            p.error("El barrido necesita --orden-abrir y --orden-cerrar")
        if not all(0 <= v <= 100 for v in (args.orden_abrir, args.orden_cerrar)):
            p.error("Consigna fuera de rango")
        if not all(1 <= v <= tope for v in args.barrido) or not 1 <= args.repeticiones <= 20:
            p.error(f"Velocidades entre 1 y {tope}; repeticiones entre 1 y 20")
        if args.salida.exists():
            p.error("El registro ya existe")
        print(f"Barrido {args.barrido}, {args.repeticiones} ciclos cerrar/abrir cada uno, con pieza: {args.con_pieza}")
        brazo = abrir(datos)
        escribir, archivo = escritor_exclusivo(args.salida, CAMPOS_BARRIDO)
        try:
            confirmar("Zona despejada, manos fuera de los dedos y accionamiento autorizado", pedir)
            barrido(brazo, args.barrido, args.orden_abrir, args.orden_cerrar, args.repeticiones, escribir, args.con_pieza)
        finally:
            archivo.close()
            brazo.mc.close()
        with args.salida.open(encoding="utf-8") as f:
            print(json.dumps(resumir_barrido(list(csv.DictReader(f))), indent=2))
        return 0

    if args.estado is None or args.consigna is None:
        p.error("Indicar --estado y --consigna, o usar --barrido")
    if not 0 <= args.consigna <= 100:
        p.error("Consigna fuera de rango")
    if not 1 <= args.velocidad <= tope:
        p.error(f"Velocidad experimental limitada a {tope}")
    # CSV de la tabla J09-J11; --guardar solo rellena filas vacías
    ruta = Path("experimentos/jetcobot/J09_J11_pinza.csv")
    if args.guardar:
        if args.rep is None:
            p.error("Indicar --rep para guardar")
        with ruta.open(newline="", encoding="utf-8") as f:
            filas = list(csv.DictReader(f))
        candidatas = [r for r in filas if r["estado"] == args.estado and int(r["repeticion"]) == args.rep]
        if len(candidatas) != 1:
            p.error("Registro experimental no encontrado")
        fila = candidatas[0]
        if any(fila.get(k) for k in CAMPOS[2:]):
            p.error("El registro ya contiene datos")
    print("Estado:", args.estado, "Consigna:", args.consigna, "Velocidad:", args.velocidad)
    brazo = abrir(datos)
    try:
        confirmar("Zona despejada y accionamiento autorizado", pedir)
        r = medir(brazo, args.consigna, args.velocidad)
        print("Lectura final:", r["lectura_final"], "· tiempo mecánico:", round(r["t_reposo_s"], 3),
              "s · confirmado a los", round(r["t_confirmado_s"], 3), "s")
    finally:
        brazo.mc.close()
    confirmar("Estado fisico esperado confirmado visualmente", pedir)
    if args.guardar:
        fila.update({"consigna": args.consigna, "velocidad": args.velocidad, "lectura": r["lectura_final"],
                     "duracion_s": round(r["t_reposo_s"], 3), "observacion_confirmada": "si"})
        temporal = ruta.with_suffix(".csv.tmp")
        with temporal.open("x", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=CAMPOS)
            w.writeheader()
            w.writerows(filas)
        os.replace(temporal, ruta)
        print("Medicion guardada:", ruta)
    else:
        print("Ensayo exploratorio: no guardado")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, KeyboardInterrupt) as e:
        raise SystemExit("Ensayo interrumpido: " + str(e))
