"""Piezas comunes del puerto: interrupción y paso de argumentos opcionales (plazo, cancelar)."""
import inspect  # inspect.signature: qué parámetros declara una función
from math import isfinite


# El supervisor cortó la maniobra.
class Interrumpido(RuntimeError):
    """El supervisor pidió interrumpir la maniobra."""


# Antes de enviar una orden: lanza si hay cancelación o no queda plazo.
def comprobar_envio(plazo_s, cancelar):
    if cancelar is not None and cancelar.is_set():
        raise Interrumpido("Maniobra interrumpida por el supervisor")
    if plazo_s is not None and (not isfinite(plazo_s) or plazo_s <= 0):
        raise TimeoutError("Sin plazo para enviar la orden")


# Filtra `opciones` a las que la función acepta (un puerto sin plazos sigue funcionando).
def aceptados(funcion, **opciones):
    """Solo las opciones que `funcion` declara (o todas si acepta **kwargs). Un puerto que no sabe de plazos sigue funcionando."""
    try:
        parametros = inspect.signature(funcion).parameters
    except (TypeError, ValueError):
        return {}
    if any(p.kind is p.VAR_KEYWORD for p in parametros.values()):
        return opciones
    return {k: v for k, v in opciones.items() if k in parametros}
