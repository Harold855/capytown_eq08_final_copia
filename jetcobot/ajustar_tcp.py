"""Ajuste offline (sin brazo): dónde está en 6_Link el punto que informa el firmware y qué convención usa para rx, ry, rz."""
import argparse
import csv
from datetime import datetime
from itertools import permutations  # prueba los 6 órdenes de ejes (zyx, yzx...)
import json
from math import acos, atan2, degrees
from pathlib import Path

import numpy as np  # álgebra de matrices

from .alcance_nominal import Cadena, rotacion_eje  # Cadena: cinemática directa del URDF

# URDF del fabricante (solo lectura)
URDF = Path("modelo_jetcobot/jetcobot_description/urdf/jetcobot.urdf")
# residuo aceptable del ajuste
TOL_MM, TOL_DEG = 2., 2.
# Pares (ángulos, coordenadas) que se buscan en los registros.
PARES = (("angulos_finales", "coords_finales"), ("angulos_iniciales", "coords_iniciales"),
         ("angulos_deg", "firmware_mm_deg"))


def _par(a, c):
    try:
        a, c = [float(v) for v in a], [float(v) for v in c]
    except (TypeError, ValueError):
        return None
    return (tuple(a), tuple(c)) if len(a) == 6 and len(c) == 6 else None


# Saca los pares ángulos/coordenadas de cualquier JSON/CSV de las herramientas.
def extraer(datos):
    """Pares (ángulos°, coords mm/°) de cualquier JSON de las herramientas del equipo."""
    pares = []
    if isinstance(datos, dict):
        if isinstance(datos.get("angulos"), dict) and isinstance(datos.get("coords"), dict):
            p = _par(datos["angulos"].get("ultima"), datos["coords"].get("ultima"))   # diagnostico
            pares += [p] if p else []
        for ka, kc in PARES:
            if ka in datos and kc in datos:
                p = _par(datos[ka], datos[kc])
                pares += [p] if p else []
        for v in datos.values():
            pares += extraer(v)
    elif isinstance(datos, list):
        for v in datos:
            pares += extraer(v)
    return pares


# Lee las fuentes y junta las muestras.
def cargar(rutas):
    pares = []
    for r in map(Path, rutas):
        if r.suffix == ".csv":
            with r.open(encoding="utf-8", newline="") as f:
                for fila in csv.DictReader(f):
                    if fila.get("angulos_finales") and fila.get("coords_finales") not in (None, "", "null"):
                        p = _par(json.loads(fila["angulos_finales"]), json.loads(fila["coords_finales"]))
                        pares += [p] if p else []
        else:
            pares += extraer(json.loads(r.read_text(encoding="utf-8")))
    unicos = list(dict.fromkeys(pares))   # sin duplicados, en orden
    return [{"angulos_deg": list(a), "coords": list(c)} for a, c in unicos]


# Pose del enlace 6_Link para unos ángulos (grados).
def fk(cadena, q_deg):
    t, i = np.eye(4), 0
    q = np.radians(q_deg)
    for j in cadena.juntas:
        t = t @ j["origen"]
        if j["tipo"] in ("revolute", "continuous"):
            t = t @ rotacion_eje(j["eje"], q[i])
            i += 1
    return t


def _r(eje, g):
    a = np.radians(g)
    c, s = np.cos(a), np.sin(a)
    return {"x": np.array([[1, 0, 0], [0, c, -s], [0, s, c]]), "y": np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]]),
            "z": np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]])}[eje]


# Rotación del firmware según el orden de ejes probado.
def rotacion_firmware(rx, ry, rz, orden):
    """Producto de rotaciones elementales en el orden dado: 'zyx' = Rz(rz)·Ry(ry)·Rx(rx) (el RPY de ROS)."""
    angulos = {"x": rx, "y": ry, "z": rz}
    r = np.eye(3)
    for e in orden:
        r = r @ _r(e, angulos[e])
    return r


# Ángulo entre dos rotaciones.
def angulo_rot(a, b):
    return degrees(acos(np.clip((np.trace(a.T @ b) - 1) / 2, -1, 1)))


# Rotación media (para la rotación fija C entre firmware y enlace).
def promedio_rot(rs):
    u, _, vt = np.linalg.svd(sum(rs))
    m = u @ vt
    if np.linalg.det(m) < 0:
        u[:, -1] *= -1
        m = u @ vt
    return m


# Matriz -> roll, pitch, yaw.
def rpy(r):
    return [degrees(atan2(r[2, 1], r[2, 2])), degrees(-np.arcsin(np.clip(r[2, 0], -1, 1))), degrees(atan2(r[1, 0], r[0, 0]))]


