"""Mueve UNA articulación con send_angle y registra tiempos, sesgo y repetibilidad (J05-J08) en CSV/JSON."""
import argparse  # argumentos de la línea de comandos
import csv  # CSV con una fila por movimiento
import json
import math
from pathlib import Path
from statistics import mean, median, pstdev  # mean: sesgo; median: tiempos; pstdev: repetibilidad
from time import monotonic, sleep  # monotonic: reloj que no salta; sleep: pausa entre lecturas

from jetcobot.brazo import abrir_brazo  # abre el puerto serie con las comprobaciones de seguridad

# Columnas del CSV (los seis ángulos y las coordenadas finales sirven luego para ajustar el TCP).
CAMPOS = ("ciclo", "joint", "velocidad", "sentido", "inicial_deg", "objetivo_deg", "final_deg", "delta_solicitado_deg",
          "delta_real_deg", "error_deg", "t_inicio_mov_s", "t_reposo_s", "resolucion_s", "llegada", "otros_max_deg",
          "angulos_finales", "coords_finales")
# Sin --amplio: paso <= 2°; velocidad <= 10; 5° de margen a los límites articulares.
DELTA_LIBRE, VELOCIDAD_LIBRE, MARGEN_LIMITE = 2., 10, 5.


# Valida una lectura de 6 valores finitos; si no, lanza «Lectura incompleta/no valida».
def leer_seis(valores):
    if valores is None or len(valores) != 6:
        raise RuntimeError("Lectura incompleta")
    if not all(math.isfinite(v) for v in valores):
        raise RuntimeError("Lectura no valida")
    return list(valores)


# Reintenta (5 x 20 ms) las lecturas vacías que el firmware da tras una orden.
def leer_con_reintentos(leer, esperar=sleep, intentos=5, pausa=.02):
    """Lee seis valores. El firmware devuelve a veces una respuesta vacía justo después de una orden: se repite la
    lectura hasta `intentos` veces seguidas (unos 0,1 s); una lectura vacía persistente sigue siendo un error."""
    for k in range(intentos):
        try:
            return leer_seis(leer())
        except RuntimeError as e:
            if str(e) != "Lectura incompleta" or k == intentos - 1:
                raise
            esperar(pausa)


# Antes de mover: servos activos, brazo y pinza quietos y pinza abierta (lectura 95-100).
def comprobar_inicio(brazo, exigir_pinza_abierta=True):
    if brazo.mc.is_all_servo_enable() != 1:
        raise RuntimeError("Servos no habilitados")
    if brazo.mc.is_moving() != 0:
        raise RuntimeError("Brazo no esta en reposo")
    if brazo.mc.is_gripper_moving() != 0:
        raise RuntimeError("Pinza no esta en reposo")
    pinza = brazo.leer_pinza()
    if exigir_pinza_abierta and (pinza is None or not 95 <= pinza <= 100):
        raise RuntimeError("Pinza abierta no confirmada")


# Rechaza si alguna articulación queda a menos de `margen` grados de su límite.
def comprobar_limites(angulos, limites, margen=MARGEN_LIMITE):
    for j, (valor, (inferior, superior)) in enumerate(zip(angulos, limites), 1):
        if not inferior + margen <= valor <= superior - margen:
            raise RuntimeError(f"Margen articular insuficiente en la articulación {j}")


# Ordena el movimiento y mide cuándo arranca y cuándo queda quieta; `referencia`: ángulos antes de mover.
def mover(brazo, joint, objetivo, velocidad, referencia, plazo=8., reloj=monotonic, esperar=sleep, periodo=0.,
          estables=3, tol_estable=.1, tol_otros=1.):  # estables: lecturas quietas seguidas; tol_estable: ° para ‘quieto’; tol_otros: ° máx. que puede moverse otra articulación
    """Envía la orden y muestrea hasta que la articulación queda quieta (sin exigir llegar: eso se evalúa aparte).

    Devuelve tiempos desde la orden: t_inicio_mov_s (primer cambio o bandera de movimiento) y t_reposo_s (primera
    lectura de la racha final quieta). Detiene el brazo y lanza RuntimeError si otra articulación se mueve más de
    tol_otros o si vence el plazo."""
    # índice 0-based de la articulación
    i = joint - 1
    t0 = reloj()
    brazo.mc.send_angle(joint, objetivo, velocidad)
    # inicio: primer movimiento; racha: lecturas quietas consecutivas; instantes: sellos de tiempo
    inicio, racha, instantes = None, [], []
    try:
        while reloj() - t0 < plazo:
            t = reloj() - t0
            instantes.append(t)
            q = leer_con_reintentos(brazo.leer_angulos, esperar)
            mov = brazo.mc.is_moving()
            for _ in range(4):                      # `is_moving` también devuelve -1 justo tras una orden
                if mov in (0, 1):
                    break
                esperar(.02)
                mov = brazo.mc.is_moving()
            if mov not in (0, 1):
                raise RuntimeError("Estado de movimiento invalido")
            # cuánto se movió la articulación más inestable que no es la ordenada
            otros = max(abs(q[j] - referencia[j]) for j in range(6) if j != i)
            if otros > tol_otros:
                raise RuntimeError("Movimiento inesperado en otras articulaciones")
            if inicio is None and (mov == 1 or abs(q[i] - referencia[i]) > tol_estable):
                inicio = t
            if mov == 0 and inicio is not None and (not racha or abs(q[i] - racha[0][1]) <= tol_estable):
                racha.append((t, q[i], q))
            else:
                racha = []
            if len(racha) >= estables:
                pasos = [b - a for a, b in zip(instantes, instantes[1:])]
                return {"t_inicio_mov_s": inicio, "t_reposo_s": racha[0][0], "angulos": racha[-1][2], "otros_max_deg": otros,
                        "resolucion_s": median(pasos) if pasos else None}
            esperar(periodo)
    except BaseException:
        brazo.detener()
        raise
    brazo.detener()
    raise RuntimeError("La articulación no quedó quieta dentro del plazo")


