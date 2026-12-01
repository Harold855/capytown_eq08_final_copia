"""Una instancia por estación y tanda, creada por el supervisor con su puerto."""
from dataclasses import dataclass
from threading import Lock
from time import monotonic
from typing import Protocol

from .geometria import Mesa, PoseDock, Punto, finitos

INTERCAMBIOS = {1: (None, "A"), 2: ("A", "B"), 3: ("B", "C"), 4: ("C", None)}


class PuertoManiobra(Protocol):
    """Adaptar al BrazoJetCobot inyectado. Todos los movimientos son confirmados."""
    def validar_recorrido(self, puntos: tuple[Punto, ...]) -> bool: ...
    def mover(self, punto: Punto) -> None: ...
    def abrir(self) -> None: ...
    def cerrar(self) -> bool:
        """Devolver True solo cuando se confirme que la pinza sostiene la pieza."""
        ...


@dataclass(frozen=True)
class Paso:
    accion: str
    punto: Punto | None = None
    detalle: str = ""


@dataclass(frozen=True)
class ResultadoCambio:
    ok: bool
    pieza_dejo: str | None
    t_cambio: float
    error: str | None = None


def planificar(mesa, estacion, ranura, pose):
    cuna = mesa.cuna(pose)
    traslados = []
    if estacion > 1:
        traslados.append((cuna, mesa.recepciones[ranura], "a recepción"))
    if estacion < 4:
        traslados.append((mesa.entregas[ranura], cuna, "a cuna"))
    pasos = []
    for origen, destino, detalle in traslados:
        if max(origen.z, destino.z) >= mesa.z_transito:
            raise ValueError("El plano de tránsito debe quedar sobre ambas piezas")
        alto = origen.elevado(mesa.z_transito)
        salida = destino.elevado(mesa.z_transito)
        pasos.extend((Paso("mover", alto), Paso("mover", origen),
                      Paso("cerrar", detalle=detalle), Paso("mover", alto),
                      Paso("mover", salida), Paso("mover", destino),
                      Paso("abrir", detalle=detalle), Paso("mover", salida)))
    pasos.append(Paso("mover", mesa.reposo))
    return pasos


class EstrategiaDeCambio:
    def __init__(self, estacion: int, mesa: Mesa, brazo: PuertoManiobra,
                 ranura_inicial: int, limite_cambio_s: float, reloj=monotonic):
        if (estacion not in INTERCAMBIOS or type(ranura_inicial) is not int
                or not 0 <= ranura_inicial <= 4
                or not finitos(limite_cambio_s) or limite_cambio_s <= 0):
            raise ValueError("Revisar estación, inventario y plazo del supervisor")
        self.estacion, self.mesa, self.brazo = estacion, mesa, brazo
        self.ranura, self.limite, self.reloj = ranura_inicial, limite_cambio_s, reloj
        self.requiere_revision = False
        self.ultimo_registro = []
        self._turno = Lock()

    def cambiar(self, pose: PoseDock, pieza_trae: str | None) -> ResultadoCambio:
        inicio = self.reloj()
        def resultado(ok, pieza=None, error=None):
            return ResultadoCambio(ok, pieza, self.reloj() - inicio, error)
        if not self._turno.acquire(blocking=False):
            return resultado(False, error="Maniobra en curso")
        try:
            entrada, salida = INTERCAMBIOS[self.estacion]
            if self.requiere_revision:
                return resultado(False, error="Reconciliar cuna, pinza y bandejas")
            self.ultimo_registro = []
            # Acepta también el PoseDock estructural del curso.
            local = PoseDock(pose.dx, pose.dy, pose.dth)
            if pieza_trae != entrada or not local.en_tolerancia() or self.ranura == 4:
                return resultado(False, error="Pieza, acople o inventario inválido")
            pasos = planificar(self.mesa, self.estacion, self.ranura, local)
            puntos = tuple(p.punto for p in pasos if p.punto is not None)
            if self.brazo.validar_recorrido(puntos) is not True:
                return resultado(False, error="Trayectoria fuera del espacio validado")
            def comprobar_plazo():
                if self.reloj() - inicio > self.limite:
                    raise TimeoutError("Venció el plazo de maniobra")
            for paso in pasos:
                comprobar_plazo()
                self.requiere_revision = True
                if paso.punto is not None:
                    confirmado = self.brazo.mover(paso.punto)
                elif paso.accion == "abrir":
                    confirmado = self.brazo.abrir()
                else:
                    confirmado = self.brazo.cerrar()
                    if confirmado is not True:
                        raise RuntimeError("Agarre sin confirmar: pinza vacía o estado desconocido")
                if confirmado is False:
                    raise RuntimeError(f"El puerto rechazó {paso.accion}")
                self.ultimo_registro.append((paso, self.reloj() - inicio))
                comprobar_plazo()
            self.ranura += 1
            self.requiere_revision = False
            return resultado(True, salida)
        except Exception as fallo:
            return resultado(False, error=str(fallo))
        finally:
            self._turno.release()
