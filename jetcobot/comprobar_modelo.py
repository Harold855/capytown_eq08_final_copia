"""Compara el modelo de MoveIt (URDF, TCP, base) con las coordenadas que informa el firmware, en 8+ poses."""
import argparse
from datetime import datetime
import hashlib  # huella de los JSON de configuración
import json
from math import acos, degrees, hypot, radians  # ángulo entre cuaterniones y distancias
from pathlib import Path
from statistics import mean, pstdev  # error medio y dispersión

from app_equipo.geometria import Punto  # pose en metros y grados
from .brazo import abrir_brazo, cargar_config
from .seguridad import protegido
from .moveit import abrir_moveit, cuaternion  # FK de MoveIt (/compute_fk) y conversión a cuaternión

# mínimo de poses para concluir
MIN_POSES = 8
VARIACION_MIN_DEG = 15.     # cada articulación debe moverse al menos esto entre las poses
QUIETO_DEG = .3             # dos lecturas seguidas del mismo ángulo no deben diferir más que esto


# Diferencia de orientación entre dos cuaterniones.
def angulo_entre(q1, q2):
    """Ángulo, en grados, de la rotación que lleva el cuaternión q1 a q2."""
    d = abs(sum(a * b for a, b in zip(q1, q2)))
    return degrees(2 * acos(min(1., d)))


# SHA-256 de los archivos: si cambian, la comprobación deja de valer.
def huella(*rutas):
    """Hash de los archivos de configuración: si cambian, la comprobación deja de valer."""
    h = hashlib.sha256()
    for r in rutas:
        h.update(Path(r).read_bytes())
    return h.hexdigest()


# Una pose: firmware frente a modelo (error de posición y de orientación).
def muestra(angulos_deg, coords_mm_deg, fk, inclinacion):
    """Una pose: lo que dice el firmware frente a lo que calcula el modelo para los mismos ángulos."""
    (fx, fy, fz), q_modelo = fk([radians(a) for a in angulos_deg])
    x, y, z, rx, ry, rz = coords_mm_deg
    q_firmware = cuaternion(Punto(x / 1000, y / 1000, z / 1000, rz, rx, ry), inclinacion)
    delta = [fx * 1000 - x, fy * 1000 - y, fz * 1000 - z]     # modelo − firmware, en mm
    return {"angulos_deg": list(angulos_deg), "firmware_mm_deg": list(coords_mm_deg),
            "modelo_mm": [fx * 1000, fy * 1000, fz * 1000], "delta_mm": delta,
            "error_pos_mm": hypot(*delta), "error_ang_deg": angulo_entre(q_firmware, q_modelo)}


# Diagnóstico: error constante (TCP/base), variable (longitudes/offsets) o de convención de ángulos.
def evaluar(muestras, tol_mm, tol_deg):
    """Resume y diagnostica: error constante (calibración de TCP o base) o variable (convención o modelo)."""
    if not muestras:
        raise ValueError("Sin poses")
    pos, ang = [m["error_pos_mm"] for m in muestras], [m["error_ang_deg"] for m in muestras]
    offset = [mean(m["delta_mm"][i] for m in muestras) for i in range(3)]
    dispersion = max(pstdev([m["delta_mm"][i] for m in muestras]) for i in range(3)) if len(muestras) > 1 else 0.
    rangos = [max(m["angulos_deg"][j] for m in muestras) - min(m["angulos_deg"][j] for m in muestras) for j in range(6)]
    r = {"n": len(muestras), "pos_max_mm": max(pos), "pos_media_mm": mean(pos), "ang_max_deg": max(ang),
         "ang_media_deg": mean(ang), "desfase_mm": offset, "dispersion_mm": dispersion, "rango_articular_deg": rangos,
         "tol_mm": tol_mm, "tol_deg": tol_deg}
    avisos = []
    if len(muestras) < MIN_POSES:
        avisos.append(f"solo {len(muestras)} poses: se necesitan al menos {MIN_POSES}")
    quietas = [j + 1 for j, v in enumerate(rangos) if v < VARIACION_MIN_DEG]
    if quietas:
        avisos.append(f"las articulaciones {quietas} casi no se movieron entre poses (< {VARIACION_MIN_DEG:g}°): el modelo no queda comprobado en ellas")
    ok_error = r["pos_max_mm"] <= tol_mm and r["ang_max_deg"] <= tol_deg
    if not ok_error:
        if dispersion <= max(tol_mm / 2, 1.) and hypot(*offset) > tol_mm:
            avisos.append(f"el modelo está desplazado de forma casi constante {[round(v, 1) for v in offset]} mm: revisar el TCP o el marco base del URDF")
        elif r["ang_max_deg"] > tol_deg and r["pos_max_mm"] <= tol_mm:
            avisos.append("la posición coincide pero la orientación no: probable convención distinta de rx, ry, rz")
        else:
            avisos.append("el error varía de una pose a otra: revisar longitudes, offsets de articulación o el URDF")
    r["avisos"] = avisos
    r["ok"] = ok_error and len(muestras) >= MIN_POSES and not quietas
    return r