# Ida y vuelta entre el ángulo inicial y el objetivo, por velocidad y repetición; `mover_` se inyecta en pruebas.
def serie(brazo, joint, delta, velocidades, repeticiones, tolerancia, limites, escribir, mover_=mover):
    """Ida y vuelta entre el ángulo inicial y el objetivo; una fila por movimiento. Devuelve las filas."""
    i = joint - 1
    q0 = leer_seis(brazo.leer_angulos())
    objetivo = list(q0)
    objetivo[i] = round(q0[i] + delta, 2)
    comprobar_limites(q0, limites)
    comprobar_limites(objetivo, limites)
    filas, ciclo = [], 0
    for v in velocidades:
        for _ in range(repeticiones):
            ciclo += 1
            for sentido, meta in (("ida", objetivo[i]), ("vuelta", q0[i])):
                antes = leer_seis(brazo.leer_angulos())
                r = mover_(brazo, joint, meta, v, antes)
                final = r["angulos"][i]
                fila = {"ciclo": ciclo, "joint": joint, "velocidad": v, "sentido": sentido, "inicial_deg": antes[i],
                        "objetivo_deg": meta, "final_deg": final, "delta_solicitado_deg": round(meta - antes[i], 3),
                        "delta_real_deg": round(final - antes[i], 3), "error_deg": round(final - meta, 3),
                        "t_inicio_mov_s": r["t_inicio_mov_s"], "t_reposo_s": r["t_reposo_s"], "resolucion_s": r["resolucion_s"],
                        "llegada": abs(final - meta) <= tolerancia, "otros_max_deg": round(r["otros_max_deg"], 3),
                        "angulos_finales": json.dumps(r["angulos"]), "coords_finales": json.dumps(brazo.leer_coords())}
                escribir(fila)
                filas.append(fila)
    return filas


# Por velocidad y sentido: error medio (sesgo), repetibilidad, velocidad efectiva y llegadas.
def resumir(filas, tolerancia):
    """Por velocidad y sentido: error medio (sesgo), repetibilidad (desviación del ángulo final) y velocidad media."""
    grupos = {}
    for f in filas:
        grupos.setdefault((int(f["velocidad"]), f["sentido"]), []).append(f)
    salida = {}
    for (v, s), g in sorted(grupos.items()):
        errores = [float(f["error_deg"]) for f in g]
        finales = [float(f["final_deg"]) for f in g]
        rapidez = [abs(float(f["delta_real_deg"])) / (float(f["t_reposo_s"]) - float(f["t_inicio_mov_s"]))
                   for f in g if float(f["t_reposo_s"]) > float(f["t_inicio_mov_s"])]
        salida[f"v{v}_{s}"] = {"n": len(g), "error_medio_deg": mean(errores), "error_max_abs_deg": max(map(abs, errores)),
                                "repetibilidad_deg": pstdev(finales) if len(finales) > 1 else 0.,
                                "t_reposo_mediana_s": median(float(f["t_reposo_s"]) for f in g),
                                "velocidad_media_deg_s": median(rapidez) if rapidez else None,
                                "resolucion_s": median(float(f["resolucion_s"]) for f in g if f["resolucion_s"] not in ("", None)),
                                "llegadas": sum(str(f["llegada"]) == "True" for f in g)}
    todos = [abs(float(f["error_deg"])) for f in filas]
    return {"tolerancia_deg": tolerancia, "grupos": salida,
            "tolerancia_minima_observada_deg": max(todos) if todos else None,
            "nota": "Los tiempos tienen la resolución de una lectura (resolucion_s): en movimientos cortos la velocidad media sale subestimada. La tolerancia de confirmación debe cubrir el error máximo observado con margen; el sesgo constante puede compensarse en la orden."}


