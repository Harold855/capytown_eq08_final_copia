"""Ejecuta un intercambio E1-E4 completo (banco, puerto del supervisor o brazo directo) y guarda JSON/CSV con tiempos."""
import argparse
from contextlib import ExitStack  # ExitStack: cierra varios recursos (brazo, MoveIt) al salir
from csv import DictWriter  # escribe operaciones.csv
from dataclasses import asdict  # dataclass -> dict para el JSON
from importlib import import_module  # carga el módulo de --puerto-supervisor por nombre
import json
from pathlib import Path
from time import monotonic

from app_equipo.adaptador import PuertoConfirmado
from app_equipo.cronometro import Cronometro, PuertoCronometrado  # mide cada operación del puerto
from app_equipo.estrategia import EstrategiaDeCambio, INTERCAMBIOS  # la estrategia y qué pieza recibe/entrega cada rol
from app_equipo.geometria import PoseDock, cargar_mesa, finitos
from banco.tanda import BrazoBanco, Reloj, mesa_ficticia  # brazo y reloj sintéticos del banco
from .brazo import abrir_brazo, cargar_config
from .seguridad import confirmar_zona, protegido
from .comprobar_modelo import modelo_valido
from .editor_mesas import revisar_estacion  # valida que la mesa esté completa antes de mover
from .moveit import PuertoConTrayectorias, abrir_moveit  # ruta alternativa (hipótesis): ejecutar con MoveIt


# Corre cambiar() con cronómetro y arma el informe (operaciones, margen, avisos).
def ensayar(estacion, ranura, pose, mesa, puerto, plazo, reloj=monotonic):
    cronometro = Cronometro(reloj)
    estrategia = EstrategiaDeCambio(estacion, mesa, PuertoCronometrado(puerto, cronometro),
                                   ranura, plazo, reloj)
    pieza, _ = INTERCAMBIOS[estacion]
    resultado = estrategia.cambiar(pose, pieza)
    tabla = cronometro.tabla(plazo)
    validar = next((v["duracion_s"] for v in tabla if v["nombre"] == "validar"), None)
    avisos = []
    if validar is not None and validar > .25 * plazo:
        avisos.append(f"validar_recorrido consumió {validar:.2f} s ({validar / plazo:.0%} del plazo del brazo)")
    return {"estacion": estacion, "ranura": ranura + 1, "pieza_inicial": pieza, "pose": asdict(pose),
            "resultado": asdict(resultado), "plazo_brazo_s": plazo,
            "requiere_revision": estrategia.requiere_revision, "operaciones": tabla,
            "validacion_s": validar, "duracion_estimada_s": getattr(puerto, "duracion_estimada_s", None), "avisos": avisos,
            "pasos_confirmados": [{"t_s": t, **asdict(p)} for p,t in estrategia.ultimo_registro]}


# Escribe intercambio.json y operaciones.csv en una carpeta nueva.
def guardar(destino, informe):
    destino.mkdir(parents=True, exist_ok=False)
    (destino/"intercambio.json").write_text(json.dumps(informe, indent=2, ensure_ascii=False), encoding="utf-8")
    with (destino/"operaciones.csv").open("w", newline="", encoding="utf-8") as archivo:
        csv = DictWriter(archivo, fieldnames=("nombre", "duracion_s", "acumulado_s", "margen_s"))
        csv.writeheader()
        csv.writerows(informe["operaciones"])


# CLI: banco por omisión; --brazo-directo (con --zona-segura) usa el brazo real.
def main(argv=None, pedir=input):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("estacion", type=int, choices=range(1,5))
    p.add_argument("--ranura", type=int, choices=range(1,5), default=1)
    p.add_argument("--pose", type=float, nargs=3, metavar=("DX_M","DY_M","DTH_DEG"))
    p.add_argument("--plazo-s", type=float, required=True, help="Presupuesto del brazo, en segundos")
    p.add_argument("--salida", required=True, type=Path, help="Carpeta nueva para JSON y CSV")
    p.add_argument("--mesas", type=Path, help="JSON con poses medidas")
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--moveit", type=Path, default=Path("configuracion/moveit.json"))
    p.add_argument("--puerto-supervisor", help="HIPÓTESIS, no es la API oficial: módulo con abrir_puerto(nodo, estación) que "
                   "ofrezca estado_articular y ejecutar_trayectoria")
    p.add_argument("--brazo-directo", action="store_true", help="ensayo físico con PuertoConfirmado sobre el brazo (sin supervisor ni MoveIt)")
    p.add_argument("--zona-segura", action="store_true", help="confirma zona libre, carro en el dock y paro a mano")
    p.add_argument("--puerto-serie")
    p.add_argument("--baudios", type=int)
    p.add_argument("--modelo", type=Path, default=Path("experimentos/modelo_moveit.json"))
    p.add_argument("--sin-modelo", action="store_true", help="usar MoveIt sin haber comprobado el modelo contra el firmware")
    args = p.parse_args(argv)
    # fisico: este ensayo mueve el brazo real
    fisico = bool(args.puerto_supervisor or args.brazo_directo)
    if args.puerto_supervisor and args.brazo_directo:
        p.error("--puerto-supervisor y --brazo-directo son excluyentes")
    if args.brazo_directo and not args.zona_segura:
        p.error("--brazo-directo mueve el brazo: exige --zona-segura")
    if fisico and args.pose is None:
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
            if fisico:
                if datos is None:
                    raise ValueError("El ensayo físico necesita --mesas con mediciones reales")
                cfg, cdatos = cargar_config(args.config)
                pendientes, errores, _ = revisar_estacion(datos, args.estacion, cfg)
                if pendientes or errores:
                    raise ValueError("Mesa incompleta o incoherente: " + ", ".join(pendientes + errores))
            if args.brazo_directo:
                brazo = pila.enter_context(protegido(abrir_brazo(cdatos, args.puerto_serie, args.baudios)))
                confirmar_zona("Zona libre, carro en el dock, paro a mano y movimiento autorizado", pedir)
                puerto = PuertoConfirmado(brazo, cfg)
                origen, reloj = "laboratorio_directo", monotonic
            elif args.puerto_supervisor:
                if not args.sin_modelo:
                    valido, motivo = modelo_valido(args.modelo, args.moveit, args.config)
                    if not valido:
                        raise ValueError(motivo + " (o --sin-modelo, sabiendo que no se ha comprobado el modelo)")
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
    for aviso in informe["avisos"]:
        print("ATENCIÓN:", aviso)
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
