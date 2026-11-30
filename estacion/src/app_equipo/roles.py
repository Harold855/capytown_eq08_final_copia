# Los cuatro roles de la estación.

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional

from .puerto import Pieza


@dataclass(frozen=True)
class Rol:
    estacion: int
    retira: Optional[Pieza]
    coloca: Optional[Pieza]


ROLES: Dict[int, Rol] = {
    1: Rol(1, None, 'A'),
    2: Rol(2, 'A', 'B'),
    3: Rol(3, 'B', 'C'),
    4: Rol(4, 'C', None),
}
PIEZAS_POR_BANDEJA = 4

