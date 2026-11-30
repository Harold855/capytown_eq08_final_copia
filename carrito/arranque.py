#!/usr/bin/env python3
"""Arranque repetible de cámara (o tag emulado), reset de pose y misión, con la estación falsa si se pide.

    python3 -m carrito.arranque pc --dry-run                      # en tu PC: tag emulado + estación falsa + reset + misión
    python3 -m carrito.arranque pc                                # el simulador del docente (/cmd_vel, /odom, /sim/pose) corre aparte
    python3 -m carrito.arranque robot --cmd-topic <entrada de twist_mux> --camara-yaml F --tamano-mm 60 [--con-estacion-falsa]

Siempre las mismas órdenes y el mismo entorno (ROS_DOMAIN_ID=8, ROS_LOCALHOST_ONLY=1). Si un nodo muere al arrancar se detiene todo y
se muestra su registro; al terminar se detiene primero la misión (con SIGINT: publica ceros) y al final lo demás. Un registro por nodo en
`<carpeta>/logs`. No es un `ros2 launch`: usa los mismos scripts que el guion de laboratorio, así que se puede revisar con --dry-run.
Nada de esto se ha ejecutado contra ROS 2 real.
"""
from __future__ import annotations

import argparse
import os
import shlex
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from carrito.granprix_carrito.adaptador_ros import resolver_cmd_topic  # noqa: E402

MODOS = ('pc', 'robot')
ENTORNO = {'ROS_DOMAIN_ID': '8', 'ROS_LOCALHOST_ONLY': '1'}       # referencia técnica del proyecto
CONFIG = RAIZ / 'carrito' / 'config'
NODOS = RAIZ / 'carrito' / 'nodos'


@dataclass(frozen=True)
class Proceso:
    nombre: str
    cmd: Tuple[str, ...]


def _nodo(script: Path, params: Dict[str, object]) -> Tuple[str, ...]:
    cmd: List[str] = ['python3', str(script)]
    if params:
        cmd.append('--ros-args')
        for k, v in params.items():
            cmd += ['-p', f'{k}:={str(v).lower() if isinstance(v, bool) else v}']
    return tuple(cmd)


def procesos(modo: str, *, carpeta: str, cmd_topic: str = '', camara_yaml: str = '', tamano_mm: float = 0.0,
             image_topic: str = '/camera/image_raw', mision_yaml: str = '', retardo_odom_s: float = 0.0, con_estacion_falsa: Optional[bool] = None,
             autoiniciar_s: Optional[float] = None, t_cambio_s: float = 5.8, modo_estacion: str = 'ok', estacion_modo: int = 0) -> List[Proceso]:
    """Lista ordenada de procesos (el último es la misión). `pc` usa el perfil simulado; `robot` exige el tópico de mando explícito."""
    if modo not in MODOS:
        raise ValueError(f'modo debe ser uno de {MODOS}')
    fisico = modo == 'robot'
    cmd = resolver_cmd_topic({'perfil': 'fisico' if fisico else 'simulado', 'cmd_topic': cmd_topic})
    if fisico and (not camara_yaml or not tamano_mm > 0):
        raise ValueError('robot: faltan --camara-yaml y --tamano-mm (lado real medido del tag impreso)')
    falsa = (not fisico) if con_estacion_falsa is None else con_estacion_falsa
    marcos = str(CONFIG / ('marcos.yaml' if fisico else 'marcos_sim.yaml'))
    lista: List[Proceso] = []
    if falsa:
        auto = autoiniciar_s if autoiniciar_s is not None else (-1.0 if fisico else 20.0)      # en el robot, el turno se da a mano
        lista.append(Proceso('estacion_falsa', _nodo(NODOS / 'estacion_falsa.py', {
            't_cambio_s': t_cambio_s, 'modo': modo_estacion, 'estacion_modo': estacion_modo, 'autoiniciar_s': auto,
            'registro_dir': f'{carpeta}/falsa'})))
    if fisico:      # sin tag_id: sigue a /pit/dock y mide las 4 estaciones
        lista.append(Proceso('camara', _nodo(NODOS / 'camara_apriltag_node.py', {
            'camara_yaml': camara_yaml, 'tamano_mm': tamano_mm, 'image_topic': image_topic})))
    else:
        lista.append(Proceso('tag_emulado', _nodo(NODOS / 'tag_emulado.py', {'marcos_yaml': marcos, 'publicar_dock': False})))
    lista.append(Proceso('reset', _nodo(NODOS / 'nodo_reset_pose.py', {'marcos_yaml': marcos, 'retardo_odom_s': retardo_odom_s})))
    mision = {'perfil': 'fisico' if fisico else 'simulado', 'marcos_yaml': marcos, 'cmd_topic': cmd if fisico else cmd_topic,
              'resultados_dir': f'{carpeta}/resultados'}
    if mision_yaml:
        mision['mision_yaml'] = mision_yaml
    lista.append(Proceso('mision', _nodo(RAIZ / 'carrito' / 'granprix_carrito' / 'adaptador_ros.py', {k: v for k, v in mision.items() if v != ''})))
    return lista


