"""Construir la estrategia a partir de las mediciones de la estación seleccionada."""
from .estrategia import EstrategiaDeCambio
from .geometria import cargar_mesa


def preparar(brazo, estaciones, numero, ranura_confirmada, plazo_supervisor_s):
    mesa = cargar_mesa(estaciones[f"E{numero}"], numero)
    return EstrategiaDeCambio(numero, mesa, brazo, ranura_confirmada, plazo_supervisor_s)
