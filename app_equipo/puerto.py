"""Piezas comunes del puerto del brazo: interrupción y paso de argumentos opcionales."""
import inspect


class Interrumpido(RuntimeError):
    """El supervisor pidió interrumpir la maniobra."""


def aceptados(funcion, **opciones):
    """Solo las opciones que `funcion` declara (o todas si acepta **kwargs). Un puerto que no sabe de plazos sigue funcionando."""
    try:
        parametros = inspect.signature(funcion).parameters
    except (TypeError, ValueError):
        return {}
    if any(p.kind is p.VAR_KEYWORD for p in parametros.values()):
        return opciones
    return {k: v for k, v in opciones.items() if k in parametros}
