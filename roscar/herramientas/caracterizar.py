"""Sesión guiada de ensayos de recta y giro: genera el CSV que usa banco.calibrar."""
import argparse
import csv
from datetime import datetime
import json
from math import atan2, degrees, hypot, radians, cos, sin
from pathlib import Path
from threading import Condition, Thread
from time import monotonic, sleep

from app_equipo.geometria import angulo
from banco.calibrar import estimar
from roscar.nucleo.movimiento import Ejecutor, Limites, Sintonizacion

CAMPOS = ("robot", "sesion", "tipo", "comandado", "medido", "odom", "hora")
MAX_RECTA_M, MAX_GIRO_DEG = 1.0, 180.


def plan(n, recta_m, giro_deg):
    """Ensayos alternando recta y giro, y el sentido (adelante/atrás, izquierda/derecha)."""
    if not (0 < recta_m <= MAX_RECTA_M and 0 < giro_deg <= MAX_GIRO_DEG and n >= 1):
        raise ValueError(f"Usar recta de hasta {MAX_RECTA_M} m, giro de hasta {MAX_GIRO_DEG}° y n ≥ 1")
    return [(tipo, (1 if i % 2 == 0 else -1) * valor)
            for i in range(n) for tipo, valor in (("recta_m", recta_m), ("giro_deg", giro_deg))]


def cambio_odom(tipo, antes, despues):
    """Cambio según la odometría (x, y, yaw en grados): recta sobre el rumbo inicial, giro firmado."""
    if tipo == "giro_deg":
        return angulo(despues[2] - antes[2])
    a = radians(antes[2])
    return (despues[0] - antes[0]) * cos(a) + (despues[1] - antes[1]) * sin(a)


def ensayo(ejecutor, leer_pose, tipo, consigna, esperar=sleep, reposo_s=1.0):
    antes = leer_pose()
    for _ in ejecutor.pulsos(consigna if tipo == "giro_deg" else 0., consigna if tipo == "recta_m" else 0.):
        pass
    esperar(reposo_s)
    return cambio_odom(tipo, antes, leer_pose())


def sesion(ejecutor, leer_pose, pedir, escribir, nombre, ensayos, esperar=sleep, ahora=datetime.now):
    """Ejecuta los ensayos. `pedir(texto)` devuelve lo tecleado; 'q' termina."""
    for tipo, consigna in ensayos:
        unidad = "m" if tipo == "recta_m" else "°"
        if pedir(f"Marca la salida. Ensayo {tipo} {consigna:+g} {unidad}. Enter para moverse, q para terminar").strip() == "q":
            break
        odom = ensayo(ejecutor, leer_pose, tipo, consigna, esperar)
        while True:
            try:
                medido = float(pedir(f"Valor medido con signo ({unidad}), odometría {odom:+.3f}").replace(",", "."))
                break
            except ValueError:
                pass
        escribir(dict(robot=1, sesion=nombre, tipo=tipo, comandado=consigna, medido=medido,
                      odom=round(odom, 5), hora=ahora().isoformat(timespec="seconds")))


def escritor_csv(ruta):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not ruta.exists()

    def escribir(fila):
        with ruta.open("a", encoding="utf-8", newline="") as archivo:
            w = csv.DictWriter(archivo, fieldnames=CAMPOS)
            if nuevo and archivo.tell() == 0:
                w.writeheader()
            w.writerow(fila)
    return escribir


def resultado(ruta, nombre):
    """Escalas por sentido además de la mediana total: avisa de asimetrías."""
    with open(ruta, encoding="utf-8-sig", newline="") as archivo:
        filas = list(csv.DictReader(archivo))
    salida = {"total": estimar(filas, nombre)}
    for sentido, positivo in (("positivo", True), ("negativo", False)):
        sub = [f for f in filas if (float(f["comandado"]) > 0) == positivo]
        try:
            salida[sentido] = estimar(sub, nombre)
        except ValueError:
            pass
    return salida


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sesion", required=True)
    p.add_argument("--n", type=int, default=5, help="pares de ensayos recta+giro")
    p.add_argument("--recta-m", type=float, default=.5)
    p.add_argument("--giro-deg", type=float, default=90.)
    p.add_argument("--velocidad", type=float, help="m/s; por defecto roscar1.json")
    p.add_argument("--giro-rad-s", type=float, help="rad/s; por defecto roscar1.json")
    p.add_argument("--limite-lineal", type=float, help="m/s; por defecto limites de roscar1.json")
    p.add_argument("--limite-angular", type=float, help="rad/s; por defecto limites de roscar1.json")
    p.add_argument("--roscar", type=Path, default=Path("configuracion/roscar1.json"))
    p.add_argument("--conexion", type=Path, default=Path("configuracion/ros.json"))
    p.add_argument("--salida", type=Path, default=Path("experimentos/caracterizacion.csv"))
    a = p.parse_args(argv)
    carro, conexion = (json.loads(f.read_text(encoding="utf-8")) for f in (a.roscar, a.conexion))
    s = carro["sintonizacion"]
    try:
        sint = Sintonizacion(a.velocidad or s["velocidad_m_s"], a.giro_rad_s or s["giro_rad_s"],
                             s["periodo_s"], s["ceros_parada"])
        ensayos = plan(a.n, a.recta_m, a.giro_deg)
        lim = carro["limites"]
        limites = Limites(a.limite_lineal or lim["lineal_max_m_s"], a.limite_angular or lim["angular_max_rad_s"])
        limites.validar(sint)
    except (TypeError, ValueError) as error:
        p.error(f"{error}. Fijar velocidad, giro y límites con las opciones o en roscar1.json")
    topico = conexion["entrada_mux"]
    if not topico:
        p.error("Completar entrada_mux en ros.json")

    import rclpy
    from geometry_msgs.msg import Twist
    from nav_msgs.msg import Odometry
    rclpy.init(args=[])
    nodo = rclpy.create_node("caracterizar_roscar1")
    publicador = nodo.create_publisher(Twist, topico, 10)
    ultima, datos = [None, 0.], Condition()

    def odometria(m):
        q, pos = m.pose.pose.orientation, m.pose.pose.position
        yaw = degrees(atan2(2 * (q.w * q.z + q.x * q.y), 1 - 2 * (q.y * q.y + q.z * q.z)))
        with datos:
            ultima[:] = [(pos.x, pos.y, yaw), monotonic()]
            datos.notify_all()
    nodo.create_subscription(Odometry, conexion["odom"], odometria, 10)
    hilo = Thread(target=rclpy.spin, args=(nodo,), daemon=True)
    hilo.start()

    def leer_pose():
        desde = monotonic()
        with datos:
            if not datos.wait_for(lambda: ultima[1] > desde, timeout=2.):
                raise RuntimeError("Sin odometría reciente")
            return ultima[0]

    def publicar(_, lineal, angular):
        m = Twist()
        m.linear.x, m.angular.z = float(lineal), float(angular)
        publicador.publish(m)

    ejecutor = Ejecutor(publicar, lambda: True, sint, topico, topico, limites=limites)
    try:
        sesion(ejecutor, leer_pose, input, escritor_csv(a.salida), a.sesion, ensayos)
    finally:
        try:
            ejecutor.detener()
        finally:
            nodo.destroy_node()
            rclpy.shutdown()
    try:
        print(json.dumps(resultado(a.salida, a.sesion), indent=2))
    except ValueError as error:
        print(f"Aún no hay datos suficientes: {error}")


if __name__ == "__main__":
    main()
