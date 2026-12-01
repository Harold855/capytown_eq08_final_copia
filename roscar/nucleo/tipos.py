"""Tipos compartidos entre la carrera, el pit y los adaptadores."""
from dataclasses import dataclass
from typing import Protocol

from app_equipo.geometria import PoseDock
from .navegacion import Ajuste, Marco, Tramo


@dataclass(frozen=True)
class Lectura:
    estacion: int
    instante: float
    pose: PoseDock


@dataclass(frozen=True)
class Respuesta:
    estacion: int
    equipo: int
    instante: float  # recepción local, posterior al envío de esta solicitud
    ok: bool
    pieza_dejo: str | None
    rechazo_previo_verificado: bool = False


class PuertoCarro(Protocol):
    def autorizado(self) -> bool: ...
    def detener(self) -> None: ...
    def confirmar_freno(self) -> float: ...
    def leer_tag(self, estacion: int, posterior_a: float) -> Lectura: ...
    def ajustar(self, orden: Ajuste) -> None: ...
    def estado_estacion(self, estacion: int) -> str | None: ...
    def intercambiar(self, estacion: int, pose: PoseDock, trae: str | None) -> Respuesta: ...
    def reset_confirmado(self, pose_mapa: Marco) -> bool | None: ...
    def iniciar_tramo(self, tramo: Tramo) -> float: ...
    def esperar_llegada_y_frenar(self, estacion: int) -> float: ...


class FalloDeCarrera(RuntimeError):
    pass


class SolicitudNoEnviada(FalloDeCarrera):
    """El puerto confirma que no publicó la solicitud."""
