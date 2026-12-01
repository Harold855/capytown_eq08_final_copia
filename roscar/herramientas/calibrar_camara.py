"""Calibración física de la cámara del ROSCar 1 con un tablero de ajedrez: captura guiada y cálculo de K y distorsión."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from .preflight import completar_vision

MIN_IMAGENES, RMS_MAX_PX = 10, .5


def esquinas(gris, tablero):
    """Esquinas interiores refinadas del tablero, o None si no se ve completo."""
    ok, c = cv2.findChessboardCorners(gris, tablero, cv2.CALIB_CB_ADAPTIVE_THRESH | cv2.CALIB_CB_NORMALIZE_IMAGE)
    if not ok:
        return None
    return cv2.cornerSubPix(gris, c, (11, 11), (-1, -1), (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 1e-3))


def cobertura(puntos, tamano, celdas=3):
    """Celdas de una rejilla celdas×celdas de la imagen cuyo centro de tablero cayó en ellas."""
    ocupadas = set()
    for p in puntos:
        c = p.reshape(-1, 2).mean(axis=0)
        ocupadas.add((min(celdas - 1, int(c[0] / tamano[0] * celdas)), min(celdas - 1, int(c[1] / tamano[1] * celdas))))
    return len(ocupadas), celdas * celdas


def calibrar(imagenes, tablero, cuadro_m):
    """imagenes: lista de arreglos en gris con el mismo tamaño. Devuelve K, dist, rms y errores por imagen."""
    if not imagenes or any(i.shape != imagenes[0].shape for i in imagenes):
        raise ValueError("Se necesitan imágenes de la misma resolución")
    alto, ancho = imagenes[0].shape[:2]
    objeto = np.zeros((tablero[0] * tablero[1], 3), np.float32)
    objeto[:, :2] = np.mgrid[0:tablero[0], 0:tablero[1]].T.reshape(-1, 2) * cuadro_m
    puntos, usadas, descartadas = [], [], []
    for i, img in enumerate(imagenes):
        e = esquinas(img, tablero)
        if e is None:
            descartadas.append(i)
        else:
            puntos.append(e)
            usadas.append(i)
    if len(puntos) < MIN_IMAGENES:
        raise ValueError(f"Solo {len(puntos)} imágenes con el tablero completo; se necesitan {MIN_IMAGENES} o más")
    rms, K, dist, rvecs, tvecs = cv2.calibrateCamera([objeto] * len(puntos), puntos, (ancho, alto), None, None)
    errores = []
    for o, p, r, t in zip([objeto] * len(puntos), puntos, rvecs, tvecs):
        proy, _ = cv2.projectPoints(o, r, t, K, dist)
        errores.append(float(np.sqrt(np.mean(np.sum((proy.reshape(-1, 2) - p.reshape(-1, 2)) ** 2, axis=1)))))
    return {"K": K.tolist(), "dist": dist.reshape(-1).tolist(), "tamano_px": [ancho, alto], "rms_px": float(rms),
            "errores_px": errores, "usadas": usadas, "descartadas": descartadas,
            "cobertura": cobertura(puntos, (ancho, alto))}


def veredicto(r):
    avisos = []
    if r["rms_px"] > RMS_MAX_PX:
        avisos.append(f"RMS {r['rms_px']:.2f} px > {RMS_MAX_PX} px: repetir con tablero plano, rígido y bien enfocado")
    peor = max(r["errores_px"])
    if peor > 2 * max(r["rms_px"], .1):
        avisos.append(f"la imagen {r['usadas'][r['errores_px'].index(peor)]} tiene {peor:.2f} px: descartarla y recalcular")
    celdas, total = r["cobertura"]
    if celdas < 6:
        avisos.append(f"el tablero solo cubrió {celdas} de {total} zonas: acercarlo a los bordes y a las esquinas")
    return avisos


def cargar(carpeta):
    rutas = sorted(p for p in Path(carpeta).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    imgs = [cv2.imread(str(p), cv2.IMREAD_GRAYSCALE) for p in rutas]
    if any(i is None for i in imgs):
        raise ValueError("Hay archivos de imagen ilegibles en la carpeta")
    return rutas, imgs


def tablero_arg(texto):
    c, f = texto.lower().split("x")
    return int(c), int(f)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="modo", required=True)
    cap = sub.add_parser("capturar", help="guarda un cuadro con cada Enter si ve el tablero completo")
    cap.add_argument("--salida", type=Path, required=True)
    cap.add_argument("--conexion", type=Path, default=Path("configuracion/ros.json"))
    cal = sub.add_parser("calibrar", help="calcula K y distorsión desde una carpeta de imágenes")
    cal.add_argument("--imagenes", type=Path, required=True)
    cal.add_argument("--vision", type=Path, default=Path("configuracion/vision.json"))
    cal.add_argument("--escribir-vision", action="store_true")
    cal.add_argument("--forzar", action="store_true")
    for s in (cap, cal):
        s.add_argument("--tablero", type=tablero_arg, default=(9, 6), help="esquinas interiores COLSxFILAS")
    cal.add_argument("--cuadro-mm", type=float, required=True, help="lado real medido de un cuadro")
    a = p.parse_args(argv)
    if a.modo == "calibrar":
        _, imagenes = cargar(a.imagenes)
        try:
            r = calibrar(imagenes, a.tablero, a.cuadro_mm / 1000.)
        except ValueError as error:
            p.error(str(error))
        print(f"{len(r['usadas'])} imágenes usadas, {len(r['descartadas'])} descartadas; RMS {r['rms_px']:.3f} px")
        print(f"fx={r['K'][0][0]:.1f} fy={r['K'][1][1]:.1f} cx={r['K'][0][2]:.1f} cy={r['K'][1][2]:.1f}  {r['tamano_px'][0]}x{r['tamano_px'][1]}")
        avisos = veredicto(r)
        for aviso in avisos:
            print("ATENCIÓN:", aviso)
        if a.escribir_vision and not avisos:
            print("vision.json actualizado:", ", ".join(completar_vision(a.vision, {k: r[k] for k in ("K", "dist", "tamano_px")}, a.forzar)) or "nada")
        elif a.escribir_vision:
            print("No se escribió vision.json: resolver primero los avisos")
        return 1 if avisos else 0
    conexion = json.loads(a.conexion.read_text(encoding="utf-8"))
    if not conexion["imagen"]:
        p.error("Completar el tópico imagen en ros.json")
    from ._nodo import abrir_imagenes
    a.salida.mkdir(parents=True, exist_ok=True)
    siguiente_imagen, cerrar = abrir_imagenes(conexion["imagen"], "calibrar_camara_roscar1")
    guardadas = []
    try:
        while input(f"[{len(guardadas)} guardadas] Enter para capturar, q para terminar: ").strip() != "q":
            gris = siguiente_imagen()
            if esquinas(gris, a.tablero) is None:
                print("   no se ve el tablero completo; no se guardó")
                continue
            cv2.imwrite(str(a.salida / f"calibracion_{len(guardadas):03d}.png"), gris)
            guardadas.append(gris)
            print("   guardada; zonas cubiertas:", "{}/{}".format(*cobertura([esquinas(g, a.tablero) for g in guardadas], gris.shape[1::-1])))
    finally:
        cerrar()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
