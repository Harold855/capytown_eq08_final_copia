# Compensación de la pose del carrito: dónde queda la cuna respecto al brazo.

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Tuple

from geometria_dock.transformaciones import Pose2D, aplicar, desde_grados, invertir
from .puerto import PoseDock


@dataclass(frozen=True)
class GeometriaEstacion:
    cuna_en_robot: Pose2D = field(default_factory=lambda: Pose2D(0.0, -0.11, 0.0))
    brazo_en_dock: Pose2D = field(default_factory=lambda: Pose2D(0.0, -0.29, 0.0))
    alcance_min_m: float = 0.14
    alcance_max_m: float = 0.22


@dataclass(frozen=True)
class Compensacion:
    cuna_en_brazo: Tuple[float, float]
    delta_en_brazo: Tuple[float, float]
    distancia_al_eje_m: float
    alcanzable: bool


def _cuna_en_brazo(pose: PoseDock, geo: GeometriaEstacion) -> Tuple[float, float]:
    t_dock_robot = desde_grados(pose.dx, pose.dy, pose.dth)
    cuna_dock = aplicar(t_dock_robot, (geo.cuna_en_robot.x, geo.cuna_en_robot.y))
    t_brazo_dock = invertir(geo.brazo_en_dock)
    return aplicar(t_brazo_dock, cuna_dock)


def compensar(pose: PoseDock, geo: GeometriaEstacion = GeometriaEstacion()) -> Compensacion:
    medida = _cuna_en_brazo(pose, geo)
    nominal = _cuna_en_brazo(PoseDock(0.0, 0.0, 0.0), geo)
    dx, dy = medida[0] - nominal[0], medida[1] - nominal[1]
    d = math.hypot(*medida)
    eps = 1e-9
    return Compensacion(medida, (dx, dy), d, geo.alcance_min_m - eps <= d <= geo.alcance_max_m + eps)

