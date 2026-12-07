# Introduce, revisa, planifica y verifica las poses de configuracion/mesas.json (herramienta de las 4 estaciones).
from contextlib import nullcontext
"""Introduce y verifica las poses de configuracion/mesas.json y las convierte en configuraciones articulares verificadas."""
import argparse
from datetime import datetime
import hashlib  # huella SHA-256 de las poses de una estación
import json
import os
from pathlib import Path
import re  # interpreta los nombres de pose (entrega2, recepcion3...)
from time import monotonic

from app_equipo.adaptador import PuertoConfirmado
from app_equipo.estrategia import INTERCAMBIOS, planificar  # plan de movimientos de cada rol
from app_equipo.geometria import PoseDock, Punto, angulo, cargar_mesa, formatear, rotar  # PoseDock: pose del carrito; Punto: pose del TCP; rotar: giro 2D
from .brazo import abrir_brazo, cargar_config
from .seguridad import confirmar_zona, protegido
from .comprobar_modelo import modelo_valido  # exige haber comparado MoveIt con el firmware
from .moveit import abrir_moveit

# ninguna articulación a menos de 3° de su límite
MARGEN_ARTICULAR_DEG = 3.
PUERTO = PuertoConfirmado  # se sustituye en las pruebas por uno con reloj virtual  # puerto con confirmación física (las pruebas lo cambian)
# mínimo 25 mm entre ranuras (en el plano)
SEPARACION_MIN_M = .025
# el plano de tránsito debe quedar 3 cm sobre las piezas
MARGEN_TRANSITO_M = .03
# inclinación rx/ry permitida respecto a la del brazo
TOLERANCIA_INCLINACION_DEG = 3.
# Desviaciones extremas del carro a verificar: ±4 cm y ±6°.
POSES_EXTREMAS = (PoseDock(.04, 0, 0), PoseDock(-.04, 0, 0), PoseDock(0, .04, 0), PoseDock(0, -.04, 0),
                  PoseDock(0, 0, 6.), PoseDock(0, 0, -6.))


# Nombres de las poses de una estación según su rol.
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


# 'x y z rx ry rz' (mm y grados) -> Punto.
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


# Escribe la pose en el JSON como [x,y,z,rx,ry,rz] en metros y grados.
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


# Guarda con copia .bak y escritura atómica.
def guardar(ruta, datos):
    """Escritura atómica con copia .bak: un corte no deja el JSON a medias."""
    ruta = Path(ruta)
    if ruta.exists():
        ruta.with_suffix(ruta.suffix + ".bak").write_text(ruta.read_text(encoding="utf-8"), encoding="utf-8")
    temporal = ruta.with_suffix(ruta.suffix + ".tmp")
    temporal.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporal, ruta)


# ------------------------------------------------------------------ revisión sin brazo
# (faltan, errores, avisos): poses pendientes, inclinación, caja de trabajo, separación y tránsito.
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


# Secuencias reposo -> traslados -> reposo de cada ranura (y de los casos extremos).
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


# Qué puntos aún no tienen configuración articular verificada con el brazo.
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


# Quita puntos repetidos para no repetir la verificación física.
def puntos_unicos(puntos):
    """La verificación física no necesita repetir un punto ya alcanzado: conserva el primer orden."""
    vistos, salida = set(), []
    for etiqueta, punto in puntos:
        if punto not in vistos:
            vistos.add(punto)
            salida.append((etiqueta, punto))
    return salida


# Mueve el brazo punto a punto, lee ángulos y error residual y se detiene al primer fallo.
def verificar_en_brazo(puerto, brazo, estacion, puntos, articulares, guardar_articulares, plazo_s=15., ahora=datetime.now,
                       limites=None, avisar=print):
    """Mueve el brazo a cada punto (en orden), lee dónde quedó y qué ángulos tiene, y lo guarda.

    Se detiene en el primer fallo (el brazo no llegó, el firmware rechazó el punto, ángulo en el límite).
    Devuelve (verificados, fallos)."""
    reg = articulares.setdefault(f"E{estacion}", {})
    hechos, fallos = 0, []
    for etiqueta, punto in puntos:
        destino = puerto.coords_destino(punto)
        k = clave(destino)
        try:
            puerto.mover(punto, plazo_s=plazo_s)
        except (TimeoutError, RuntimeError, ValueError) as error:
            fallos.append(f"{etiqueta} [{k}]: {error}")
            break
        c, a = brazo.leer_coords(), brazo.leer_angulos()
        if c is None or a is None:
            fallos.append(f"{etiqueta} [{k}]: el brazo llegó pero no devolvió coordenadas o ángulos")
            break
        error_mm = sum((c[i] - destino[i]) ** 2 for i in range(3)) ** .5
        error_deg = max(abs(angulo(c[i] - destino[i])) for i in (3, 4, 5))
        reg[k] = {"angulos": a, "error_mm": round(error_mm, 2), "error_deg": round(error_deg, 2),
                  "hora": ahora().isoformat(timespec="seconds")}
        guardar_articulares(articulares)
        hechos += 1
        avisar(f"  ok {etiqueta}: error {error_mm:.1f} mm, {error_deg:.1f}°, ángulos {[round(v, 1) for v in a]}")
        if limites and cerca(a, limites):
            fallos.append(f"{etiqueta} [{k}]: articulación {cerca(a, limites)} a menos de {MARGEN_ARTICULAR_DEG:g}° de su límite")
            break
    return hechos, fallos


