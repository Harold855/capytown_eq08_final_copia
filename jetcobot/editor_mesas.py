"""Introduce y verifica las poses de configuracion/mesas.json y las convierte en configuraciones articulares verificadas."""
import argparse
import json
import os
from pathlib import Path
import re
from time import monotonic

from app_equipo.adaptador import PuertoConfirmado
from app_equipo.estrategia import INTERCAMBIOS, planificar
from app_equipo.geometria import PoseDock, Punto, angulo, cargar_mesa, formatear, rotar
from .brazo import abrir_brazo, cargar_config
from .moveit import abrir_moveit

MARGEN_ARTICULAR_DEG = 3.
PUERTO = PuertoConfirmado  # se sustituye en las pruebas por uno con reloj virtual
SEPARACION_MIN_M = .025
MARGEN_TRANSITO_M = .03
TOLERANCIA_INCLINACION_DEG = 3.
POSES_EXTREMAS = (PoseDock(.04, 0, 0), PoseDock(-.04, 0, 0), PoseDock(0, .04, 0), PoseDock(0, -.04, 0),
                  PoseDock(0, 0, 6.), PoseDock(0, 0, -6.))


def nombres(estacion):
    """Nombres de las poses que hay que dar en una estación, en el orden del asistente."""
    entrada, salida = INTERCAMBIOS[estacion]
    lista = ["dock_en_base", "cuna_en_carro", "reposo"]
    lista += [f"recepcion{i}" for i in range(1, 5)] if estacion > 1 else []
    lista += [f"entrega{i}" for i in range(1, 5)] if estacion < 4 else []
    return lista


def _lugar(nombre):
    """(clave en el JSON, índice o None) de un nombre de pose."""
    m = re.fullmatch(r"(entrega|recepcion)([1-4])", nombre)
    if m:
        return ("entregas" if m.group(1) == "entrega" else "recepciones"), int(m.group(2)) - 1
    if nombre in ("dock_en_base", "cuna_en_carro", "reposo"):
        return nombre, None
    raise ValueError(f"Pose desconocida: {nombre}")


def parsear_pose(texto):
    """'x y z rx ry rz' con x, y, z en mm y rx, ry, rz en grados → Punto (m y grados)."""
    numeros = re.findall(r"[-+]?\d+(?:[.,]\d+)?(?:[eE][-+]?\d+)?", texto)
    if len(numeros) != 6:
        raise ValueError("Se esperan seis números: [x, y, z, rx, ry, rz] con x, y, z en mm y rx, ry, rz en grados")
    x, y, z, rx, ry, rz = (float(n.replace(",", ".")) for n in numeros)
    return Punto(x / 1000, y / 1000, z / 1000, rz, rx, ry)


def desde_brazo(coords_mm_deg):
    x, y, z, rx, ry, rz = coords_mm_deg
    return Punto(x / 1000, y / 1000, z / 1000, rz, rx, ry)


def asignar(datos, estacion, nombre, punto):
    """Escribe la pose como [x, y, z, rx, ry, rz] (m y grados). `reposo` fija también z_transito."""
    est = datos[f"E{estacion}"]
    clave, i = _lugar(nombre)
    if nombre not in nombres(estacion):
        raise ValueError(f"E{estacion} no usa {nombre}")
    valor = [round(v, 6) for v in punto.a_lista()]
    if i is None:
        est[clave] = valor
        if clave == "reposo":
            est["z_transito"] = valor[2]
    else:
        est[clave][i] = valor
    return datos


def obtener(datos, estacion, nombre):
    est = datos[f"E{estacion}"]
    clave, i = _lugar(nombre)
    return est[clave] if i is None else est[clave][i]


def faltan(datos, estacion):
    return [n for n in nombres(estacion) if obtener(datos, estacion, n) is None]


