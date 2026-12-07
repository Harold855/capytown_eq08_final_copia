"""Estrategia del cambio de pieza E1-E4: planifica la secuencia y la ejecuta por el puerto del brazo con confirmaciones."""
from dataclasses import dataclass
from threading import Event, Lock  # Lock: una sola maniobra a la vez; Event: cancelación desde el supervisor
from time import monotonic  # reloj por omisión (se inyecta uno virtual en pruebas)
from typing import Protocol  # Protocol: interfaz que debe cumplir el puerto del brazo

from .geometria import Mesa, PoseDock, Punto, finitos  # Mesa: poses de la estación; PoseDock: pose del carrito; Punto: pose del TCP
from .puerto import Interrumpido, aceptados  # Interrumpido: corte del supervisor; aceptados: pasa plazo/cancelar solo si el puerto los admite

# Rol de cada estación: (pieza que recibe del carrito, pieza que entrega).
INTERCAMBIOS = {1: (None, "A"), 2: ("A", "B"), 3: ("B", "C"), 4: ("C", None)}


# Interfaz del brazo que usa la estrategia: validar_recorrido, mover, abrir, cerrar (True = confirmado).
class PuertoManiobra(Protocol):
    """Adaptar al BrazoJetCobot inyectado.

    Contrato: `mover` y `abrir` devuelven True solo cuando la operación terminó de verdad, o lanzan
    una excepción; un retorno None no se toma como éxito (ver `exigir_confirmacion`). Si declaran los
    parámetros opcionales `plazo_s` (segundos restantes de la maniobra) y `cancelar` (threading.Event
    que activa `interrumpir`), deben dejar de esperar al vencer el plazo o al activarse el evento.
    """
    def validar_recorrido(self, puntos: tuple[Punto, ...]) -> bool: ...
    def mover(self, punto: Punto) -> bool: ...
    def abrir(self) -> bool: ...
    def cerrar(self) -> bool:
        """Devolver True solo cuando se confirme que la pinza sostiene la pieza."""
        ...


@dataclass(frozen=True)
# Un paso del plan: acción (mover/abrir/cerrar), punto y detalle.
class Paso:
    accion: str
    punto: Punto | None = None
    detalle: str = ""


@dataclass(frozen=True)
# Lo que devuelve cambiar(): ok, pieza_dejo, t_cambio y el error si falló.
class ResultadoCambio:
    ok: bool
    pieza_dejo: str | None
    t_cambio: float
    error: str | None = None


# Plan de un cambio: por cada traslado (cuna->recepción, entrega->cuna) 8 pasos, y al final el reposo.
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
        # alto/salida: mismo x,y a la altura de tránsito (para subir y bajar en vertical)
        alto = origen.elevado(mesa.z_transito)
        salida = destino.elevado(mesa.z_transito)
        pasos.extend((Paso("mover", alto), Paso("mover", origen),
                      Paso("cerrar", detalle=detalle), Paso("mover", alto),
                      Paso("mover", salida), Paso("mover", destino),
                      Paso("abrir", detalle=detalle), Paso("mover", salida)))
    pasos.append(Paso("mover", mesa.reposo))
    return pasos


# Una instancia por estación y tanda; `ranura` cuenta las vueltas ya hechas (0-4).
class EstrategiaDeCambio:
    # limite_cambio_s: plazo de la maniobra; exigir_confirmacion: un retorno distinto de True detiene la secuencia.
    def __init__(self, estacion: int, mesa: Mesa, brazo: PuertoManiobra,
                 ranura_inicial: int, limite_cambio_s: float, reloj=monotonic, exigir_confirmacion=True):
        if (estacion not in INTERCAMBIOS or type(ranura_inicial) is not int
                or not 0 <= ranura_inicial <= 4
                or not finitos(limite_cambio_s) or limite_cambio_s <= 0):
            raise ValueError("Revisar estación, inventario y plazo del supervisor")
        self.estacion, self.mesa, self.brazo = estacion, mesa, brazo
        self.ranura, self.limite, self.reloj = ranura_inicial, limite_cambio_s, reloj
        self.exigir_confirmacion = exigir_confirmacion
        self.requiere_revision = False  # True tras un fallo: se rechazan nuevas solicitudes hasta reconciliar cuna, pinza y bandejas
        self.ultimo_registro = []  # (Paso, segundos) de los pasos confirmados
        self._turno, self._cancelar = Lock(), Event()

    # Corte desde otro hilo (bandera roja, tiempo máximo).
    def interrumpir(self):
        """El supervisor la llama (desde otro hilo) para cortar la maniobra: las esperas del puerto terminan
        y no se inicia ningún paso más. La estrategia no suelta torque ni congela: eso lo hace el supervisor."""
        self._cancelar.set()

    # Punto de entrada del supervisor: valida, valida el recorrido completo y ejecuta paso a paso.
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
            self._cancelar.clear()
            # Acepta también el PoseDock estructural del curso.
            local = PoseDock(pose.dx, pose.dy, pose.dth)
            # rechazo previo: pieza equivocada, pose fuera de 4 cm/6° o ranuras agotadas
            if pieza_trae != entrada or not local.en_tolerancia() or self.ranura == 4:
                return resultado(False, error="Pieza, acople o inventario inválido")
            pasos = planificar(self.mesa, self.estacion, self.ranura, local)
            puntos = tuple(p.punto for p in pasos if p.punto is not None)
            validar = self.brazo.validar_recorrido
            opciones = aceptados(validar, plazo_s=self.limite - (self.reloj() - inicio),
                                 cancelar=self._cancelar)
            if validar(puntos, **opciones) is not True:
                return resultado(False, error="Trayectoria fuera del espacio validado")
            # Lanza si hubo interrupción o venció el plazo.
            def comprobar_plazo():
                if self._cancelar.is_set():
                    raise Interrumpido("Maniobra interrumpida por el supervisor")
                if self.reloj() - inicio > self.limite:
                    raise TimeoutError("Venció el plazo de maniobra")
            for paso in pasos:
                comprobar_plazo()
                self.requiere_revision = True
                operacion = (self.brazo.mover if paso.punto is not None
                             else self.brazo.abrir if paso.accion == "abrir" else self.brazo.cerrar)
                opciones = aceptados(operacion, plazo_s=self.limite - (self.reloj() - inicio), cancelar=self._cancelar)
                confirmado = operacion(paso.punto, **opciones) if paso.punto is not None else operacion(**opciones)
                if paso.accion == "cerrar" and confirmado is not True:
                    raise RuntimeError("Agarre sin confirmar: pinza vacía o estado desconocido")
                if confirmado is False:
                    raise RuntimeError(f"El puerto rechazó {paso.accion}")
                if confirmado is not True and self.exigir_confirmacion:
                    raise RuntimeError(f"{paso.accion} sin confirmar: el puerto devolvió {confirmado!r}, no True")
                self.ultimo_registro.append((paso, self.reloj() - inicio))
                comprobar_plazo()
            self.ranura += 1
            self.requiere_revision = False
            return resultado(True, salida)
        except Exception as fallo:
            return resultado(False, error=str(fallo))
        finally:
            self._turno.release()
