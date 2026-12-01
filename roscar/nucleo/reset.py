"""Reset de pose: transformación map → odom a partir de la pose medida en el mapa (REP-105)."""
from app_equipo.geometria import PoseDock, angulo, rotar
from .navegacion import Marco


def mapa_odom(mapa_base: Marco, odom_base: Marco) -> Marco:
    """T_map_odom = T_map_base_medida · inv(T_odom_base), con ambas poses del mismo instante."""
    giro = angulo(mapa_base.rumbo - odom_base.rumbo)
    ox, oy = rotar(odom_base.x, odom_base.y, giro)
    return Marco(mapa_base.x - ox, mapa_base.y - oy, giro)


def en_mapa(mapa_odom_: Marco, odom_base: Marco) -> Marco:
    """Pose de la base en el mapa según una transformación map → odom y la odometría."""
    return mapa_odom_.aplicar(PoseDock(odom_base.x, odom_base.y, odom_base.rumbo))


def coincide(a: Marco, b: Marco, tol_m=.01, tol_deg=1.) -> bool:
    return abs(a.x - b.x) <= tol_m and abs(a.y - b.y) <= tol_m and abs(angulo(a.rumbo - b.rumbo)) <= tol_deg
