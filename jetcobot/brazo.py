"""Conecta con el JetCobot real vía pymycobot y lo expone con la interfaz mínima que usa la estrategia (BrazoBajoNivel)."""
import json  # JSON de configuración (jetcobot.json)
from math import isfinite  # isfinite: rechaza NaN/inf en velocidades y consignas
from pathlib import Path

from app_equipo.adaptador import ConfigBrazo  # ConfigBrazo: tolerancias y lecturas de la pinza validadas
from jetcobot.seguridad import exigir_puerto_libre  # se niega a abrir el puerto si otro proceso lo usa

# API obligatoria: nombre del método de pymycobot -> para qué se usa.
# Métodos de pymycobot que usan las herramientas; el diagnóstico informa cuáles tiene el firmware instalado.
API = {
    "get_coords": "leer coordenadas [x, y, z, rx, ry, rz]", "get_angles": "leer ángulos articulares",
    "send_coords": "mover a coordenadas", "send_angles": "mover a ángulos", "is_moving": "saber si se mueve",
    "stop": "detener el movimiento", "get_gripper_value": "leer la pinza", "set_gripper_value": "ordenar la pinza",
    "is_gripper_moving": "saber si la pinza se mueve", "release_all_servos": "soltar torque (enseñar a mano)",
}
# API opcional: si falta, la función correspondiente no está disponible (p. ej. focus_all_servos).
API_OPCIONAL = {
    "focus_all_servos": "recuperar torque para enseñanza manual",
    "get_joint_min_angle": "límite articular inferior", "get_joint_max_angle": "límite articular superior",
    "get_servo_voltages": "voltaje de los servos", "get_servo_temps": "temperatura de los servos",
    "get_robot_status": "estado del robot", "get_system_version": "versión del sistema",
}


# Normaliza una lectura del firmware: lista de n floats, o None si vino vacía/-1.
def lectura(valor, n=None):
    """pymycobot devuelve -1, None o listas vacías cuando no pudo leer: eso es None aquí."""
    if valor is None or isinstance(valor, (int, float)) or (hasattr(valor, "__len__") and not len(valor)):
        return None
    if n is not None and len(valor) != n:
        return None
    return [float(v) for v in valor]


# -1 o None del firmware significa «no pude leer» -> None.
def escalar(valor):
    return None if valor is None or valor in (-1, "-1") else valor


# Envoltorio de un objeto pymycobot (mc): sus métodos devuelven None ante lecturas vacías.
class BrazoPyMyCobot:
    def __init__(self, mc, modo_coords=1):
        self.mc, self.modo = mc, modo_coords  # mc: objeto MyCobot; modo: 1 = movimiento lineal en send_coords

    # Métodos de la API que el firmware instalado no tiene.
    def faltan(self, opcional=False):
        tabla = API_OPCIONAL if opcional else API
        return {n: d for n, d in tabla.items() if not callable(getattr(self.mc, n, None))}

    # Envía [x,y,z,rx,ry,rz] (mm y grados) con velocidad 1-100.
    def enviar_coords(self, coords, velocidad):
        if not isfinite(velocidad) or not 1 <= velocidad <= 100:
            raise ValueError("Velocidad fuera de 1–100")
        self.mc.send_coords(list(coords), int(velocidad), self.modo)

    def leer_coords(self):
        return lectura(self.mc.get_coords(), 6)

    def leer_angulos(self):
        return lectura(self.mc.get_angles(), 6)

    # True/False si el brazo se mueve; None si la lectura falló.
    def en_movimiento(self):
        v = escalar(self.mc.is_moving())
        return None if v is None else bool(v)

    # Orden de pinza 0-100 (0 cerrada, 100 abierta) con velocidad 1-100.
    def enviar_pinza(self, valor, velocidad):
        if not isfinite(valor) or not 0 <= valor <= 100 or not isfinite(velocidad) or not 1 <= velocidad <= 100:
            raise ValueError("Valor de pinza o velocidad fuera de rango")
        self.mc.set_gripper_value(int(round(valor)), int(velocidad))

    def leer_pinza(self):
        v = escalar(self.mc.get_gripper_value())
        return None if v is None else float(v)

    def pinza_en_movimiento(self):
        v = escalar(self.mc.is_gripper_moving())
        return None if v is None else bool(v)

    # stop() del firmware: no certifica la parada ni detiene la pinza.
    def detener(self):
        self.mc.stop()

    # Cierra el puerto serie si pymycobot lo permite.
    def desconectar(self):
        cerrar = getattr(self.mc, "close", None)
        if callable(cerrar):
            cerrar()

    # Libera servos para guiar a mano; bloqueado si no hay forma validada de recuperar el torque.
    def soltar_torque(self):
        if not callable(getattr(self.mc, "focus_all_servos", None)):
            raise RuntimeError("Enseñanza manual bloqueada: recuperación de torque no validada")
        self.mc.release_all_servos()

    # Vuelve a activar los servos (focus_all_servos).
    def recuperar_torque(self):
        self.mc.focus_all_servos()