# Mínimos cuadrados: TCP p en 6_Link, desfase b de la base y la convención más constante.
def ajustar(muestras, cadena):
    if not muestras:
        raise ValueError("Sin pares ángulos–coordenadas")
    ts = [fk(cadena, m["angulos_deg"]) for m in muestras]
    y = np.concatenate([np.array(m["coords"][:3]) / 1000 - t[:3, 3] for m, t in zip(muestras, ts)])
    a_tcp = np.vstack([t[:3, :3] for t in ts])
    a_ambos = np.hstack([a_tcp, np.tile(np.eye(3), (len(ts), 1))])
    rango = int(np.linalg.matrix_rank(a_ambos, tol=1e-3))

    def residuos(x, a):
        e = (a @ x - y).reshape(-1, 3) * 1000
        return [float(v) for v in np.linalg.norm(e, axis=1)]
    p = np.linalg.lstsq(a_tcp, y, rcond=None)[0]
    pos = {"solo_tcp": {"tcp_en_enlace_mm": (p * 1000).round(2).tolist(), "residuos_mm": residuos(p, a_tcp)}}
    if rango == 6:
        x = np.linalg.lstsq(a_ambos, y, rcond=None)[0]
        pos["tcp_y_base"] = {"tcp_en_enlace_mm": (x[:3] * 1000).round(2).tolist(),
                             "desfase_base_mm": (x[3:] * 1000).round(2).tolist(), "residuos_mm": residuos(x, a_ambos)}
    convs = []
    for orden in ("".join(o) for o in permutations("xyz")):
        cs = [t[:3, :3].T @ rotacion_firmware(*m["coords"][3:], orden) for m, t in zip(muestras, ts)]
        c = promedio_rot(cs)
        convs.append({"orden": orden, "dispersion_deg": max(angulo_rot(c, ci) for ci in cs),
                      "C_rpy_deg": [round(v, 2) for v in rpy(c)]})
    convs.sort(key=lambda d: d["dispersion_deg"])
    variacion = [float(np.ptp([m["angulos_deg"][j] for m in muestras])) for j in range(6)]
    avisos = []
    if len(muestras) < 8:
        avisos.append(f"solo {len(muestras)} poses distintas: se necesitan al menos 8")
    quietas = [j + 1 for j, v in enumerate(variacion) if v < 15]
    if quietas:
        avisos.append(f"las articulaciones {quietas} variaron menos de 15°: el ajuste no es fiable en ellas")
    if rango < 6:
        avisos.append("con estas poses no se puede separar el TCP de un desfase de la base: se informa solo el TCP")
    if len(convs) > 1 and convs[1]["dispersion_deg"] - convs[0]["dispersion_deg"] < 2:
        avisos.append("las poses no distinguen la convención de ángulos (varias quedan casi igual de bien)")
    mejor_pos = pos.get("tcp_y_base", pos["solo_tcp"])
    ok = (not avisos and max(mejor_pos["residuos_mm"]) <= TOL_MM and convs[0]["dispersion_deg"] <= TOL_DEG)
    c = convs[0]
    return {"n": len(muestras), "rango": rango, "variacion_articular_deg": [round(v, 2) for v in variacion],
            "posicion": pos, "convenciones": convs, "avisos": avisos, "ok": ok,
            "enlace_fijo": {"xyz_m": [round(v / 1000, 5) for v in mejor_pos["tcp_en_enlace_mm"]],
                            "rpy_rad": [round(np.radians(v), 5) for v in c["C_rpy_deg"]], "orden_firmware": c["orden"]}}


# Texto URDF para una COPIA del modelo (nunca el del fabricante).
def fragmento_urdf(enlace_fijo, padre, nombre="tcp_firmware"):
    """URDF del punto de referencia del firmware como enlace fijo hijo de `padre` (para el `tcp` de moveit.json)."""
    xyz, rpy = (" ".join(f"{round(v, 5) + 0.:.5f}" for v in enlace_fijo[k]) for k in ("xyz_m", "rpy_rad"))
    return (f'<link name="{nombre}"/>\n<joint name="{nombre}_joint" type="fixed">\n  <parent link="{padre}"/>\n'
            f'  <child link="{nombre}"/>\n  <origin xyz="{xyz}" rpy="{rpy}"/>\n</joint>')


# CLI: imprime TCP, desfase, convención y el fragmento URDF.
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("fuentes", nargs="+", type=Path, help="CSV/JSON con ángulos y coordenadas del brazo")
    p.add_argument("--urdf", type=Path, default=URDF)
    p.add_argument("--base", default="base_link")
    p.add_argument("--enlace", default="6_Link")
    p.add_argument("--salida", type=Path)
    a = p.parse_args(argv)
    try:
        muestras = cargar(a.fuentes)
        r = ajustar(muestras, Cadena(a.urdf, a.base, a.enlace))
    except (ValueError, OSError, KeyError) as error:
        p.error(str(error))
    r.update(fecha=datetime.now().isoformat(timespec="seconds"), urdf=str(a.urdf), enlace=a.enlace,
             fuentes=[str(f) for f in a.fuentes], muestras=muestras)
    pos = r["posicion"].get("tcp_y_base", r["posicion"]["solo_tcp"])
    print(f"{r['n']} poses; variación articular (°): {r['variacion_articular_deg']}")
    print(f"punto del firmware en {a.enlace}: {pos['tcp_en_enlace_mm']} mm; residuo máx {max(pos['residuos_mm']):.2f} mm")
    if "desfase_base_mm" in pos:
        print(f"desfase de la base: {pos['desfase_base_mm']} mm")
    for c in r["convenciones"][:3]:
        print(f"convención {c['orden']}: dispersión {c['dispersion_deg']:.2f}°, C = {c['C_rpy_deg']}° (rpy)")
    for aviso in r["avisos"]:
        print("ATENCIÓN:", aviso)
    print("ajuste:", "válido" if r["ok"] else "NO concluyente")
    if r["ok"]:
        r["urdf_fragmento"] = fragmento_urdf(r["enlace_fijo"], a.enlace)
        print(f"Fragmento URDF (rpy según la convención {r['enlace_fijo']['orden_firmware']}); añadirlo a una copia "
              f"del modelo, no al del fabricante, y poner su enlace en `tcp` de moveit.json:\n{r['urdf_fragmento']}")
    if a.salida:
        a.salida.parent.mkdir(parents=True, exist_ok=True)
        with a.salida.open("x", encoding="utf-8") as f:
            json.dump(r, f, indent=2, ensure_ascii=False)
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
