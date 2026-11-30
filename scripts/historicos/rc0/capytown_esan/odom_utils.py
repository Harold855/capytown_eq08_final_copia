# odom_utils — matemática de odometría para RC-0 (sin dependencias de ROS).

import math
from typing import List, Optional, Sequence, Tuple

Pose = Tuple[float, float, float]

def quat_to_yaw(x: float, y: float, z: float, w: float) -> float:
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


def unwrap_yaw(yaws: Sequence[float]) -> List[float]:
    out: List[float] = []
    offset = 0.0
    prev: Optional[float] = None
    for a in yaws:
        if prev is not None:
            delta = a - prev
            if delta > math.pi:
                offset -= 2.0 * math.pi
            elif delta < -math.pi:
                offset += 2.0 * math.pi
        out.append(a + offset)
        prev = a
    return out


def yaw_relativo(yaws: Sequence[float]) -> List[float]:
    u = unwrap_yaw(yaws)
    if not u:
        return []
    return [a - u[0] for a in u]

def desplazamiento(poses: Sequence[Pose]) -> Tuple[float, float, float]:
    if len(poses) < 2:
        raise ValueError("se necesitan al menos 2 poses")
    x0, y0, th0 = poses[0]
    x1, y1, _ = poses[-1]
    dx, dy = x1 - x0, y1 - y0
    longitudinal = dx * math.cos(th0) + dy * math.sin(th0)
    lateral = -dx * math.sin(th0) + dy * math.cos(th0)
    return math.hypot(dx, dy), longitudinal, lateral

def trayectoria_relativa(poses: Sequence[Pose]) -> List[Tuple[float, float]]:
    if not poses:
        return []
    x0, y0, th0 = poses[0]
    c, s = math.cos(th0), math.sin(th0)
    return [((x - x0) * c + (y - y0) * s, -(x - x0) * s + (y - y0) * c) for x, y, _ in poses]

def error_pct_lineal(d_real: float, d_odom: float) -> float:
    if d_real == 0:
        raise ValueError("d_real no puede ser 0")
    return 100.0 * abs(d_real - d_odom) / abs(d_real)


def error_pct_angular(theta_rep: float, theta_med: float, denominador: str = "reportado") -> float:
    rep, med = abs(theta_rep), abs(theta_med)
    if denominador == "reportado":
        base = rep
    elif denominador == "medido":
        base = med
    else:
        raise ValueError("denominador debe ser 'reportado' o 'medido'")
    if base == 0:
        raise ValueError("el denominador del error no puede ser 0")
    return 100.0 * abs(rep - med) / base

def ventana_movimiento(
    t: Sequence[float],
    velocidad: Sequence[float],
    umbral: float = 0.01,
) -> Optional[Tuple[int, int]]:
    if len(t) != len(velocidad):
        raise ValueError("t y velocidad deben tener la misma longitud")
    inicio = None
    for i, v in enumerate(velocidad):
        if abs(v) > umbral:
            inicio = i
            break
    if inicio is None:
        return None
    fin = inicio
    for i in range(inicio, len(velocidad)):
        if abs(velocidad[i]) > umbral:
            fin = i
        else:
            break
    return inicio, fin


def segmentos_movimiento(
    t: Sequence[float],
    velocidad: Sequence[float],
    umbral: float = 0.01,
    hueco_s: float = 0.5,
) -> List[Tuple[int, int]]:
    if len(t) != len(velocidad):
        raise ValueError("t y velocidad deben tener la misma longitud")
    tramos: List[List[int]] = []
    en_mov = False
    for i, v in enumerate(velocidad):
        if abs(v) > umbral:
            if not en_mov:
                if tramos and t[i] - t[tramos[-1][1]] < hueco_s:
                    tramos[-1][1] = i
                else:
                    tramos.append([i, i])
                en_mov = True
            else:
                tramos[-1][1] = i
        else:
            en_mov = False
    return [(a, b) for a, b in tramos]


def detectar_reinicios(
    t: Sequence[float],
    poses: Sequence[Pose],
    salto_max_m: float = 0.5,
    hueco_max_s: float = 1.0,
) -> List[Tuple[int, str]]:
    if len(t) != len(poses):
        raise ValueError("t y poses deben tener la misma longitud")
    avisos: List[Tuple[int, str]] = []
    for i in range(1, len(poses)):
        salto = math.hypot(poses[i][0] - poses[i - 1][0], poses[i][1] - poses[i - 1][1])
        if salto > salto_max_m:
            avisos.append((i, f"salto de posición de {salto:.3f} m"))
        hueco = t[i] - t[i - 1]
        if hueco > hueco_max_s:
            avisos.append((i, f"hueco temporal de {hueco:.2f} s"))
    return avisos