def guardar(ruta, datos):
    """Escritura atómica con copia .bak: un corte no deja el JSON a medias."""
    ruta = Path(ruta)
    if ruta.exists():
        ruta.with_suffix(ruta.suffix + ".bak").write_text(ruta.read_text(encoding="utf-8"), encoding="utf-8")
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    temporal.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporal, ruta)


# ------------------------------------------------------------------ revisión sin brazo
def revisar_estacion(datos, estacion, cfg=None):
    """(faltan, errores, avisos) de una estación. Los errores impiden usar la mesa; los avisos piden mirar."""
    pendientes = faltan(datos, estacion)
    errores, avisos = [], []
    if pendientes:
        return pendientes, errores, avisos
    est = datos[f"E{estacion}"]
    try:
        mesa = cargar_mesa(est, estacion)
    except ValueError as error:
        return pendientes, [str(error)], avisos
    puntos = {n: Punto.desde_lista(obtener(datos, estacion, n)) for n in nombres(estacion)}
    sin_incl = [n for n, p in puntos.items() if p.rx is None]
    if sin_incl:
        avisos.append(f"sin inclinación rx, ry (se usará la del brazo): {', '.join(sin_incl)}")
    ref = cfg.inclinacion_deg if cfg else None
    for n, p in puntos.items():
        if p.rx is not None and n not in ("dock_en_base", "cuna_en_carro") and ref is not None and (
                abs(angulo(p.rx - ref[0])) > TOLERANCIA_INCLINACION_DEG or abs(angulo(p.ry - ref[1])) > TOLERANCIA_INCLINACION_DEG):
            errores.append(f"{n}: inclinación [{p.rx:.1f}, {p.ry:.1f}] distinta de la del brazo {list(ref)} en más de {TOLERANCIA_INCLINACION_DEG:g}°")
    if cfg is not None:
        for n, p in puntos.items():
            if n not in ("dock_en_base", "cuna_en_carro") and not all(lo <= v <= hi for v, (lo, hi) in zip((p.x, p.y, p.z), cfg.area_m)):
                errores.append(f"{n}: fuera del área de trabajo del brazo")
    for bandeja in ("entregas", "recepciones"):
        pts = getattr(mesa, bandeja)
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                d = ((pts[i].x - pts[j].x) ** 2 + (pts[i].y - pts[j].y) ** 2) ** .5
                if d < SEPARACION_MIN_M:
                    errores.append(f"{bandeja} {i + 1} y {j + 1} están a {d * 1000:.0f} mm (mínimo {SEPARACION_MIN_M * 1000:.0f} mm)")
    altos = [p.z for n, p in puntos.items() if n.startswith(("entrega", "recepcion"))]
    if altos and mesa.z_transito <= max(altos):
        errores.append("el plano de tránsito no está sobre las piezas: la estrategia lo rechazaría")
    elif altos and mesa.z_transito - max(altos) < MARGEN_TRANSITO_M:
        avisos.append(f"el plano de tránsito está a {(mesa.z_transito - max(altos)) * 1000:.0f} mm sobre las piezas (recomendado ≥ {MARGEN_TRANSITO_M * 1000:.0f} mm)")
    if cfg is not None:
        for pose in (PoseDock(0, 0, 0), *POSES_EXTREMAS):
            c = mesa.cuna(pose)
            if not all(lo <= v <= hi for v, (lo, hi) in zip((c.x, c.y, c.z), cfg.area_m)):
                errores.append(f"la cuna con el carro en dx={pose.dx * 1000:.0f} mm, dy={pose.dy * 1000:.0f} mm, dth={pose.dth:g}° queda fuera del área del brazo")
    return pendientes, errores, avisos


# ----------------------------------------------- secuencias cartesianas → configuraciones articulares
def clave(coords_mm_deg):
    return ",".join(f"{v:.1f}" for v in coords_mm_deg)


