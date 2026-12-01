"""Comprobación rápida del robot: tópicos, frecuencias, sellos de reloj, entrada del mux y camera_info."""
import argparse
import json
from pathlib import Path
from statistics import median
from time import monotonic, sleep


def frecuencia(marcas):
    """Hz a partir de instantes de llegada; None con menos de dos."""
    return None if len(marcas) < 2 or marcas[-1] == marcas[0] else (len(marcas) - 1) / (marcas[-1] - marcas[0])


def desfase(edades):
    """Mediana de (reloj local − sello del mensaje) en segundos."""
    return median(edades) if edades else None


def intrinsecos(msg):
    """K, distorsión y resolución desde sensor_msgs/CameraInfo."""
    return {"K": [list(map(float, msg.k[i:i + 3])) for i in (0, 3, 6)],
            "dist": list(map(float, msg.d)), "tamano_px": [int(msg.width), int(msg.height)]}


def completar_vision(ruta, datos, forzar=False):
    """Escribe K, dist y tamano_px en vision.json; sin forzar, solo si están en null."""
    ruta = Path(ruta)
    vision = json.loads(ruta.read_text(encoding="utf-8"))
    cambiados = []
    for clave, valor in datos.items():
        if vision.get(clave) is None or forzar:
            vision[clave] = valor
            cambiados.append(clave)
    ruta.write_text(json.dumps(vision, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return cambiados


def marcos_odometria(frame_id, hijo, marcos):
    """La odometría debe expresarse en el marco odom y hablar de la base configurada."""
    notas = []
    if frame_id.lstrip("/") != marcos["odom"]:
        notas.append(f"header.frame_id es '{frame_id}', se esperaba '{marcos['odom']}'")
    if hijo.lstrip("/") != marcos["base"]:
        notas.append(f"child_frame_id es '{hijo}', se esperaba '{marcos['base']}'")
    return notas


def veredicto(nombre, hz, edad, minimo_hz, plazo_s):
    if hz is None:
        return f"FALLA  {nombre}: no llegan mensajes"
    notas = []
    if hz < minimo_hz:
        notas.append(f"frecuencia baja (esperado ≥ {minimo_hz:g} Hz)")
    if edad is not None and not 0 <= edad <= plazo_s:
        notas.append(f"sello fuera de plazo ({edad:+.2f} s): usar \"sellos\": \"llegada\" en ros.json")
    return f"{'ATENCIÓN' if notas else 'ok     '} {nombre}: {hz:.1f} Hz, desfase {'—' if edad is None else f'{edad:+.3f} s'}" + \
        "".join(f"\n         {n}" for n in notas)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--conexion", type=Path, default=Path("configuracion/ros.json"))
    p.add_argument("--vision", type=Path, default=Path("configuracion/vision.json"))
    p.add_argument("--camera-info", help="tópico CameraInfo para leer los intrínsecos")
    p.add_argument("--escribir-vision", action="store_true", help="guardar K, dist y tamano_px en vision.json")
    p.add_argument("--forzar", action="store_true", help="sobrescribir valores ya medidos")
    p.add_argument("--segundos", type=float, default=4.)
    a = p.parse_args(argv)
    c = json.loads(a.conexion.read_text(encoding="utf-8"))

    import rclpy
    from nav_msgs.msg import Odometry
    from rclpy.qos import qos_profile_sensor_data
    from sensor_msgs.msg import CameraInfo, Image
    rclpy.init(args=[])
    nodo = rclpy.create_node("preflight_roscar1")
    registros = {"odom": ([], []), "imagen": ([], [])}
    info, marcos_vistos = [], []

    def escuchar(clave):
        def cb(m):
            llegada = monotonic()
            s = m.header.stamp
            registros[clave][0].append(llegada)
            if clave == "odom" and not marcos_vistos:
                marcos_vistos.append((m.header.frame_id, m.child_frame_id))
            if s.sec or s.nanosec:
                registros[clave][1].append(nodo.get_clock().now().nanoseconds / 1e9 - (s.sec + s.nanosec / 1e9))
        return cb
    if c["odom"]:
        nodo.create_subscription(Odometry, c["odom"], escuchar("odom"), qos_profile_sensor_data)
    if c["imagen"]:
        nodo.create_subscription(Image, c["imagen"], escuchar("imagen"), qos_profile_sensor_data)
    if a.camera_info:
        nodo.create_subscription(CameraInfo, a.camera_info, lambda m: info.append(m), 1)
    fin = monotonic() + a.segundos
    while monotonic() < fin:
        rclpy.spin_once(nodo, timeout_sec=.05)

    fallos = 0
    for clave, minimo in (("odom", 15.), ("imagen", 5.)):
        if not c[clave]:
            print(f"FALTA   {clave}: completar ros.json")
            fallos += 1
            continue
        llegadas, edades = registros[clave]
        linea = veredicto(f"{clave} {c[clave]}", frecuencia(llegadas), desfase(edades), minimo, c["plazo_io_s"])
        fallos += linea.startswith("FALLA")
        print(linea)
    if marcos_vistos:
        for nota in marcos_odometria(*marcos_vistos[0], c["marcos"]):
            print("ATENCIÓN odom:", nota)
            fallos += 1
    mux = c["entrada_mux"]
    if not mux:
        print("FALTA   entrada_mux: completar ros.json")
        fallos += 1
    else:
        suscriptores, publicadores = nodo.count_subscribers(mux), nodo.count_publishers(mux)
        print(f"{'ok     ' if suscriptores >= 1 else 'FALLA  '} mux {mux}: {suscriptores} suscriptores, {publicadores} publicadores")
        if publicadores:
            print("         ATENCIÓN: otro nodo ya publica en la entrada del equipo")
        fallos += suscriptores < 1
    if a.camera_info:
        if info:
            datos = intrinsecos(info[-1])
            print(f"ok      camera_info: {datos['tamano_px'][0]}x{datos['tamano_px'][1]} fx={datos['K'][0][0]:.1f} fy={datos['K'][1][1]:.1f}")
            if a.escribir_vision:
                print("        vision.json actualizado:", ", ".join(completar_vision(a.vision, datos, a.forzar)) or "nada (ya medidos)")
        else:
            print("FALLA   camera_info: sin mensajes")
            fallos += 1
    nodo.destroy_node()
    rclpy.shutdown()
    return 1 if fallos else 0


if __name__ == "__main__":
    raise SystemExit(main())
