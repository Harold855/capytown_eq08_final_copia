"""Estudio de alcance con un URDF, sin brazo, sin ROS y sin MoveIt.

Lee la cadena articular de un URDF plano (no xacro), resuelve IK numérica de posición con la
herramienta vertical hacia abajo (giro de muñeca libre) y dice si cada punto de la cuna es
alcanzable dentro de los límites articulares del modelo.

Es un FILTRO PREVIO del modelo, no una prueba del brazo real: no comprueba colisiones de los
eslabones, ni trayectorias, ni la calibración del firmware. Eso lo hacen `comprobar_modelo`,
`editor_mesas planificar` y `editor_mesas verificar`.

Geometría de entrada (metros, marco de la base del brazo; z = 0 en la cara de apoyo de la base):
  --dock X Y YAW   origen nominal del carro en la base del brazo (yaw en grados)
  --cuna X Y Z     punto de agarre en el marco del carro
  --tcp L          distancia de la brida al punto de agarre, a lo largo del eje de la herramienta
Sin --dock/--cuna usa la geometría NOMINAL del HTML del reto (no medida). Ver --help.
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from math import cos, degrees, hypot, radians, sin

import numpy as np

# Geometría NOMINAL del HTML (sección 4): NO son mediciones.
#   brazo a la derecha del carro (yaw -90°: la derecha del carro apunta a la base), eje a 29 cm del centro del dock, cuna a 11 cm del centro del carro hacia el brazo
#   (18 cm del eje), cara de la mesa a 15,8 cm del piso y cuna a unos 11 cm del piso.
NOMINAL = {"dock": (0.29, 0.0, -90.0), "cuna": (0.0, -0.11, -0.048)}


def rpy_a_matriz(r, p, y):
    cr, sr, cp, sp, cy, sy = cos(r), sin(r), cos(p), sin(p), cos(y), sin(y)
    return np.array([[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr],
                     [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr],
                     [-sp, cp * sr, cp * cr]])


def homogenea(xyz, rpy):
    t = np.eye(4)
    t[:3, :3] = rpy_a_matriz(*rpy)
    t[:3, 3] = xyz
    return t


def rotacion_eje(eje, q):
    eje = np.asarray(eje, float) / np.linalg.norm(eje)
    k = np.array([[0, -eje[2], eje[1]], [eje[2], 0, -eje[0]], [-eje[1], eje[0], 0]])
    t = np.eye(4)
    t[:3, :3] = np.eye(3) + sin(q) * k + (1 - cos(q)) * k @ k
    return t


def numeros(texto, defecto):
    return [float(v) for v in texto.split()] if texto else defecto


class Cadena:
    """Cadena serie desde `base` hasta `punta` leída del URDF."""

    def __init__(self, ruta, base, punta):
        raiz = ET.parse(ruta).getroot()
        juntas = {}
        for j in raiz.findall("joint"):
            hijo = j.find("child").get("link")
            o, e, lim = j.find("origin"), j.find("axis"), j.find("limit")
            juntas[hijo] = {
                "nombre": j.get("name"), "tipo": j.get("type"), "padre": j.find("parent").get("link"),
                "origen": homogenea(numeros(o.get("xyz") if o is not None else None, [0, 0, 0]),
                                    numeros(o.get("rpy") if o is not None else None, [0, 0, 0])),
                "eje": numeros(e.get("xyz") if e is not None else None, [1, 0, 0]),
                "limite": (float(lim.get("lower")), float(lim.get("upper"))) if lim is not None and lim.get("lower") else None}
        cadena, enlace = [], punta
        while enlace != base:
            if enlace not in juntas:
                raise ValueError(f"No hay cadena de {base} a {punta} en el URDF")
            cadena.append(juntas[enlace])
            enlace = juntas[enlace]["padre"]
        self.juntas = cadena[::-1]
        self.moviles = [j for j in self.juntas if j["tipo"] in ("revolute", "continuous")]
        if len(self.moviles) != 6:
            raise ValueError(f"Se esperaban 6 articulaciones; hay {len(self.moviles)}: {[j['nombre'] for j in self.moviles]}")
        self.inferior = np.array([j["limite"][0] if j["limite"] else -np.pi for j in self.moviles])
        self.superior = np.array([j["limite"][1] if j["limite"] else np.pi for j in self.moviles])

    def fk(self, q, tcp, eje_herramienta="z"):
        t, i = np.eye(4), 0
        for j in self.juntas:
            t = t @ j["origen"]
            if j["tipo"] in ("revolute", "continuous"):
                t = t @ rotacion_eje(j["eje"], q[i])
                i += 1
        signo = -1. if eje_herramienta.startswith("-") else 1.
        eje = signo * t[:3, "xyz".index(eje_herramienta[-1])]
        return t[:3, 3] + tcp * eje, eje

    def ik_vertical(self, objetivo, tcp, intentos=40, iteraciones=200, semilla=0, eje_herramienta="z"):
        """Posición = objetivo y eje de herramienta hacia -z. Devuelve (q, error_m, error_deg) del mejor intento."""
        rng = np.random.default_rng(semilla)
        abajo = np.array([0., 0., -1.])
        mejor = (None, np.inf, np.inf)
        margen = radians(3)
        lo, hi = self.inferior + margen, self.superior - margen

        def residuo(q):
            p, z = self.fk(q, tcp, eje_herramienta)
            return np.concatenate([p - objetivo, 0.1 * (z - abajo)])

        for _ in range(intentos):
            q = rng.uniform(lo, hi)
            for _ in range(iteraciones):
                r = residuo(q)
                if np.linalg.norm(r) < 1e-5:
                    break
                jac = np.empty((6, 6))
                for k in range(6):
                    d = np.zeros(6)
                    d[k] = 1e-6
                    jac[:, k] = (residuo(q + d) - r) / 1e-6
                paso = jac.T @ np.linalg.solve(jac @ jac.T + 1e-4 * np.eye(6), -r)
                q = np.clip(q + paso, lo, hi)
            p, z = self.fk(q, tcp, eje_herramienta)
            e_pos = float(np.linalg.norm(p - objetivo))
            e_ang = degrees(float(np.arccos(np.clip(z @ abajo, -1, 1))))
            if e_pos + e_ang / 1000 < mejor[1] + mejor[2] / 1000:
                mejor = (q, e_pos, e_ang)
            if e_pos < 1e-3 and e_ang < 1:
                break
        return mejor


def cuna_en_base(dock, cuna, dx, dy, dth):
    """Misma composición que app_equipo.geometria.Mesa.cuna: T_B_C = T_B_D · T_D_R · T_R_C."""
    bx, by, byaw = dock
    cx, cy, cz = cuna
    a = radians(dth)
    rx, ry = dx + cx * cos(a) - cy * sin(a), dy + cx * sin(a) + cy * cos(a)
    b = radians(byaw)
    return np.array([bx + rx * cos(b) - ry * sin(b), by + rx * sin(b) + ry * cos(b), cz])


def casos_tolerancia(radio=0.04, angulo=6.0, direcciones=8):
    """Centro, ±4 cm en 8 direcciones (incluye diagonales del círculo) y cada uno con ±6°."""
    casos = [(0., 0., 0.), (0., 0., angulo), (0., 0., -angulo)]
    for k in range(direcciones):
        a = 2 * np.pi * k / direcciones
        dx, dy = radio * cos(a), radio * sin(a)
        casos += [(dx, dy, t) for t in (0., angulo, -angulo)]
    return casos


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("urdf", help="URDF plano (generar con xacro si hace falta)")
    p.add_argument("--base", default=None, help="enlace base (por omisión, la raíz del árbol)")
    p.add_argument("--punta", required=True, help="enlace de la brida, p. ej. joint6_flange")
    p.add_argument("--tcp", type=float, nargs="+", default=[0.10], help="brida→agarre en m; varios valores para barrer")
    p.add_argument("--eje", default="z", choices=("x", "y", "z", "-x", "-y", "-z"),
                   help="eje del enlace --punta que apunta de la brida al agarre")
    p.add_argument("--dock", type=float, nargs=3, metavar=("X", "Y", "YAW"))
    p.add_argument("--cuna", type=float, nargs=3, metavar=("X", "Y", "Z"))
    p.add_argument("--z-base", type=float, default=0.0, help="altura de la cara de apoyo de la base en el marco del URDF")
    p.add_argument("--json", type=argparse.FileType("w"), help="guardar resultados")
    a = p.parse_args(argv)

    if a.base is None:
        raiz = ET.parse(a.urdf).getroot()
        hijos = {j.find("child").get("link") for j in raiz.findall("joint")}
        a.base = next(l.get("name") for l in raiz.findall("link") if l.get("name") not in hijos)
    cadena = Cadena(a.urdf, a.base, a.punta)
    dock = tuple(a.dock) if a.dock else NOMINAL["dock"]
    cuna = tuple(a.cuna) if a.cuna else NOMINAL["cuna"]
    nominal = not (a.dock and a.cuna)
    print(f"URDF {a.urdf}: {a.base} → {a.punta}, articulaciones {[j['nombre'] for j in cadena.moviles]}")
    print(f"dock {dock}, cuna {cuna}{'  (GEOMETRÍA NOMINAL DEL HTML, NO MEDIDA)' if nominal else ''}")
    salida = {"urdf": a.urdf, "base": a.base, "punta": a.punta, "eje_herramienta": a.eje, "dock": dock, "cuna": cuna,
              "geometria_nominal": nominal, "resultados": []}
    fallos = 0
    for tcp in a.tcp:
        print(f"\nTCP {tcp * 1000:.0f} mm bajo la brida")
        for dx, dy, dth in casos_tolerancia():
            objetivo = cuna_en_base(dock, cuna, dx, dy, dth) + np.array([0, 0, a.z_base])
            q, e_pos, e_ang = cadena.ik_vertical(objetivo, tcp, eje_herramienta=a.eje)
            ok = e_pos < 1e-3 and e_ang < 1
            fallos += not ok
            radio = hypot(objetivo[0], objetivo[1])
            margen = (min(np.min(q - cadena.inferior), np.min(cadena.superior - q)) if q is not None else float("nan"))
            print(f"  dock ({dx * 100:+5.1f}, {dy * 100:+5.1f} cm, {dth:+4.0f}°) → r {radio * 1000:5.1f} mm, "
                  f"z {objetivo[2] * 1000:6.1f} mm: {'alcanza' if ok else 'NO ALCANZA'} "
                  f"(err {e_pos * 1000:.1f} mm, {e_ang:.1f}°; margen a límite {degrees(margen):.0f}°)")
            salida["resultados"].append({"tcp_m": tcp, "pose_dock": [dx, dy, dth], "objetivo_m": objetivo.tolist(),
                                         "alcanza": bool(ok), "error_mm": e_pos * 1000, "error_deg": e_ang,
                                         "q_deg": None if q is None else np.degrees(q).round(1).tolist()})
    print(f"\n{fallos} casos sin solución. Recordatorio: modelo sin validar contra el firmware y sin colisiones.")
    if a.json:
        json.dump(salida, a.json, indent=2)
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
