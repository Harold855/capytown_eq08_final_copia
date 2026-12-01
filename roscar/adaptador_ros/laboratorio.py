"""Lanzador del ROSCar. El módulo de enlace traduce las interfaces del puente instalado."""
import argparse
from importlib import import_module
import json
from pathlib import Path
from threading import Thread

from ..comunicacion import Comunicador, combinar
from ..herramientas.verificar import bloqueos
from ..nucleo.plantilla import preparar
from ..registro import RegistroTanda
from .ros_del_curso import RosDelCurso


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--roscar", type=Path, default=Path("configuracion/roscar1.json"))
    p.add_argument("--vision", type=Path, default=Path("configuracion/vision.json"))
    p.add_argument("--conexion", type=Path, default=Path("configuracion/ros.json"))
    p.add_argument("--puente", required=True, help="Módulo Python del enlace ROS local del curso")
    p.add_argument("--registro", required=True, type=Path)
    p.add_argument("--vueltas", type=int, choices=range(1, 5), default=4)
    args = p.parse_args()
    carro, vision, conexion = (json.loads(f.read_text(encoding="utf-8"))
                               for f in (args.roscar, args.vision, args.conexion))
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
    hilo = None
    try:
        io = RosDelCurso(nodo, carro["equipo"], conexion, vision, conectar)
        if not hasattr(io._puente, "publicar_carrito"):
            p.error("El módulo del puente debe ofrecer publicar_carrito(canal, carga) para evento, vuelta y telemetria")
        comunicador = Comunicador(carro["equipo"], io.publicar_carrito)
        tanda = RegistroTanda(args.registro, "laboratorio")
        io.mensajes = tanda.mensaje
        sumideros = [tanda, comunicador.escuchar] + ([io._evidencia.escuchar] if io._evidencia else [])
        registro = combinar(*sumideros)
        carrera = preparar(io, carro, conexion["entrada_mux"], registro=registro)
        executor.add_node(nodo)
        hilo = Thread(target=executor.spin, name="callbacks_ros")
        hilo.start()
        io.iniciar_telemetria(comunicador)
        io.iniciar_sensores(tanda)
        io.esperar_inicio(conexion["plazo_inicio_s"])
        carrera.ejecutar(args.vueltas)
    finally:
        if hilo is not None:
            io.detener()
        executor.shutdown()
        if hilo is not None:
            hilo.join()
        nodo.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
