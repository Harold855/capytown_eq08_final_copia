"""Historial local de un intercambio. El llamador serializa los callbacks."""
from dataclasses import dataclass

from .carrera import Respuesta


@dataclass
class Seguimiento:
    estacion: int
    equipo: int
    envio: float
    estado_inicial: str | None

    def __post_init__(self):
        self.interrumpido = self.estado_inicial != "ESPERANDO"

    def actualizar(self, estado):
        if estado not in ("ESPERANDO", "LIBRE"):
            self.interrumpido = True

    def resultado(self, instante, ok, pieza, historial_ordenado):
        previo = (ok is False and pieza is None and historial_ordenado is True
                  and instante > self.envio and not self.interrumpido)
        return Respuesta(self.estacion, self.equipo, instante, ok, pieza, previo)