def entorno(base: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    return {**(os.environ if base is None else base), **ENTORNO}


def _cola(ruta: Path, n: int = 15) -> str:
    try:
        return '\n'.join(ruta.read_text(errors='replace').splitlines()[-n:])
    except OSError:
        return '(sin registro)'


def _detener(vivos: Sequence[Tuple[Proceso, subprocess.Popen]], esperas: Tuple[float, float, float]) -> None:
    """De la misión hacia atrás. SIGINT primero (el adaptador publica ceros al salir), luego SIGTERM y por último SIGKILL."""
    for etapa, senal in zip(esperas, (signal.SIGINT, signal.SIGTERM, signal.SIGKILL)):
        for _, p in reversed(vivos):
            if p.poll() is None:
                p.send_signal(senal)
                try:
                    p.wait(timeout=etapa)
                except subprocess.TimeoutExpired:
                    pass
        if all(p.poll() is not None for _, p in vivos):
            return


def ejecutar(lista: Sequence[Proceso], carpeta: Path, env: Optional[Dict[str, str]] = None, espera_s: float = 3.0, sondeo_s: float = 0.2,
             esperas: Tuple[float, float, float] = (5.0, 2.0, 1.0), parar=None, salida=print) -> int:
    """0 si se detuvo a petición; 1 si un nodo murió (al arrancar o después). Escribe `logs/<nombre>.log` por proceso."""
    logs = carpeta / 'logs'
    logs.mkdir(parents=True, exist_ok=True)
    env = env if env is not None else entorno()
    vivos: List[Tuple[Proceso, subprocess.Popen]] = []
    try:
        for p in lista:
            f = open(logs / f'{p.nombre}.log', 'wb')
            vivos.append((p, subprocess.Popen(p.cmd, cwd=str(RAIZ), env=env, stdout=f, stderr=subprocess.STDOUT)))
            f.close()
            salida(f'arrancó {p.nombre} (pid {vivos[-1][1].pid})')
        inicio = time.monotonic()
        while parar is None or not parar.is_set():
            for p, proc in vivos:
                if proc.poll() is not None:
                    cuando = 'al arrancar' if time.monotonic() - inicio < espera_s else 'en marcha'
                    salida(f'FALLA: {p.nombre} terminó {cuando} con código {proc.returncode}. Últimas líneas de {logs / (p.nombre + ".log")}:\n'
                           + _cola(logs / f'{p.nombre}.log'))
                    return 1
            time.sleep(sondeo_s)
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        _detener(vivos, esperas)
        salida('todo detenido')


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('modo', choices=MODOS)
    ap.add_argument('--cmd-topic', default='', help='robot: entrada de twist_mux asignada al equipo (obligatorio). pc: por defecto /cmd_vel')
    ap.add_argument('--camara-yaml', default='')
    ap.add_argument('--tamano-mm', type=float, default=0.0)
    ap.add_argument('--image-topic', default='/camera/image_raw')
    ap.add_argument('--mision-yaml', default='')
    ap.add_argument('--retardo-odom-s', type=float, default=0.0)
    ap.add_argument('--con-estacion-falsa', action='store_true', help='robot: sin JetCobots (en pc siempre va)')
    ap.add_argument('--autoiniciar-s', type=float, default=None, help='da el turno solo tras N s (pc: 20; robot: nunca, se da a mano)')
    ap.add_argument('--t-cambio-s', type=float, default=5.8)
    ap.add_argument('--modo-estacion', default='ok', help='modo de la estación falsa: ok, rechazar, no_responder, pieza_mala, falla_manipulacion, offline')
    ap.add_argument('--estacion-modo', type=int, default=0, help='limita el modo a una estación (0 = todas)')
    ap.add_argument('--carpeta', default='', help='por defecto experimentos/arranque_<modo>_<fecha>')
    ap.add_argument('--dry-run', action='store_true', help='solo muestra las órdenes y el entorno')
    a = ap.parse_args(argv)
    carpeta = a.carpeta or str(RAIZ / 'experimentos' / f'arranque_{a.modo}_{time.strftime("%Y%m%d_%H%M%S")}')
    try:
        lista = procesos(a.modo, carpeta=carpeta, cmd_topic=a.cmd_topic, camara_yaml=a.camara_yaml, tamano_mm=a.tamano_mm,
                         image_topic=a.image_topic, mision_yaml=a.mision_yaml, retardo_odom_s=a.retardo_odom_s,
                         con_estacion_falsa=True if a.con_estacion_falsa else None, autoiniciar_s=a.autoiniciar_s, t_cambio_s=a.t_cambio_s,
                         modo_estacion=a.modo_estacion, estacion_modo=a.estacion_modo)
    except ValueError as e:
        ap.error(str(e))
    print('entorno: ' + ' '.join(f'{k}={v}' for k, v in ENTORNO.items()))
    for p in lista:
        print(f'{p.nombre:15s} {shlex.join(p.cmd)}')
    if a.dry_run:
        return 0
    faltan = [f for f in (a.camara_yaml, a.mision_yaml) if f and not Path(f).is_file()]
    if faltan:
        ap.error(f'no existe: {", ".join(faltan)}')
    if a.modo == 'pc':
        print('recuerda: el simulador del docente (/cmd_vel, /odom, /sim/pose) debe estar corriendo; ver docs/guion_laboratorio.md P11')
    return ejecutar(lista, Path(carpeta))


if __name__ == '__main__':
    raise SystemExit(main())