# Hash de las poses: una planificación solo vale para esas poses.
def huella_estacion(datos, estacion):
    """Hash de las poses de una estación: una planificación vale solo para estas poses."""
    return hashlib.sha256(json.dumps(datos[f"E{estacion}"], sort_keys=True).encode()).hexdigest()


# Casos sin planificar en MoveIt con las poses actuales.
def revisar_trayectorias(informe, estacion, esperados, huella):
    """Qué casos de la secuencia no están planificados en MoveIt con las poses actuales."""
    reg = informe.get("estaciones", {}).get(f"E{estacion}")
    if reg is None:
        return ["sin planificar: ejecutar editor_mesas planificar"]
    if reg.get("huella") != huella:
        return ["las poses cambiaron después de planificar: repetir editor_mesas planificar"]
    buenos = {c["caso"] for c in reg["casos"] if c["ok"]}
    return [f"sin planificar: {e}" for e in esperados if e not in buenos]


# ----------------------------------------------------------------------------- interfaz
def tabla_poses(datos, estacion):
    filas = []
    for n in nombres(estacion):
        v = obtener(datos, estacion, n)
        filas.append((n, "sin enseñar" if v is None else formatear(Punto.desde_lista(v))))
    return filas


# Inversa de Mesa.cuna: de una lectura TCP de la cuna a su pose en el carro.
def cuna_relativa(dock, tcp):
    """Inversa de la transformación planar de Mesa.cuna para un carro en la cruz del dock."""
    x, y = rotar(tcp.x - dock.x, tcp.y - dock.y, -dock.yaw)
    return Punto(x, y, tcp.z - dock.z, angulo(tcp.yaw - dock.yaw), tcp.rx, tcp.ry)


# Recorre las poses que faltan (tecleadas o capturadas del brazo con Enter).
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