# Lee jetcobot.json y devuelve (ConfigBrazo, datos crudos).
def cargar_config(ruta):
    """(ConfigBrazo, datos) desde configuracion/jetcobot.json; falla indicando qué falta medir."""
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    return config_desde_datos(datos), datos


# Construye ConfigBrazo; exige que todo lo medido esté en el JSON (null = sin medir).
def config_desde_datos(datos):
    pinza = datos["pinza"]
    # Campos obligatorios aún en null.
    faltan = [k for k in ("velocidad", "tolerancia_pos_mm", "tolerancia_ang_deg", "area_m", "inclinacion_deg") if datos.get(k) is None]
    faltan += [f"pinza.{k}" for k in ("abierta", "vacia", "con_pieza", "tolerancia") if pinza.get(k) is None]
    if faltan:
        raise ValueError("Completar en jetcobot.json: " + ", ".join(faltan))
    cfg = ConfigBrazo(velocidad=datos["velocidad"], tolerancia_pos_mm=datos["tolerancia_pos_mm"],
                      tolerancia_ang_deg=datos["tolerancia_ang_deg"], pinza_abierta=pinza["abierta"],
                      pinza_vacia=pinza["vacia"], pinza_con_pieza=pinza["con_pieza"], tolerancia_pinza=pinza["tolerancia"],
                      area_m=tuple(tuple(r) for r in datos["area_m"]), inclinacion_deg=tuple(datos["inclinacion_deg"]),
                      plazo_pinza_s=pinza.get("plazo_s", 3.), velocidad_max=datos.get("velocidad_max", 100),
                      orden_abrir=pinza.get("orden_abrir"), orden_cerrar=pinza.get("orden_cerrar"),
                      velocidad_pinza=pinza.get("velocidad"),
                      **{k: datos[k] for k in ("estable_s", "periodo_s") if datos.get(k) is not None})
    return cfg


# Abre la conexión real: puerto/baudios del JSON o de los argumentos.
def abrir_brazo(datos, puerto=None, baudios=None):
    """Conecta con pymycobot. Devuelve el BrazoPyMyCobot; el módulo se importa aquí para poder probar sin él."""
    puerto, baudios = puerto or datos.get("puerto_serie"), baudios or datos.get("baudios")
    if not puerto or not baudios:
        raise ValueError("Indicar el puerto serie y los baudios (--puerto, --baudios o jetcobot.json)")
    exigir_puerto_libre(puerto)
    import pymycobot
    # clase: MyCobot (el JSON usa «MyCobot»; pymycobot 3.4.6).
    clase = getattr(pymycobot, datos.get("clase", "MyCobot280"), None)
    if clase is None:
        raise ValueError(f"pymycobot no tiene la clase {datos.get('clase')}")
    return BrazoPyMyCobot(clase(puerto, int(baudios)), datos.get("modo_coords", 1))
