"""Pose en vivo del carro respecto al dock: comprueba signos y mide la repetibilidad de la visión."""
import argparse
from math import hypot
import json
from pathlib import Path
from statistics import mean, pstdev
from threading import Thread

from app_equipo.geometria import TOLERANCIA_DEG, TOLERANCIA_M, angulo


def estadisticas(poses):
    """Media y desviación de una lista de PoseDock; el ángulo se promedia respecto a la primera."""
    if not poses:
        raise ValueError("Sin poses")
    ref = poses[0].dth
    dth = [angulo(p.dth - ref) for p in poses]
    dx, dy = [p.dx for p in poses], [p.dy for p in poses]
    return {"n": len(poses), "dx": mean(dx), "dy": mean(dy), "dth": ref + mean(dth),
            "sx": pstdev(dx), "sy": pstdev(dy), "sth": pstdev(dth),
            "en_tolerancia": sum(hypot(p.dx, p.dy) <= TOLERANCIA_M and abs(p.dth) <= TOLERANCIA_DEG for p in poses)}


def formatear(e):
    return (f"n={e['n']}  media dx={e['dx'] * 1000:+.1f} mm dy={e['dy'] * 1000:+.1f} mm dth={e['dth']:+.2f}°\n"
            f"desviación  sx={e['sx'] * 1000:.2f} mm sy={e['sy'] * 1000:.2f} mm sth={e['sth']:.2f}°\n"
            f"{e['en_tolerancia']}/{e['n']} dentro de 4 cm y 6°")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("estacion", type=int, choices=(1, 2, 3, 4))
    p.add_argument("--n", type=int, default=20, help="observaciones (cada una es una ráfaga)")
    p.add_argument("--vision", type=Path, default=Path("configuracion/vision.json"))
    p.add_argument("--conexion", type=Path, default=Path("configuracion/ros.json"))
    a = p.parse_args(argv)
    vision, conexion = (json.loads(f.read_text(encoding="utf-8")) for f in (a.vision, a.conexion))
    if not conexion["imagen"]:
        p.error("Completar el tópico imagen en ros.json")
    conexion = {**conexion, "entrada_mux": conexion["entrada_mux"] or "/ver_tag/sin_mando"}

    import rclpy
    from roscar.adaptador_ros.ros_del_curso import RosDelCurso
    rclpy.init(args=[])
    nodo = rclpy.create_node("ver_tag_roscar1")
    poses = []
    try:
        io = RosDelCurso(nodo, 1, conexion, vision, lambda *_: None)
        Thread(target=rclpy.spin, args=(nodo,), daemon=True).start()
        for i in range(a.n):
            try:
                lectura = io.observacion(a.estacion, io.reloj())
            except Exception as error:
                print(f"{i + 1:3d}  sin pose: {error}")
                continue
            q = lectura.pose
            poses.append(q)
            print(f"{i + 1:3d}  dx={q.dx * 1000:+7.1f} mm  dy={q.dy * 1000:+7.1f} mm  dth={q.dth:+6.2f}°")
    except KeyboardInterrupt:
        pass
    finally:
        nodo.destroy_node()
        rclpy.shutdown()
    print(formatear(estadisticas(poses)) if poses else "Ninguna pose medida")


if __name__ == "__main__":
    main()
