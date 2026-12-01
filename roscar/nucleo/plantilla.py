"""Enlace entre la misión síncrona y las confirmaciones de la plantilla del curso."""
from contextlib import closing
from dataclasses import dataclass
from typing import Protocol

from app_equipo.geometria import finitos
from .carrera import Carrera
from .tipos import Lectura, Respuesta, SolicitudNoEnviada
from .movimiento import Ejecutor, Limites, Sintonizacion
from .navegacion import Escalas, Marco


@dataclass(frozen=True)
class Estado:
    en_carrera: bool
    verde: bool
    turno: bool
    enlace_vigente: bool

    def habilitado(self):
        return all(v is True for v in (self.en_carrera, self.verde, self.turno, self.enlace_vigente))


class ServidoresDelCurso(Protocol):
    """Callbacks locales. Cada espera usa un plazo finito y atiende revocaciones."""
    def estado(self) -> Estado: ...
    def twist(self, topico, lineal, angular) -> None: ...
    def confirmado_quieto(self, desde) -> float: ...
    def primer_movimiento_desde(self, instante) -> float | None: ...
    def observacion(self, estacion, desde) -> Lectura: ...
    def estado_estacion(self, estacion) -> str | None:
        """Estado vigente del puente para esta tanda y estación; None si es desconocido."""
        ...
    def cambio_en_turno(self, estacion, pose, trae, *, sin_estado=False) -> Respuesta: ...
    def aplicar_reset(self, pose_mapa) -> bool | None:
        """Confirmar el reset. Devolver None si el servicio no está disponible."""
        ...


class Plantilla:
    def __init__(self, io: ServidoresDelCurso, motor: Ejecutor, permitir_sin_estado=False):
        self.io, self.motor = io, motor
        self._sector = None
        self.permitir_sin_estado = permitir_sin_estado
        self._estado_visto = {}

    def autorizado(self):
        return self.io.estado().habilitado()

    def detener(self):
        if self._sector is None:
            self.motor.detener()
        else:
            sector, self._sector = self._sector, None
            sector.close()

    def confirmar_freno(self):
        self.detener()
        return self._quieto_desde()

    def _quieto_desde(self):
        desde = self.motor.ultimo_freno
        marca = self.io.confirmado_quieto(desde)
        if not finitos(desde, marca) or not desde <= marca <= self.motor.reloj():
            raise RuntimeError("Falta una confirmación actual de reposo")
        return marca

    def leer_tag(self, estacion, posterior_a):
        return self.io.observacion(estacion, posterior_a)

    def ajustar(self, orden):
        with closing(self.motor.pulsos(orden.giro_inicial_deg, orden.recta_m,
                                       orden.giro_final_deg)) as pasos:
            for _ in pasos:
                pass
        self._quieto_desde()

    def estado_estacion(self, estacion):
        estado = self.io.estado_estacion(estacion)
        self._estado_visto[estacion] = estado
        return estado

    def intercambiar(self, estacion, pose, trae):
        visto = self._estado_visto.get(estacion, "")
        estado = self.io.estado_estacion(estacion)
        sin_estado = visto is None and estado is None and self.permitir_sin_estado
        if not self.autorizado() or (estado != "ESPERANDO" and not sin_estado):
            raise SolicitudNoEnviada(f"El permiso o el estado de E{estacion} cambió antes del envío")
        return self.io.cambio_en_turno(estacion, pose, trae, sin_estado=sin_estado)

    def reset_confirmado(self, pose_mapa):
        return self.io.aplicar_reset(pose_mapa)

    def iniciar_tramo(self, tramo):
        inicio = self.motor.reloj()
        self._sector = self.motor.pulsos(tramo.giro_deg, tramo.distancia_m)
        for _ in self._sector:
            marca = self.io.primer_movimiento_desde(inicio)
            if marca is not None:
                return marca
        self._sector = None
        raise RuntimeError("El sector terminó sin confirmación de arranque")

    def esperar_llegada_y_frenar(self, estacion):
        if self._sector is None:
            raise RuntimeError("No hay sector en ejecución")
        sector, self._sector = self._sector, None
        with closing(sector) as pasos:
            for _ in pasos:
                pass
        return self._quieto_desde()


def preparar(io, datos, entrada_mux_verificada, registro=None):
    """La entrada autorizada se obtiene de la configuración real del mux del curso."""
    s = Sintonizacion(**datos["sintonizacion"])
    motor = Ejecutor(io.twist, lambda: io.estado().habilitado(), s,
                     datos["topico_equipo"], entrada_mux_verificada, limites=Limites(**datos["limites"]))
    docks = {int(n): Marco(*p) for n, p in datos["docks_mapa"].items()}
    acople = datos["acople"]
    puerto = Plantilla(io, motor, acople.get("permitir_sin_estado", False))
    return Carrera(puerto, datos["equipo"], docks, Escalas(**datos["escalas"]),
                   registro=registro, **acople, **datos.get("presupuesto", {}))
