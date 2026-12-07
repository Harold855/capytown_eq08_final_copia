"""Puerto del brazo con confirmación física: un retorno normal significa que la operación terminó de verdad."""
from dataclasses import dataclass
from math import hypot  # distancia entre coordenadas leídas y destino
from time import monotonic, sleep  # reloj y pausa inyectables (virtuales en pruebas)
from typing import Protocol

from .geometria import angulo, finitos  # diferencia angular normalizada y validación numérica
from .puerto import comprobar_envio  # comprueba plazo y cancelación antes de cada orden


# Lo mínimo que hay que preguntarle al brazo (implementado por jetcobot/brazo.py).
class BrazoBajoNivel(Protocol):
    """Lo mínimo que hay que preguntarle al brazo. Las lecturas devuelven None si no se pudieron obtener.

    Coordenadas: [x, y, z] en mm y [rx, ry, rz] en grados. Pinza: valor 0–100 del fabricante.
    """
    def enviar_coords(self, coords: list, velocidad: float) -> None: ...
    def leer_coords(self) -> list | None: ...
    def leer_angulos(self) -> list | None: ...
    def en_movimiento(self) -> bool | None: ...
    def enviar_pinza(self, valor: float, velocidad: float) -> None: ...
    def leer_pinza(self) -> float | None: ...
    def pinza_en_movimiento(self) -> bool | None: ...
    def detener(self) -> None:
        """Detiene el movimiento en curso. No suelta torque: congelar es acción del supervisor."""
        ...


@dataclass(frozen=True)
# Tolerancias, lecturas de la pinza, área de trabajo y velocidades; sale de jetcobot.json.
class ConfigBrazo:
    velocidad: float                      # 1–100, velocidad de las órdenes
    tolerancia_pos_mm: float              # error de posición aceptado al confirmar
    tolerancia_ang_deg: float
    pinza_abierta: float                  # lectura con la pinza abierta
    pinza_vacia: float                    # lectura al cerrar sin pieza
    pinza_con_pieza: float                # lectura al cerrar sosteniendo la pieza
    tolerancia_pinza: float
    area_m: tuple                         # ((xmin, xmax), (ymin, ymax), (zmin, zmax)) del espacio validado
    inclinacion_deg: tuple | None = None  # (rx, ry) para los puntos que no la traen
    estable_s: float = .15                # tiempo quieto y en posición para dar por terminado el movimiento
    periodo_s: float = .05                # pausa entre lecturas; 0 si el propio puerto ya tarda (≈37 ms por lectura)
    plazo_pinza_s: float = 3.
    velocidad_max: int = 100
    orden_abrir: float | None = None      # consigna enviada para abrir (por defecto, la lectura de abierta)
    orden_cerrar: float | None = None     # consigna enviada para cerrar (por defecto, la lectura de vacía)
    velocidad_pinza: float | None = None  # velocidad de la pinza (por defecto, la del brazo)

    @property
    # Orden que se envía para abrir (por omisión, la lectura de abierta).
    def consigna_abrir(self):
        return self.pinza_abierta if self.orden_abrir is None else self.orden_abrir

    @property
    # Orden que se envía para cerrar.
    def consigna_cerrar(self):
        return self.pinza_vacia if self.orden_cerrar is None else self.orden_cerrar

    @property
    # Velocidad de la pinza (por omisión, la del brazo).
    def rapidez_pinza(self):
        return self.velocidad if self.velocidad_pinza is None else self.velocidad_pinza

    # Valida rangos y exige que «con pieza» y «vacía» se distingan.
    def __post_init__(self):
        if (type(self.velocidad_max) is not int or not finitos(self.velocidad)
                or not 1 <= self.velocidad <= self.velocidad_max <= 100):
            raise ValueError("Velocidad fuera de 1–100 o del máximo autorizado")
        if not all(finitos(v) and 0 <= v <= 100 for v in
                   (self.pinza_abierta, self.pinza_vacia, self.pinza_con_pieza)):
            raise ValueError("Las consignas y referencias de la pinza deben estar entre 0 y 100")
        if not all(v is None or (finitos(v) and 0 <= v <= 100) for v in (self.orden_abrir, self.orden_cerrar)):
            raise ValueError("Las órdenes de la pinza deben estar entre 0 y 100")
        if self.velocidad_pinza is not None and (not finitos(self.velocidad_pinza) or not 1 <= self.velocidad_pinza <= self.velocidad_max):
            raise ValueError("Velocidad de pinza fuera de 1 y el máximo autorizado")
        valores = (self.velocidad, self.tolerancia_pos_mm, self.tolerancia_ang_deg, self.pinza_abierta,
                   self.pinza_vacia, self.pinza_con_pieza, self.tolerancia_pinza, self.estable_s, self.periodo_s,
                   self.plazo_pinza_s)
        if (not finitos(*valores) or min(self.velocidad, self.tolerancia_pos_mm, self.tolerancia_ang_deg,
                                         self.tolerancia_pinza, self.plazo_pinza_s) <= 0
                or self.estable_s < 0 or self.periodo_s < 0 or len(self.area_m) != 3
                or any(len(r) != 2 or not finitos(*r) or r[0] >= r[1] for r in self.area_m)
                or abs(self.pinza_con_pieza - self.pinza_vacia) <= 2 * self.tolerancia_pinza
                or (self.inclinacion_deg is not None and not finitos(*self.inclinacion_deg))):
            raise ValueError("Configuración del brazo incompleta o incoherente (¿pinza con pieza y vacía indistinguibles?)")