# CLI con subcomandos: mostrar, revisar, introducir, cuna-desde-tcp, asistente, planificar, verificar.
def main(argv=None, pedir=input):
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
    r.add_argument("--sin-articular", action="store_true", help="no exige la verificación física con el brazo")
    r.add_argument("--sin-trayectorias", action="store_true", help="no exige la planificación en MoveIt 2")
    r.add_argument("--trayectorias", type=Path, default=Path("experimentos/mesas_trayectorias.json"))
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
    pl = sub.add_parser("planificar", help="planifica la secuencia completa en MoveIt 2 y exporta el resultado (el brazo no se mueve)")
    pl.add_argument("estacion", type=int, choices=range(1, 5))
    pl.add_argument("--extremos", action="store_true")
    pl.add_argument("--ranuras", type=int, nargs="+", choices=range(1, 5), default=[1, 2, 3, 4])
    pl.add_argument("--salida", type=Path, default=Path("experimentos/mesas_trayectorias.json"))
    pl.add_argument("--modelo", type=Path, default=Path("experimentos/modelo_moveit.json"))
    pl.add_argument("--sin-modelo", action="store_true", help="planifica sin haber comprobado el modelo contra el firmware")
    v = sub.add_parser("verificar", help="mueve el brazo por la secuencia y guarda los ángulos de cada punto")
    v.add_argument("estacion", type=int, choices=range(1, 5))
    v.add_argument("--extremos", action="store_true")
    v.add_argument("--ranuras", type=int, nargs="+", choices=range(1, 5), default=[1, 2, 3, 4])
    v.add_argument("--plazo-s", type=float, default=15.)
    v.add_argument("--zona-segura", action="store_true")
    v.add_argument("--puerto")
    v.add_argument("--baudios", type=int)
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
        with (protegido(brazo, parar=False) if brazo else nullcontext()):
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
            if not pend and not errores and cfg is not None:
                mesa = cargar_mesa(datos[f"E{e}"], e)
                if not args.sin_articular:
                    puntos = puntos_unicos(puntos_de_secuencia(mesa, e, extremos=args.extremos))
                    for t in revisar_articulares(articulares, e, puntos, PUERTO(None, cfg), limites, cfg.tolerancia_pos_mm, cfg.tolerancia_ang_deg):
                        print("   ARTICULAR", t)
                        mal = True
                if not args.sin_trayectorias:
                    informe = json.loads(args.trayectorias.read_text(encoding="utf-8")) if args.trayectorias.is_file() else {}
                    esperados = [et for et, _ in secuencias(mesa, e, (0, 1, 2, 3), args.extremos)]
                    for t in revisar_trayectorias(informe, e, esperados, huella_estacion(datos, e)):
                        print("   TRAYECTORIA", t)
                        mal = True
            elif cfg is None:
                print("   ERROR   jetcobot.json incompleto: no se pueden comprobar el área ni las configuraciones articulares")
                mal = True
        return 1 if mal else 0
    if cfg is None:
        p.error("Completar jetcobot.json antes de comprobar la mesa")
    pend, errores, _ = revisar_estacion(datos, args.estacion, cfg)
    if pend or errores:
        p.error("Corrige primero las poses: " + "; ".join([f"falta {n}" for n in pend] + errores))
    if args.orden == "verificar":
        return verificar_fisico(p, args, datos, cfg, cdatos, articulares, limites, pedir)
    if not args.sin_modelo:
        valido, motivo = modelo_valido(args.modelo, args.moveit, args.config)
        if not valido:
            p.error(motivo + ". Con --sin-modelo se planifica igualmente, pero el resultado no demuestra nada sobre el brazo real")
    else:
        print("ATENCIÓN: modelo de MoveIt sin comprobar contra el firmware")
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
                                                   "inicio_rad": t.inicio, "fin_rad": t.fin, "modo": t.modo,
                                                   "fraccion_cartesiana": t.fraccion} for t in tramos])
                    articulares = sum(t.modo == "articular" for t in tramos)
                    print(f"OK {etiqueta}: {len(tramos)} tramos" +
                          (f", {articulares} por espacio articular (el TCP no va en línea recta: revisar el barrido)" if articulares else ""))
                except (ValueError, RuntimeError, TimeoutError) as error:
                    caso["error"] = str(error)
                    print(f"FALLA {etiqueta}: {error}")
    except (ValueError, RuntimeError, KeyError, ImportError, OSError) as error:
        p.error(str(error))
    args.salida.parent.mkdir(parents=True, exist_ok=True)
    informe = json.loads(args.salida.read_text(encoding="utf-8")) if args.salida.is_file() else {}
    informe["origen"] = "moveit2_planificacion"
    informe.setdefault("estaciones", {})[f"E{args.estacion}"] = {
        "hora": datetime.now().isoformat(timespec="seconds"), "huella": huella_estacion(datos, args.estacion), "casos": casos}
    guardar(args.salida, informe)
    return 0 if casos and all(c["ok"] for c in casos) else 1


# Subcomando verificar: exige zona libre, carro en el dock y paro a mano.
def verificar_fisico(p, args, datos, cfg, cdatos, articulares, limites, pedir=input):
    """Mueve el brazo por la secuencia (cinemática inversa del firmware) y guarda ángulos y error residual."""
    if not args.zona_segura:
        p.error("verificar mueve el brazo por la mesa y el dock: exige --zona-segura (zona libre, carro en el dock, paro a mano)")
    try:
        brazo = abrir_brazo(cdatos, args.puerto, args.baudios)
    except (ValueError, ImportError) as error:
        p.error(str(error))
    mesa = cargar_mesa(datos[f"E{args.estacion}"], args.estacion)
    puntos = puntos_unicos(puntos_de_secuencia(mesa, args.estacion, tuple(n - 1 for n in args.ranuras), args.extremos))
    print(f"{len(puntos)} puntos por verificar en E{args.estacion}")
    with protegido(brazo):
        try:
            confirmar_zona(f"Zona libre, carro en el dock, paro a mano y movimiento autorizado por {len(puntos)} puntos", pedir)
        except RuntimeError as error:
            p.error(str(error))
        hechos, fallos = verificar_en_brazo(PUERTO(brazo, cfg), brazo, args.estacion, puntos, articulares,
                                            lambda d: guardar(args.articulares, d), args.plazo_s, limites=limites)
    print(f"{hechos} puntos verificados", "con fallos:" if fallos else "sin fallos")
    for f in fallos:
        print("FALLA", f)
    return 1 if fallos else 0


if __name__ == "__main__":
    raise SystemExit(main())
