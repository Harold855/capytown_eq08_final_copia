# Tipos del contrato de la app del equipo y puerto del brazo.

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Protocol, Sequence

Pieza = str
Pose6 = Sequence[float]


@dataclass(frozen=True)
class PoseDock:
    dx: float
    dy: float
    dth: float


@dataclass(frozen=True)
class ResultadoCambio:
    ok: bool
    pieza_dejo: Optional[Pieza] = None
    t_cambio: Optional[float] = None
    error: Optional[str] = None


class BrazoJetCobot(Protocol):

    def mover_coords(self, pose: Pose6) -> bool: ...

    def abrir_pinza(self) -> bool: ...

    def cerrar_pinza(self) -> str:
        ...

    def soltar_torque(self) -> None: ...


class EstrategiaDeCambio(Protocol):
    def cambiar(self, pose: PoseDock, pieza_trae: Optional[Pieza]) -> ResultadoCambio: ...