def secuencias(mesa, estacion, ranuras, extremos):
    """Cada caso comienza y termina en reposo y conserva sus puntos repetidos."""
    casos = [(r, PoseDock(0, 0, 0)) for r in ranuras]
    if extremos:
        casos += [(r, p) for r in ranuras for p in POSES_EXTREMAS]
    for ranura, pose in casos:
        etiqueta = f"ranura {ranura + 1}, dock ({pose.dx * 1000:.0f}, {pose.dy * 1000:.0f}, {pose.dth:g}°)"
        yield etiqueta, tuple(p.punto for p in planificar(mesa, estacion, ranura, pose)
                              if p.punto is not None)


def puntos_de_secuencia(mesa, estacion, ranuras=(0, 1, 2, 3), extremos=False):
    return [(f"{etiqueta}, paso {i}", punto)
            for etiqueta, puntos in secuencias(mesa, estacion, ranuras, extremos)
            for i, punto in enumerate(puntos, 1)]


def cargar_articulares(ruta):
    ruta = Path(ruta)
    return json.loads(ruta.read_text(encoding="utf-8")) if ruta.is_file() else {}


def revisar_articulares(articulares, estacion, puntos, puerto, limites=None, tol_mm=2., tol_deg=2.):
    """Qué puntos de la secuencia no tienen configuración articular verificada o la tienen mala."""
    reg = articulares.get(f"E{estacion}", {})
    problemas = []
    for etiqueta, punto in puntos:
        k = clave(puerto.coords_destino(punto))
        r = reg.get(k)
        if r is None:
            problemas.append(f"sin verificar: {etiqueta} [{k}]")
        elif r["error_mm"] > tol_mm or r["error_deg"] > tol_deg:
            problemas.append(f"error de {r['error_mm']:.1f} mm / {r['error_deg']:.1f}° en {etiqueta} [{k}]")
        elif limites and cerca(r["angulos"], limites):
            problemas.append(f"articulación {cerca(r['angulos'], limites)} cerca de su límite en {etiqueta} [{k}]")
    return problemas


def cerca(angulos, limites, margen=MARGEN_ARTICULAR_DEG):
    return [i + 1 for i, (a, (lo, hi)) in enumerate(zip(angulos, limites)) if a - lo < margen or hi - a < margen]


# ----------------------------------------------------------------------------- interfaz
def tabla_poses(datos, estacion):
    filas = []
    for n in nombres(estacion):
        v = obtener(datos, estacion, n)
        filas.append((n, "sin enseñar" if v is None else formatear(Punto.desde_lista(v))))
    return filas


def cuna_relativa(dock, tcp):
    """Inversa de la transformación planar de Mesa.cuna para un carro en la cruz del dock."""
    x, y = rotar(tcp.x - dock.x, tcp.y - dock.y, -dock.yaw)
    return Punto(x, y, tcp.z - dock.z, angulo(tcp.yaw - dock.yaw), tcp.rx, tcp.ry)


