"""Revisa qué falta o es inválido en los JSON de configuracion/ (null = sin medir); no mueve nada."""
import argparse
import json
from pathlib import Path

from app_equipo.geometria import cargar_mesa  # valida que las mesas se puedan construir
from roscar.nucleo.carrera import Carrera  # construye la carrera para comprobar los parámetros del carro
from roscar.nucleo.movimiento import Limites, Sintonizacion
from roscar.nucleo.navegacion import Escalas, Marco

# Archivo de configuración que revisa cada comprobación.
ARCHIVOS = {"roscar": "roscar1.json", "ros": "ros.json", "vision": "vision.json", "mesas": "mesas.json",
            "evidencia": "evidencia.json", "jetcobot": "jetcobot.json", "moveit": "moveit.json"}


# Campos que pueden seguir en null sin bloquear.
OPCIONALES = ("presupuesto.", "limites_articulares_deg", "puerto_serie", "baudios",
              "pinza.orden_abrir", "pinza.orden_cerrar", "pinza.velocidad")  # topes sin medir no se vigilan; el resto lo da el diagnóstico o la línea de comandos


# Rutas de los campos obligatorios todavía en null.
def pendientes(valor, ruta=""):
    """Rutas de los campos obligatorios todavía en null."""
    if valor is None:
        if not ruta.startswith(OPCIONALES):
            yield ruta
    elif isinstance(valor, dict):
        for clave, v in valor.items():
            yield from pendientes(v, f"{ruta}.{clave}" if ruta else clave)
    elif isinstance(valor, list):
        for i, v in enumerate(valor):
            yield from pendientes(v, f"{ruta}[{i}]")


# ¿No queda ningún null obligatorio?
def completo(valor):
    return not any(True for _ in pendientes(valor))


# Ejecuta una construcción y devuelve el error como texto si falla.
def _intentar(descripcion, construir):
    try:
        construir()
    except (ValueError, TypeError, KeyError) as error:
        return [f"{descripcion}: {error}"]
    return []


# Valores incoherentes de roscar1.json (código alternativo del carro).
def invalidos_roscar(d):
    errores = []
    equipo = d["equipo"]
    if equipo is not None and (type(equipo) is not int or equipo <= 0):
        errores.append("equipo debe ser un entero positivo")
    topico = d["topico_equipo"]
    if topico is not None and (not topico.startswith("/") or topico.rstrip("/") == "/cmd_vel"):
        errores.append("topico_equipo debe ser la entrada del equipo en twist_mux, no /cmd_vel")
    if completo(d["sintonizacion"]):
        errores += _intentar("sintonizacion", lambda: Sintonizacion(**d["sintonizacion"]))
    if completo(d["limites"]):
        errores += _intentar("limites", lambda: Limites(**d["limites"]))
        if completo(d["sintonizacion"]):
            errores += _intentar("sintonizacion", lambda: Limites(**d["limites"]).validar(Sintonizacion(**d["sintonizacion"])))
    errores += _intentar("presupuesto", lambda: Carrera(None, 1, {n: Marco(n, 0, 0) for n in range(1, 5)},
                         Escalas(1, 1, .5, .1), 1., .5, .25, 35, 120, **d["presupuesto"]))
    if completo(d["escalas"]):
        errores += _intentar("escalas", lambda: Escalas(**d["escalas"]))
    docks = None
    if completo(d["docks_mapa"]):
        try:
            docks = {int(n): Marco(*p) for n, p in d["docks_mapa"].items()}
        except (ValueError, TypeError) as error:
            errores.append(f"docks_mapa: {error}")
        else:
            if len({(m.x, m.y) for m in docks.values()}) != 4:
                errores.append("docks_mapa: dos docks coinciden")
    if docks and completo(d["escalas"]) and completo(d["acople"]):
        errores += _intentar("acople", lambda: Carrera(None, equipo or 1, docks, Escalas(**d["escalas"]), **d["acople"]))
    return errores


# Tópicos y dominios ROS.
def invalidos_ros(d, roscar):
    errores = []
    for clave in ("odom", "imagen", "entrada_mux"):
        if d[clave] is not None and not str(d[clave]).startswith("/"):
            errores.append(f"{clave} debe empezar por /")
    if d["entrada_mux"] and roscar["topico_equipo"] and d["entrada_mux"] != roscar["topico_equipo"]:
        errores.append("entrada_mux difiere de topico_equipo en roscar1.json")
    for clave in ("plazo_io_s", "plazo_intercambio_s", "plazo_enlace_s", "plazo_inicio_s",
                  "lineal_quieto_m_s", "angular_quieto_rad_s"):
        if not isinstance(d[clave], (int, float)) or d[clave] <= 0:
            errores.append(f"{clave} debe ser positivo")
    if d.get("sellos", "origen") not in ("origen", "llegada"):
        errores.append("sellos debe ser origen o llegada")
    if d.get("reset", "tf") not in ("tf", "puente"):
        errores.append("reset debe ser tf (publicamos map → odom) o puente")
    marcos = d.get("marcos", {})
    if (set(marcos) != {"mapa", "odom", "base"} or not all(isinstance(v, str) and v for v in marcos.values())
            or len(set(marcos.values())) != 3):
        errores.append("marcos necesita tres nombres distintos: mapa, odom y base")
    return errores