# CLI: valida argumentos, confirma con SI y escribe CSV/JSON nuevos (nunca sobrescribe).
def main(argv=None, pedir=input, abrir=abrir_brazo):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--joint", type=int, choices=range(1, 7), required=True)
    p.add_argument("--delta", type=float, required=True)
    p.add_argument("--velocidad", type=int, default=5)
    p.add_argument("--velocidades", type=int, nargs="+", help="J07: barrido de velocidades")
    p.add_argument("--repeticiones", type=int, default=1, help="J06: ciclos ida y vuelta")
    p.add_argument("--tolerancia", type=float, default=1.0, help="J08: error aceptado para contar llegada (°)")
    p.add_argument("--amplio", action="store_true", help=f"autoriza |delta| > {DELTA_LIBRE:g}° (hasta 30°)")
    p.add_argument("--permitir-hasta", type=int, help=f"autoriza velocidades > {VELOCIDAD_LIBRE}")
    p.add_argument("--sin-pinza-abierta", action="store_true", help="no exige la pinza abierta al empezar")
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--zona-segura", action="store_true")
    p.add_argument("--salida", type=Path, required=True, help="JSON de resumen; el CSV va al lado con el mismo nombre")
    args = p.parse_args(argv)
    if not args.zona_segura:
        p.error("Se requiere --zona-segura")
    # --amplio autoriza hasta 30° por movimiento
    tope_delta = 30. if args.amplio else DELTA_LIBRE
    if not math.isfinite(args.delta) or not 1 <= abs(args.delta) <= tope_delta:
        p.error(f"Desplazamiento experimental limitado a 1–{tope_delta:g} grados")
    datos = json.loads(args.config.read_text(encoding="utf-8"))
    tope_v = args.permitir_hasta or VELOCIDAD_LIBRE
    if tope_v > min(100, datos.get("velocidad_max", 100)):
        p.error("--permitir-hasta supera velocidad_max de jetcobot.json")
    velocidades = args.velocidades or [args.velocidad]
    if not all(1 <= v <= tope_v for v in velocidades):
        p.error(f"Velocidad experimental limitada a {tope_v}")
    if not 1 <= args.repeticiones <= 20 or not 0 < args.tolerancia <= 5:
        p.error("Repeticiones entre 1 y 20; tolerancia entre 0 y 5°")
    csv_ruta = args.salida.with_suffix(".csv")
    if args.salida.exists() or csv_ruta.exists():
        p.error("El registro ya existe")

    brazo = abrir(datos)
    try:
        comprobar_inicio(brazo, not args.sin_pinza_abierta)
        q0 = leer_seis(brazo.leer_angulos())
        print("Articulaciones iniciales:", q0)
        print(f"Articulación {args.joint}: {args.delta:+g}° ida y vuelta, velocidades {velocidades}, "
              f"{args.repeticiones} repeticiones → {2 * args.repeticiones * len(velocidades)} movimientos")
        if pedir("Trayectoria despejada y autorizada [SI/no]: ").strip() != "SI":
            raise RuntimeError("Ensayo cancelado")
        comprobar_inicio(brazo, not args.sin_pinza_abierta)
        if max(abs(a - b) for a, b in zip(leer_seis(brazo.leer_angulos()), q0)) > .5:
            raise RuntimeError("La posicion inicial cambio")
        csv_ruta.parent.mkdir(parents=True, exist_ok=True)
        with csv_ruta.open("x", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=CAMPOS)
            w.writeheader()

            def escribir(fila):
                w.writerow(fila)
                f.flush()
                print(f"  {fila['sentido']:6s} v{fila['velocidad']}: final {fila['final_deg']:.2f}° error {fila['error_deg']:+.2f}° "
                      f"reposo {fila['t_reposo_s']:.2f} s")
            filas = serie(brazo, args.joint, args.delta, velocidades, args.repeticiones, args.tolerancia,
                          datos["limites_articulares_deg"], escribir)
    finally:
        brazo.mc.close()
    resumen = {"ensayo": "J05-J08", "joint": args.joint, "delta_deg": args.delta, "velocidades": velocidades,
               "repeticiones": args.repeticiones, "csv": str(csv_ruta), **resumir(filas, args.tolerancia)}
    resumen["confirmacion_visual"] = pedir("Movimientos esperados confirmados visualmente [SI/no]: ").strip() == "SI"
    with args.salida.open("x", encoding="utf-8") as f:
        json.dump(resumen, f, indent=2, ensure_ascii=False)
    print(json.dumps(resumen["grupos"], indent=2))
    return 0 if resumen["confirmacion_visual"] else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, OSError, ValueError, KeyboardInterrupt) as e:
        raise SystemExit("Ensayo interrumpido: " + str(e))