def asistente(datos, estacion, pedir, escribir, leer_brazo=None, soltar=None, recuperar=None):
    """Recorre las poses que faltan. Con brazo, Enter captura la pose actual; sin él, se teclea 'x y z rx ry rz'."""
    for n in faltan(datos, estacion):
        capturable = leer_brazo is not None and n not in ("dock_en_base", "cuna_en_carro")
        while True:
            if capturable:
                if soltar is not None:
                    soltar()
                try:
                    texto = pedir(f"{n} [base brazo]: Enter captura TCP, o teclea la pose; s = saltar: ")
                finally:
                    if recuperar is not None:
                        recuperar()
            else:
                marco = "base ROSCar" if n == "cuna_en_carro" else "base brazo"
                texto = pedir(f"{n} [{marco}]: teclea 'x y z rx ry rz' (mm y grados), s = saltar: ")
            texto = texto.strip()
            if texto.lower() == "s":
                break
            try:
                if texto == "" and capturable:
                    c = leer_brazo()
                    if c is None:
                        raise ValueError("No se pudo leer el brazo")
                    punto = desde_brazo(c)
                else:
                    punto = parsear_pose(texto)
                asignar(datos, estacion, n, punto)
            except ValueError as error:
                print("   ", error)
                continue
            escribir(datos)
            print(f"   {n} = {formatear(punto)}")
            break
    return datos


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mesas", type=Path, default=Path("configuracion/mesas.json"))
    p.add_argument("--articulares", type=Path, default=Path("configuracion/mesas_articulares.json"))
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--moveit", type=Path, default=Path("configuracion/moveit.json"))
    sub = p.add_subparsers(dest="orden", required=True)
    sub.add_parser("mostrar").add_argument("estacion", type=int, choices=range(1, 5))
    r = sub.add_parser("revisar", help="comprueba las poses y si la secuencia tiene configuraciones articulares verificadas")
    r.add_argument("estacion", type=int, choices=range(1, 5), nargs="?")
    r.add_argument("--extremos", action="store_true", help="exige también el dock a ±4 cm y ±6°")
    i = sub.add_parser("introducir", help="pone una pose tecleada")
    i.add_argument("estacion", type=int, choices=range(1, 5))
    i.add_argument("nombre")
    i.add_argument("pose", help="'x y z rx ry rz' en mm y grados")
    c = sub.add_parser("cuna-desde-tcp", help="convierte una lectura TCP de la cuna con el carro en la cruz nominal")
    c.add_argument("estacion", type=int, choices=range(1, 5))
    c.add_argument("pose", help="TCP en base del brazo, 'x y z rx ry rz' en mm y grados")
    c.add_argument("--dock-nominal", action="store_true", help="confirma posición y orientación nominal del carro")
    a = sub.add_parser("asistente", help="recorre las poses que faltan")
    a.add_argument("estacion", type=int, choices=range(1, 5))
    a.add_argument("--desde-brazo", action="store_true", help="Enter captura la pose actual del brazo")
    a.add_argument("--soltar-torque", action="store_true", help="suelta el torque para guiar el brazo a mano (puede caer)")
    v = sub.add_parser("verificar", help="planifica la secuencia completa en MoveIt 2 y exporta el resultado")
    v.add_argument("estacion", type=int, choices=range(1, 5))
    v.add_argument("--extremos", action="store_true")
    v.add_argument("--ranuras", type=int, nargs="+", choices=range(1, 5), default=[1, 2, 3, 4])
    v.add_argument("--salida", type=Path, default=Path("experimentos/mesas_trayectorias.json"))
    args = p.parse_args(argv)
    datos = json.loads(args.mesas.read_text(encoding="utf-8"))

    if args.orden == "mostrar":
        for n, t in tabla_poses(datos, args.estacion):
            print(f"{n:14s} {t}")
        return 0
    if args.orden == "introducir":
        try:
            asignar(datos, args.estacion, args.nombre, parsear_pose(args.pose))
        except ValueError as error:
            p.error(str(error))
        guardar(args.mesas, datos)
        print(f"{args.nombre} = {formatear(parsear_pose(args.pose))}")
        return 0
    if args.orden == "cuna-desde-tcp":
        if not args.dock_nominal or obtener(datos, args.estacion, "dock_en_base") is None:
            p.error("Medir primero dock_en_base y confirmar el carro en la cruz con --dock-nominal")
        try:
            dock = Punto.desde_lista(obtener(datos, args.estacion, "dock_en_base"))
            punto = cuna_relativa(dock, parsear_pose(args.pose))
            asignar(datos, args.estacion, "cuna_en_carro", punto)
        except ValueError as error:
            p.error(str(error))
        guardar(args.mesas, datos)
        print(f"cuna_en_carro [base ROSCar] = {formatear(punto)}")
        return 0
    try:
        cfg, cdatos = cargar_config(args.config)
    except (ValueError, FileNotFoundError):
        cfg, cdatos = None, json.loads(args.config.read_text(encoding="utf-8")) if args.config.is_file() else {}
    if args.orden == "asistente":
        if args.soltar_torque and not args.desde_brazo:
            p.error("--soltar-torque exige --desde-brazo")
        brazo = None
        if args.desde_brazo:
            try:
                brazo = abrir_brazo(cdatos)
            except (ValueError, ImportError) as error:
                p.error(str(error))
        asistente(datos, args.estacion, input, lambda d: guardar(args.mesas, d),
                  brazo.leer_coords if brazo else None, brazo.soltar_torque if brazo and args.soltar_torque else None,
                  brazo.recuperar_torque if brazo and args.soltar_torque else None)
        print("faltan:", ", ".join(faltan(datos, args.estacion)) or "ninguna")
        return 0
    articulares = cargar_articulares(args.articulares)
    limites = cdatos.get("limites_articulares_deg")
    if args.orden == "revisar":
        mal = False
        for e in ([args.estacion] if args.estacion else [1, 2, 3, 4]):
            pend, errores, avisos = revisar_estacion(datos, e, cfg)
            print(f"E{e}: " + ("completa" if not pend and not errores else "incompleta" if pend else "con errores"))
            for n in pend:
                print("   falta  ", n)
            for t in errores:
                print("   ERROR  ", t)
            for t in avisos:
                print("   aviso  ", t)
            mal |= bool(pend or errores)
            if not pend and not errores and cfg is not None and articulares:
                puntos = puntos_de_secuencia(cargar_mesa(datos[f"E{e}"], e), e, extremos=args.extremos)
                for t in revisar_articulares(articulares, e, puntos, PUERTO(None, cfg), limites, cfg.tolerancia_pos_mm, cfg.tolerancia_ang_deg):
                    print("   ARTICULAR", t)
            elif cfg is None:
                print("   aviso   jetcobot.json incompleto: no se pueden comprobar el área ni las configuraciones articulares")
        return 1 if mal else 0
    if cfg is None:
        p.error("Completar jetcobot.json antes de comprobar la mesa")
    pend, errores, _ = revisar_estacion(datos, args.estacion, cfg)
    if pend or errores:
        p.error("Corrige primero las poses: " + "; ".join([f"falta {n}" for n in pend] + errores))
    mesa = cargar_mesa(datos[f"E{args.estacion}"], args.estacion)
    puerto = PUERTO(None, cfg)
    casos = []
    try:
        opciones = json.loads(args.moveit.read_text(encoding="utf-8"))
        with abrir_moveit(opciones, cfg.inclinacion_deg) as moveit:
            for etiqueta, puntos in secuencias(mesa, args.estacion, tuple(n - 1 for n in args.ranuras), args.extremos):
                caso = {"caso": etiqueta, "tramos": [], "ok": False}
                casos.append(caso)
                try:
                    if not puerto.validar_recorrido((mesa.reposo, *puntos)):
                        raise ValueError("Punto fuera de la caja de trabajo")
                    limite = monotonic() + moveit.plazo
                    escena = moveit.leer_escena(limite, None)
                    inicio = moveit.resolver_reposo(escena, mesa.reposo, limite, None)
                    tramos = moveit.planificar(inicio, puntos, limite)
                    caso.update(ok=True, tramos=[{"pose": t.punto.a_lista(), "articulaciones": t.articulaciones,
                                                   "inicio_rad": t.inicio, "fin_rad": t.fin} for t in tramos])
                    print(f"OK {etiqueta}: {len(tramos)} tramos")
                except (ValueError, RuntimeError, TimeoutError) as error:
                    caso["error"] = str(error)
                    print(f"FALLA {etiqueta}: {error}")
    except (ValueError, RuntimeError, KeyError, ImportError, OSError) as error:
        p.error(str(error))
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    guardar(args.salida, {"origen": "moveit2_planificacion", "estacion": args.estacion, "casos": casos})
    return 0 if casos and all(c["ok"] for c in casos) else 1


if __name__ == "__main__":
    raise SystemExit(main())