# Cámara y tags.
def invalidos_vision(d):
    errores = []
    ids = [e["id_tag"] for e in d["estaciones"].values() if e["id_tag"] is not None]
    if len(set(ids)) != len(ids):
        errores.append("estaciones: un mismo id_tag en dos docks")
    for nombre, datos in d["estaciones"].items():
        base = {k: v for k, v in d.items() if k not in ("estaciones", "rafaga")}
        if completo(base) and completo(datos):
            try:
                from roscar.vision import CamaraDock
            except ModuleNotFoundError:
                return errores + ["Instalar numpy y opencv para validar la cámara"]
            errores += _intentar(f"vision.{nombre}", lambda: CamaraDock(**(base | datos)))
    return errores


# Carpeta y archivos de evidencia.
def invalidos_evidencia(d):
    errores = []
    if not d["bag_topicos"] or not all(isinstance(t, str) and t.startswith("/") for t in d["bag_topicos"] + d["bag_opcionales"]):
        errores.append("bag_topicos y bag_opcionales deben ser tópicos que empiezan por /")
    v = d["video"]
    if not v["fps"] >= 15 or v["min_ancho"] < 640 or v["min_alto"] < 480:
        errores.append("video: mínimo de 15 fps y 640x480")
    if not 0 < d["sensores_hz"] <= 10:
        errores.append("sensores_hz debe estar entre 0 y 10")
    return errores


# jetcobot.json: velocidades, tolerancias y lecturas de pinza distinguibles.
def invalidos_jetcobot(d):
    if not completo({k: v for k, v in d.items() if k not in ("limites_articulares_deg", "puerto_serie", "baudios")}):
        return []
    try:
        from jetcobot.brazo import config_desde_datos
        config_desde_datos(d)
    except (ValueError, TypeError, KeyError) as error:
        return [f"jetcobot: {error}"]
    lim = d["limites_articulares_deg"]
    if lim is not None and (len(lim) != 6 or any(len(r) != 2 or r[0] >= r[1] for r in lim)):
        return ["limites_articulares_deg necesita seis pares [min, max]"]
    return []


# moveit.json: grupo, articulaciones y parámetros de planificación.
def invalidos_moveit(d):
    if not all(isinstance(d[k], str) and d[k] for k in ("grupo", "base", "tcp", "envolvente_adjunta")) or not d["articulaciones"]:
        return []   # todavía por completar: se informa como pendiente
    try:
        from jetcobot.moveit import validar_datos
        validar_datos(d)
    except (ValueError, KeyError, TypeError) as error:
        return [f"moveit: {error}"]
    return []


# mesas.json: poses y ranuras de cada estación.
def invalidos_mesas(d):
    errores = []
    for nombre, datos in d.items():
        if completo(datos):
            errores += _intentar(nombre, lambda: cargar_mesa(datos, int(nombre[1:])))
    return errores


# Devuelve {archivo: (pendientes, inválidos)}.
def revisar(carpeta):
    """Devuelve {archivo: (pendientes, invalidos)}."""
    datos = {k: json.loads((Path(carpeta) / f).read_text(encoding="utf-8")) for k, f in ARCHIVOS.items()}
    comprobaciones = {"roscar": invalidos_roscar(datos["roscar"]),
                      "ros": invalidos_ros(datos["ros"], datos["roscar"]),
                      "vision": invalidos_vision(datos["vision"]),
                      "mesas": invalidos_mesas(datos["mesas"]),
                      "evidencia": invalidos_evidencia(datos["evidencia"]),
                      "jetcobot": invalidos_jetcobot(datos["jetcobot"]),
                      "moveit": invalidos_moveit(datos["moveit"])}
    sin_lista = {"moveit": ("articulaciones", "objetos_requeridos")}   # listas vacías: también faltan por completar
    return {ARCHIVOS[k]: (list(pendientes(datos[k])) + [c for c in sin_lista.get(k, ()) if not datos[k][c]], comprobaciones[k])
            for k in ARCHIVOS}


# Lo que impide correr la carrera (las mesas del brazo no cuentan).
def bloqueos(roscar, ros, vision):
    """Pendientes e inválidos que impiden correr la carrera (las mesas del brazo no cuentan)."""
    mensajes = [f"falta {origen}.{ruta}" for origen, d in (("roscar1", roscar), ("ros", ros), ("vision", vision))
                for ruta in pendientes(d)]
    return mensajes + invalidos_roscar(roscar) + invalidos_ros(ros, roscar) + invalidos_vision(vision)


# CLI: `--parcial` solo informa lo pendiente.
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--carpeta", default="configuracion")
    p.add_argument("--parcial", action="store_true", help="los null no cuentan como fallo")
    a = p.parse_args(argv)
    resultado = revisar(a.carpeta)
    hay_pendientes = hay_invalidos = False
    for archivo, (falta, mal) in resultado.items():
        estado = "completo" if not falta and not mal else f"{len(falta)} por medir, {len(mal)} inválidos"
        print(f"{archivo}: {estado}")
        for ruta in falta:
            print(f"   falta  {ruta}")
        for error in mal:
            print(f"   MAL    {error}")
        hay_pendientes |= bool(falta)
        hay_invalidos |= bool(mal)
    return 1 if hay_invalidos or (hay_pendientes and not a.parcial) else 0


if __name__ == "__main__":
    raise SystemExit(main())
