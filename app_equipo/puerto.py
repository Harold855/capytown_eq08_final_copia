"""Piezas comunes del puerto del brazo: interrupción y paso de argumentos opcionales."""
import inspect
from math import isfinite


class Interrumpido(RuntimeError):
    """El supervisor pidió interrumpir la maniobra."""


def comprobar_envio(plazo_s, cancelar):
    if cancelar is not None and cancelar.is_set():
        raise Interrumpido("Maniobra interrumpida por el supervisor")
    if plazo_s is not None and (not isfinite(plazo_s) or plazo_s <= 0):
        raise TimeoutError("Sin plazo para enviar la orden")


def aceptados(funcion, **opciones):
    """Solo las opciones que `funcion` declara (o todas si acepta **kwargs). Un puerto que no sabe de plazos sigue funcionando."""
    try:
        parametros = inspect.signature(funcion).parameters
    except (TypeError, ValueError):
        return {}
    if any(p.kind is p.VAR_KEYWORD for p in parametros.values()):
        return opciones
    return {k: v for k, v in opciones.items() if k in parametros}
