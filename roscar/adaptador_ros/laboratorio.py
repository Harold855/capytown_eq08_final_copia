"""Lanzador del ROSCar. El módulo de enlace traduce las interfaces del puente instalado."""
import argparse
from importlib import import_module
import json
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

from ..comunicacion import Comunicador, combinar
from ..grabacion import GrabadorBag, GrabadorVideo
from ..herramientas.verificar import bloqueos
from ..nucleo.plantilla import preparar
from ..registro import RegistroTanda
from .ros_del_curso import RosDelCurso


def armar(args, carro, vision, conexion, evidencia, nodo, conectar, ros=RosDelCurso):
    """Conecta el adaptador, el registro, los grabadores y las comunicaciones; no inicia ningún hilo."""
    io = ros(nodo, carro["equipo"], conexion, vision, conectar)
    if not hasattr(io._puente, "publicar_carrito"):
        raise ValueError("El módulo del puente debe ofrecer publicar_carrito(canal, carga) para evento, vuelta y telemetria")
    comunicador = Comunicador(carro["equipo"], io.publicar_carrito)
    tanda = RegistroTanda(args.registro, "laboratorio")
    io.mensajes = tanda.mensaje
    sumideros = [tanda, comunicador.escuchar] + ([io._evidencia.escuchar] if io._evidencia else [])
    if not args.sin_video:
        io.video = GrabadorVideo(args.registro, evidencia["video"]["fps"])
        sumideros.append(io.video.escuchar)
    bag = None if args.sin_bag else GrabadorBag(args.registro, evidencia["bag_topicos"], evidencia["bag_opcionales"])
    registro = combinar(*sumideros)
    carrera = preparar(io, carro, conexion["entrada_mux"], registro=registro)
    return SimpleNamespace(io=io, carrera=carrera, registro=registro, tanda=tanda, comunicador=comunicador,
                           bag=bag, video=io.video)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--roscar", type=Path, default=Path("configuracion/roscar1.json"))
    p.add_argument("--vision", type=Path, default=Path("configuracion/vision.json"))
    p.add_argument("--conexion", type=Path, default=Path("configuracion/ros.json"))
    p.add_argument("--puente", required=True, help="Módulo Python del enlace ROS local del curso")
    p.add_argument("--registro", required=True, type=Path)
    p.add_argument("--evidencia", type=Path, default=Path("configuracion/evidencia.json"))
    p.add_argument("--sin-video", action="store_true", help="no grabar los videos por vuelta")
    p.add_argument("--sin-bag", action="store_true", help="no grabar el rosbag2 de la tanda")
    p.add_argument("--vueltas", type=int, choices=range(1, 5), default=4)
    args = p.parse_args()
    carro, vision, conexion, evidencia = (json.loads(f.read_text(encoding="utf-8"))
                                          for f in (args.roscar, args.vision, args.conexion, args.evidencia))
    faltas = bloqueos(carro, conexion, vision)
    if faltas:
        p.error("Configuración incompleta o incoherente (revisar con python -m roscar.herramientas.verificar):\n  "
                + "\n  ".join(faltas))
    conectar = import_module(args.puente).conectar

    import rclpy
    from rclpy.executors import SingleThreadedExecutor
    from rclpy.node import Node
    rclpy.init(args=[])
    nodo = Node("granprix_equipo_roscar1")
    executor = SingleThreadedExecutor()
    hilo = armado = None
    try:
        try:
            armado = armar(args, carro, vision, conexion, evidencia, nodo, conectar)
        except ValueError as error:
            p.error(str(error))
        io, bag = armado.io, armado.bag
        executor.add_node(nodo)
        hilo = Thread(target=executor.spin, name="callbacks_ros")
        hilo.start()
        io.iniciar_telemetria(armado.comunicador)
        io.iniciar_sensores(armado.tanda, 1. / evidencia["sensores_hz"])
        if bag is not None:
            faltan = bag.iniciar()
            armado.registro({"evento": "bag_iniciado", "grabados": bag.grabados, "faltan": faltan})
            if faltan:
                print("ATENCIÓN: aún no existen estos tópicos del bag:", ", ".join(faltan))
        io.esperar_inicio(conexion["plazo_inicio_s"])
        armado.carrera.ejecutar(args.vueltas)
    finally:
        if armado is not None:
            armado.io.detener()
            if armado.video is not None:
                armado.video.cerrar()
            if armado.bag is not None:
                armado.bag.detener()
        executor.shutdown()
        if hilo is not None:
            hilo.join()
        nodo.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
