"""Ejecuta E1–E4 en banco o desde un puerto de trayectorias del supervisor."""
import argparse
from contextlib import ExitStack
from csv import DictWriter
from dataclasses import asdict
from importlib import import_module
import json
from pathlib import Path
from time import monotonic

from app_equipo.adaptador import PuertoConfirmado
from app_equipo.cronometro import Cronometro, PuertoCronometrado
from app_equipo.estrategia import EstrategiaDeCambio, INTERCAMBIOS
from app_equipo.geometria import PoseDock, cargar_mesa, finitos
from banco.tanda import BrazoBanco, Reloj, mesa_ficticia
from .brazo import cargar_config
from .editor_mesas import revisar_estacion
from .moveit import PuertoConTrayectorias, abrir_moveit


def ensayar(estacion, ranura, pose, mesa, puerto, plazo, reloj=monotonic):
    cronometro = Cronometro(reloj)
    estrategia = EstrategiaDeCambio(estacion, mesa, PuertoCronometrado(puerto, cronometro),
                                   ranura, plazo, reloj)
    pieza, _ = INTERCAMBIOS[estacion]
    resultado = estrategia.cambiar(pose, pieza)
    return {"estacion": estacion, "ranura": ranura + 1, "pieza_inicial": pieza, "pose": asdict(pose),
            "resultado": asdict(resultado), "plazo_brazo_s": plazo,
            "requiere_revision": estrategia.requiere_revision, "operaciones": cronometro.tabla(plazo),
            "pasos_confirmados": [{"t_s": t, **asdict(p)} for p,t in estrategia.ultimo_registro]}


def guardar(destino, informe):
    destino.mkdir(parents=True, exist_ok=False)
    (destino/"intercambio.json").write_text(json.dumps(informe, indent=2, ensure_ascii=False), encoding="utf-8")
    with (destino/"operaciones.csv").open("w", newline="", encoding="utf-8") as archivo:
        csv = DictWriter(archivo, fieldnames=("nombre", "duracion_s", "acumulado_s", "margen_s"))
        csv.writeheader()
        csv.writerows(informe["operaciones"])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("estacion", type=int, choices=range(1,5))
    p.add_argument("--ranura", type=int, choices=range(1,5), default=1)
    p.add_argument("--pose", type=float, nargs=3, metavar=("DX_M","DY_M","DTH_DEG"))
    p.add_argument("--plazo-s", type=float, required=True, help="Presupuesto del brazo, en segundos")
    p.add_argument("--salida", required=True, type=Path, help="Carpeta nueva para JSON y CSV")
    p.add_argument("--mesas", type=Path, help="JSON con poses medidas")
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--moveit", type=Path, default=Path("configuracion/moveit.json"))
    p.add_argument("--puerto-supervisor", help="Módulo con abrir_puerto(nodo, estación) autorizado")
    args = p.parse_args(argv)
    if args.puerto_supervisor and args.pose is None:
        p.error("Indicar la pose medida del carro para el ensayo físico")
    pose = PoseDock(*(args.pose or (0., 0., 0.)))
    if not pose.en_tolerancia() or not finitos(args.plazo_s) or args.plazo_s <= 0:
        p.error("Revisar la pose de acople y el plazo de maniobra")
    if args.salida.exists():
        p.error("La carpeta de evidencia debe ser nueva")
    try:
        datos = json.loads(args.mesas.read_text(encoding="utf-8")) if args.mesas else None
        mesa = cargar_mesa(datos[f"E{args.estacion}"], args.estacion) if datos is not None else mesa_ficticia()
        with ExitStack() as pila:
            if args.puerto_supervisor:
                if datos is None:
                    raise ValueError("El ensayo físico necesita --mesas con mediciones reales")
                cfg, _ = cargar_config(args.config)
                pendientes, errores, _ = revisar_estacion(datos, args.estacion, cfg)
                if pendientes or errores:
                    raise ValueError("Mesa incompleta o incoherente: " + ", ".join(pendientes + errores))
                fabrica = import_module(args.puerto_supervisor).abrir_puerto
                opciones = json.loads(args.moveit.read_text(encoding="utf-8"))
                plan = pila.enter_context(abrir_moveit(opciones, cfg.inclinacion_deg))
                autorizado = pila.enter_context(fabrica(plan.nodo, args.estacion))
                puerto = PuertoConTrayectorias(plan, autorizado, PuertoConfirmado(None, cfg))
                origen, reloj = "laboratorio", monotonic
            else:
                origen, reloj = "banco", Reloj()
                puerto = BrazoBanco(reloj, .2)
            informe = ensayar(args.estacion, args.ranura - 1, pose, mesa, puerto, args.plazo_s, reloj)
        guardar(args.salida, {"origen": origen, **informe})
    except (ValueError, RuntimeError, AttributeError, ImportError, KeyError, OSError) as error:
        p.error(str(error))
    r = informe["resultado"]
    print(f"{origen} E{args.estacion} ranura {args.ranura}: {r['t_cambio']:.3f} s "
          f"· {'intercambio confirmado' if r['ok'] else r['error']}")
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