# Pide n poses al operador y lee dos veces para asegurar que el brazo está quieto.
def capturar(leer, pedir, fk, inclinacion, n, avisar=print):
    """Pide n poses al operador (a mano o con otra herramienta), lee dos veces para asegurar que el brazo está quieto."""
    muestras = []
    while len(muestras) < n:
        texto = pedir(f"[{len(muestras)}/{n}] coloca el brazo en una pose nueva y variada; Enter para leer, q para terminar: ").strip()
        if texto == "q":
            break
        a, c = leer()
        b, _ = leer()
        if a is None or c is None or b is None:
            avisar("   no se pudieron leer ángulos y coordenadas: no se guardó")
            continue
        if max(abs(x - y) for x, y in zip(a, b)) > QUIETO_DEG:
            avisar("   el brazo se movió entre las dos lecturas: no se guardó")
            continue
        try:
            m = muestra(a, c, fk, inclinacion)
        except (ValueError, TimeoutError, RuntimeError) as error:
            avisar(f"   MoveIt no pudo calcular la pose: {error}")
            continue
        muestras.append(m)
        avisar(f"   error del modelo: {m['error_pos_mm']:.1f} mm, {m['error_ang_deg']:.2f}°")
    return muestras


# (ok, motivo): ¿existe la comprobación, pasó y es de estas mismas configuraciones?
def modelo_valido(informe, moveit_json, jetcobot_json):
    """(ok, motivo): la comprobación existe, pasó y se hizo con estas mismas configuraciones."""
    informe = Path(informe)
    if not informe.is_file():
        return False, f"falta {informe}: ejecutar python -m jetcobot.comprobar_modelo"
    datos = json.loads(informe.read_text(encoding="utf-8"))
    if datos.get("ok") is not True:
        return False, "la última comprobación del modelo no pasó"
    if datos.get("huella") != huella(moveit_json, jetcobot_json):
        return False, "moveit.json o jetcobot.json cambiaron después de comprobar el modelo: repetir la comprobación"
    return True, ""


# CLI: captura, evalúa y guarda experimentos/modelo_moveit.json; --analizar reevalúa sin brazo.
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--moveit", type=Path, default=Path("configuracion/moveit.json"))
    p.add_argument("--salida", type=Path, default=Path("experimentos/modelo_moveit.json"))
    p.add_argument("-n", type=int, default=10, help="poses a comparar (mínimo 8)")
    p.add_argument("--puerto")
    p.add_argument("--baudios", type=int)
    p.add_argument("--analizar", type=Path, help="reevalúa un informe guardado sin brazo ni MoveIt")
    a = p.parse_args(argv)
    try:
        cfg, cdatos = cargar_config(a.config)
    except ValueError as error:
        p.error(str(error))
    tol_mm, tol_deg = cfg.tolerancia_pos_mm, cfg.tolerancia_ang_deg
    if a.analizar:
        r = evaluar(json.loads(a.analizar.read_text(encoding="utf-8"))["muestras"], tol_mm, tol_deg)
        imprimir(r)
        return 0 if r["ok"] else 1
    if a.n < MIN_POSES:
        p.error(f"Comparar al menos {MIN_POSES} poses")
    opciones = json.loads(a.moveit.read_text(encoding="utf-8"))
    try:
        brazo = abrir_brazo(cdatos, a.puerto, a.baudios)
        with protegido(brazo, parar=False), abrir_moveit(opciones, cfg.inclinacion_deg) as plan:
            import time
            escena = plan.leer_escena(time.monotonic() + plan.plazo, None)
            fk = lambda q: plan.fk_tcp(escena, q, time.monotonic() + plan.plazo)
            muestras = capturar(lambda: (brazo.leer_angulos(), brazo.leer_coords()), input, fk, cfg.inclinacion_deg, a.n)
    except (ValueError, RuntimeError, ImportError, OSError, KeyError, TimeoutError) as error:
        p.error(str(error))
    if not muestras:
        p.error("Ninguna pose comparada")
    r = evaluar(muestras, tol_mm, tol_deg)
    a.salida.parent.mkdir(parents=True, exist_ok=True)
    a.salida.write_text(json.dumps({**r, "hora": datetime.now().isoformat(timespec="seconds"),
                                    "huella": huella(a.moveit, a.config), "muestras": muestras}, indent=2), encoding="utf-8")
    imprimir(r)
    return 0 if r["ok"] else 1


# Resumen del diagnóstico.
def imprimir(r):
    print(f"{r['n']} poses: posición máx {r['pos_max_mm']:.1f} mm (media {r['pos_media_mm']:.1f}), orientación máx {r['ang_max_deg']:.2f}° "
          f"(media {r['ang_media_deg']:.2f}); tolerancias {r['tol_mm']:g} mm y {r['tol_deg']:g}°")
    print("desfase medio modelo − firmware [mm]:", [round(v, 2) for v in r["desfase_mm"]], f"· dispersión {r['dispersion_mm']:.2f} mm")
    for aviso in r["avisos"]:
        print("ATENCIÓN:", aviso)
    print("modelo:", "coincide con el firmware" if r["ok"] else "NO validado")


if __name__ == "__main__":
    raise SystemExit(main())
