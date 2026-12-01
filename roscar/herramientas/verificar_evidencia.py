"""Comprueba la evidencia de una tanda: un video por vuelta, bag completo y los cinco CSV."""
import argparse
import csv
import json
from pathlib import Path
import sqlite3

from roscar.registro import ARCHIVOS

MIN_ANCHO, MIN_ALTO, MIN_FPS = 640, 480, 15.
HOLGURA_S = 5.   # el video puede quedarse corto respecto a la vuelta como máximo esto
BAG_REQUERIDOS = ("/odom", "/cmd_vel", "/tf", "/imu", "/battery_state", "/pit/medicion", "/pit/calibracion", "/tag/pose")


def leer_csv(ruta):
    with ruta.open(encoding="utf-8", newline="") as archivo:
        lector = csv.DictReader(archivo)
        filas = list(lector)
        return lector.fieldnames, filas


def revisar_csv(carpeta, sensores_hz=10.):
    errores, filas = [], {}
    for nombre, campos in ARCHIVOS.items():
        ruta = carpeta / nombre
        if not ruta.is_file():
            errores.append(f"{nombre}: falta el archivo")
            continue
        cabecera, filas[nombre] = leer_csv(ruta)
        if cabecera != list(campos):
            errores.append(f"{nombre}: encabezado distinto del esperado")
    for nombre in ("vueltas.csv", "pits.csv", "mensajes.csv", "sensores.csv"):  # intervenciones puede estar vacío: 0 es un resultado
        if nombre in filas and not filas[nombre]:
            errores.append(f"{nombre}: sin filas")
    sensores = filas.get("sensores.csv", [])
    if len(sensores) >= 2:
        ts = [float(f["ts"]) for f in sensores]
        hz = (len(ts) - 1) / (ts[-1] - ts[0]) if ts[-1] > ts[0] else 0.
        if hz < .8 * sensores_hz:
            errores.append(f"sensores.csv: {hz:.1f} Hz, se piden {sensores_hz:g} Hz")
    for f in filas.get("vueltas.csv", []):
        if f["valida"] == "True" and sum(1 for p in filas.get("pits.csv", []) if p["vuelta"] == f["vuelta"] and p["error"] == "" and p["pieza_dejo"] + p["pieza_trae"] != "") < 4:
            errores.append(f"vueltas.csv: la vuelta {f['vuelta']} es válida pero pits.csv no tiene sus 4 pits completos")
    return errores, filas


def revisar_video(ruta, duracion_s, min_ancho=MIN_ANCHO, min_alto=MIN_ALTO, min_fps=MIN_FPS):
    import cv2
    c = cv2.VideoCapture(str(ruta))
    try:
        if not c.isOpened():
            return [f"{ruta.name}: no se puede abrir"]
        cuadros, fps = int(c.get(cv2.CAP_PROP_FRAME_COUNT)), c.get(cv2.CAP_PROP_FPS)
        ancho, alto = int(c.get(cv2.CAP_PROP_FRAME_WIDTH)), int(c.get(cv2.CAP_PROP_FRAME_HEIGHT))
        errores = []
        if ancho < min_ancho or alto < min_alto:
            errores.append(f"{ruta.name}: {ancho}x{alto}, se pide {min_ancho}x{min_alto}")
        if fps < min_fps - .5:
            errores.append(f"{ruta.name}: {fps:.1f} fps, se piden {min_fps:g}")
        if cuadros <= 0 or not c.read()[0]:
            return errores + [f"{ruta.name}: sin imágenes legibles"]
        c.set(cv2.CAP_PROP_POS_FRAMES, cuadros - 1)
        if not c.read()[0]:
            errores.append(f"{ruta.name}: el final del archivo no se puede leer (grabación truncada)")
        if fps > 0 and cuadros / fps < duracion_s - HOLGURA_S:
            errores.append(f"{ruta.name}: dura {cuadros / fps:.1f} s y la vuelta {duracion_s:.1f} s")
        return errores
    finally:
        c.release()


def contar_bag(carpeta):
    """Mensajes por tópico leídos del SQLite (no se fía de metadata.yaml, que puede mentir con bags vacíos)."""
    cuentas = {}
    for db in sorted(carpeta.glob("*.db3")):
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            for nombre, n in con.execute("select t.name, count(m.id) from topics t left join messages m on m.topic_id = t.id group by t.id"):
                cuentas[nombre] = cuentas.get(nombre, 0) + n
        finally:
            con.close()
    return cuentas


def revisar_bag(carpeta, requeridos=BAG_REQUERIDOS):
    if not carpeta.is_dir():
        return [f"{carpeta.name}: falta la carpeta del bag"]
    errores = []
    if not (carpeta / "metadata.yaml").is_file():
        errores.append("bag: falta metadata.yaml (la grabación no se cerró)")
    try:
        cuentas = contar_bag(carpeta)
    except sqlite3.Error as error:
        return errores + [f"bag: base ilegible ({error})"]
    if not cuentas:
        return errores + ["bag: sin base .db3 (¿formato mcap? revisar con ros2 bag info)"]
    for t in requeridos:
        if cuentas.get(t, 0) == 0:
            errores.append(f"bag: {t} {'no está' if t not in cuentas else 'tiene 0 mensajes'}")
    return errores


def revisar(carpeta, con_video=True, con_bag=True, requeridos=BAG_REQUERIDOS, sensores_hz=10.):
    carpeta = Path(carpeta)
    errores, filas = revisar_csv(carpeta, sensores_hz)
    if con_video:
        for f in filas.get("vueltas.csv", []):
            ruta = carpeta / "videos" / f"lap{int(f['vuelta']):02d}.mp4"
            errores += revisar_video(ruta, float(f["tiempo_s"] or 0)) if ruta.is_file() else [f"{ruta.name}: falta el video de la vuelta {f['vuelta']}"]
    if con_bag:
        errores += revisar_bag(carpeta / "bags" / "tanda", requeridos)
    return errores


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("carpeta", type=Path)
    p.add_argument("--sin-video", action="store_true")
    p.add_argument("--sin-bag", action="store_true")
    p.add_argument("--evidencia", type=Path, default=Path("configuracion/evidencia.json"))
    p.add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    cfg = json.loads(a.evidencia.read_text(encoding="utf-8"))
    errores = revisar(a.carpeta, not a.sin_video, not a.sin_bag, cfg["bag_topicos"], cfg["sensores_hz"])
    if a.json:
        print(json.dumps({"ok": not errores, "errores": errores}, ensure_ascii=False, indent=2))
    else:
        print("\n".join(f"FALLA {e}" for e in errores) or "evidencia completa")
    return 1 if errores else 0


if __name__ == "__main__":
    raise SystemExit(main())