# Implementa PuertoManiobra: espera la confirmación física y ordena detener() ante fallo.
class PuertoConfirmado:
    """Implementa PuertoManiobra sobre un BrazoBajoNivel esperando confirmación física de cada operación.

    `mover` espera a que la lectura de coordenadas coincida con el destino y el brazo esté quieto;
    `abrir` y `cerrar` leen la pinza. Ante plazo vencido o interrupción detiene el movimiento y lanza
    TimeoutError o Interrumpido; nunca devuelve True sin haberlo comprobado.
    """
    # marca que este puerto sí confirma cada operación
    confirma_operaciones = True

    def __init__(self, brazo: BrazoBajoNivel, config: ConfigBrazo, reloj=monotonic, esperar=sleep):
        self.brazo, self.cfg, self.reloj, self.esperar = brazo, config, reloj, esperar

    # -- validación previa a cualquier movimiento
    # Punto -> [x,y,z (mm), rx,ry,rz (°)] para el firmware.
    def coords_destino(self, p):
        """[x, y, z] en mm y [rx, ry, rz] en grados que se envían al brazo para este punto."""
        rx, ry = (p.rx, p.ry) if p.rx is not None else (self.cfg.inclinacion_deg or (None, None))
        if rx is None:
            raise ValueError("El punto no trae inclinación y el brazo no tiene una configurada")
        return [p.x * 1000, p.y * 1000, p.z * 1000, rx, ry, p.yaw]

    # Revisa que todos los puntos caben en el área de trabajo y tienen inclinación.
    def validar_recorrido(self, puntos):
        """Filtro cartesiano del banco. La validación de trayectorias la aporta MoveIt."""
        try:
            for p in puntos:
                self.coords_destino(p)
                if not all(lo <= v <= hi for v, (lo, hi) in zip((p.x, p.y, p.z), self.cfg.area_m)):
                    return False
        except ValueError:
            return False
        return True

    # -- esperas con plazo e interrupción
    # Espera a que `condicion()` se cumpla de forma estable durante estable_s; si no, detiene y lanza.
    def _esperar(self, condicion, plazo_s, cancelar, que):
        """Espera hasta que `condicion()` sea cierta de forma estable; si no, detiene el brazo y lanza la causa."""
        limite = self.reloj() + plazo_s
        desde = None
        while True:
            try:
                comprobar_envio(limite - self.reloj(), cancelar)
                cumple = condicion()
                comprobar_envio(limite - self.reloj(), cancelar)
            except TimeoutError as error:
                self._detener()
                raise TimeoutError(f"Venció el plazo esperando {que}") from error
            except Exception:
                self._detener()
                raise
            desde = (self.reloj() if desde is None else desde) if cumple else None
            if desde is not None and self.reloj() - desde >= self.cfg.estable_s:
                return
            self.esperar(min(self.cfg.periodo_s, max(limite - self.reloj(), 0.)))

    # stop() de mejor esfuerzo.
    def _detener(self):
        try:
            self.brazo.detener()
        except Exception:
            pass  # la parada es de mejor esfuerzo: el fallo original es el que se informa

    # -- operaciones
    # Envía coordenadas y espera: brazo quieto y a menos de tolerancia_pos_mm / tolerancia_ang_deg.
    def mover(self, punto, *, plazo_s=None, cancelar=None):
        destino = self.coords_destino(punto)
        if not self.validar_recorrido((punto,)):
            raise ValueError("Punto fuera del espacio validado del brazo")
        plazo = self.cfg.plazo_pinza_s * 10 if plazo_s is None else plazo_s
        comprobar_envio(plazo, cancelar)
        inicio = self.reloj()
        try:
            self.brazo.enviar_coords(destino, self.cfg.velocidad)
        except Exception:
            self._detener()
            raise

        # True cuando está quieto y en el destino.
        def en_posicion():
            if self.brazo.en_movimiento() is not False:
                return False
            c = self.brazo.leer_coords()
            return (c is not None and len(c) == 6 and finitos(*c)
                    and hypot(*(c[i] - destino[i] for i in range(3))) <= self.cfg.tolerancia_pos_mm
                    and all(abs(angulo(c[i] - destino[i])) <= self.cfg.tolerancia_ang_deg for i in (3, 4, 5)))
        self._esperar(en_posicion, plazo - (self.reloj() - inicio), cancelar, "llegar al punto")
        return True

    # Envía la orden de pinza, espera a que quede quieta y evalúa la lectura final.
    def _pinza(self, orden, alcanzado, plazo_s, cancelar, que):
        plazo = self.cfg.plazo_pinza_s if plazo_s is None else min(plazo_s, self.cfg.plazo_pinza_s)
        comprobar_envio(plazo, cancelar)
        inicio = self.reloj()
        try:
            self.brazo.enviar_pinza(orden, self.cfg.rapidez_pinza)
        except Exception:
            self._detener()
            raise

        # pinza quieta y lectura válida
        def quieta():
            return self.brazo.pinza_en_movimiento() is False and self.brazo.leer_pinza() is not None
        self._esperar(quieta, plazo - (self.reloj() - inicio), cancelar, que)
        return alcanzado(self.brazo.leer_pinza())

    # True solo si la lectura final es la de abierta.
    def abrir(self, *, plazo_s=None, cancelar=None):
        abierta = self._pinza(self.cfg.consigna_abrir, lambda v: v is not None and abs(v - self.cfg.pinza_abierta) <= self.cfg.tolerancia_pinza,
                              plazo_s, cancelar, "abrir la pinza")
        if not abierta:
            raise RuntimeError("La pinza no quedó abierta")
        return True

    def cerrar_sin_pieza(self, *, plazo_s=None, cancelar=None):
        """Para diagnóstico: True si la pinza llegó a la lectura de vacía (no hay nada entre los dedos)."""
        return self._pinza(self.cfg.consigna_cerrar, lambda v: v is not None and abs(v - self.cfg.pinza_vacia) <= self.cfg.tolerancia_pinza,
                           plazo_s, cancelar, "cerrar la pinza vacía")

    def cerrar(self, *, plazo_s=None, cancelar=None):
        """True solo si la lectura final corresponde a la pieza sostenida (ni vacía ni desconocida)."""
        return self._pinza(self.cfg.consigna_cerrar,
                           lambda v: v is not None and abs(v - self.cfg.pinza_con_pieza) <= self.cfg.tolerancia_pinza,
                           plazo_s, cancelar, "cerrar la pinza")
