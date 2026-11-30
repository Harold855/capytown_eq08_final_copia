# Estimadores de las escalas de distancia `cd` y de giro `ca` (sección 1.4.4 a 1.4.7 de la división).

from __future__ import annotations

import csv
import dataclasses
import math
import os
import tempfile
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from comun import yaml_estricto as ye
from geometria_dock.transformaciones import Pose2D

from .planificador import LIMITES_ESCALA, Comando, Escalas, actualizar_escalas, medir_tramo

ALPHA_REF = 0.35
VERSION_ARCHIVO = 1
TOL_VELOCIDAD = 1e-6


def _finitos(*v: float) -> bool:
    return all(isinstance(x, (int, float)) and math.isfinite(x) for x in v)


def _pose_ok(p: Optional[Pose2D]) -> bool:
    return p is not None and _finitos(p.x, p.y, p.th)


@dataclass(frozen=True)
class Registro:
    k: int
    t: Optional[float]
    v: float
    w: float
    L_cmd: float
    phi_cmd: float
    dist_medida: float
    giro_medido: float
    razon_cd: Optional[float]
    razon_ca: Optional[float]
    cd_antes: float
    ca_antes: float
    cd_despues: float
    ca_despues: float
    uso_cd: bool
    uso_ca: bool
    motivo_cd: Optional[str]
    motivo_ca: Optional[str]


class EstimadorEscalas:
    def __init__(self, escalas: Escalas = Escalas(), alpha: float = ALPHA_REF, *, proteger: bool = True,
                 robot: Optional[str] = None, v_ref: Optional[float] = None, w_ref: Optional[float] = None,
                 ventana: int = 4, tol_convergencia: float = 0.01) -> None:
        if not _finitos(alpha) or not 0 < alpha <= 1:
            raise ValueError('alpha debe estar en (0, 1]')
        if ventana < 2 or not _finitos(tol_convergencia) or tol_convergencia <= 0:
            raise ValueError('ventana >= 2 y tol_convergencia > 0')
        for nombre, val in (('v_ref', v_ref), ('w_ref', w_ref)):
            if val is not None and (not _finitos(val) or val <= 0):
                raise ValueError(f'{nombre} debe ser positiva y finita')
        self._esc, self._alpha, self._proteger = escalas, alpha, proteger
        self._robot, self._v_ref, self._w_ref = robot, v_ref, w_ref
        self._ventana, self._tol = ventana, tol_convergencia
        self._reg: List[Registro] = []
        self._congelado: Optional[str] = None

    @property
    def escalas(self) -> Escalas:
        return self._esc

    @property
    def alpha(self) -> float:
        return self._alpha

    @property
    def robot(self) -> Optional[str]:
        return self._robot

    @property
    def perfil(self) -> Tuple[Optional[float], Optional[float]]:
        return self._v_ref, self._w_ref

    @property
    def registros(self) -> Tuple[Registro, ...]:
        return tuple(self._reg)

    @property
    def congelado(self) -> bool:
        return self._congelado is not None

    def congelar(self, motivo: str = 'manual') -> None:
        self._congelado = motivo or 'manual'

    def descongelar(self) -> None:
        self._congelado = None

    def observar(self, inicio: Optional[Pose2D], fin: Optional[Pose2D], cmd: Comando, t: Optional[float] = None) -> Registro:
        if not _finitos(cmd.phi_cmd, cmd.L_cmd, cmd.v, cmd.w):
            raise ValueError('comando no finito')
        antes = self._esc
        razon_cd = razon_ca = None
        uso_cd = uso_ca = False
        motivo_cd = motivo_ca = None
        d_med = g_med = float('nan')

        if not (_pose_ok(inicio) and _pose_ok(fin)):
            motivo_cd = motivo_ca = 'medicion_invalida'
        else:
            d_med, g_med = medir_tramo(inicio, fin)
            if cmd.L_cmd != 0:
                razon_cd = d_med / cmd.L_cmd
            if cmd.phi_cmd != 0:
                razon_ca = g_med / cmd.phi_cmd
            res = actualizar_escalas(antes, cmd, d_med, g_med, self._alpha, proteger=self._proteger)
            cd, ca = res.escalas.cd, res.escalas.ca
            uso_cd, uso_ca, motivo_cd, motivo_ca = res.uso_cd, res.uso_ca, res.motivo_cd, res.motivo_ca

            if uso_cd and self._v_ref is not None and abs(cmd.v - self._v_ref) > TOL_VELOCIDAD:
                cd, uso_cd, motivo_cd = antes.cd, False, 'velocidad_distinta'
            if uso_ca and self._w_ref is not None and abs(abs(cmd.w) - self._w_ref) > TOL_VELOCIDAD:
                ca, uso_ca, motivo_ca = antes.ca, False, 'velocidad_angular_distinta'
            if self._congelado is not None:
                cd, ca = antes.cd, antes.ca
                if uso_cd:
                    uso_cd, motivo_cd = False, 'congelado'
                if uso_ca:
                    uso_ca, motivo_ca = False, 'congelado'
            else:
                if uso_cd and self._v_ref is None:
                    self._v_ref = cmd.v
                if uso_ca and self._w_ref is None:
                    self._w_ref = abs(cmd.w)
                self._esc = Escalas(cd, ca)

        reg = Registro(len(self._reg), t, cmd.v, cmd.w, cmd.L_cmd, cmd.phi_cmd, d_med, g_med, razon_cd, razon_ca,
                       antes.cd, antes.ca, self._esc.cd, self._esc.ca, uso_cd, uso_ca, motivo_cd, motivo_ca)
        self._reg.append(reg)
        return reg

    def convergencia(self) -> Dict[str, bool]:
        out = {}
        for nombre, uso, valor in (('cd', 'uso_cd', 'cd_despues'), ('ca', 'uso_ca', 'ca_despues')):
            ult = [getattr(r, valor) for r in self._reg if getattr(r, uso)][-self._ventana:]
            out[nombre] = len(ult) >= self._ventana and (max(ult) - min(ult)) < self._tol
        return out

    def convergio(self) -> bool:
        return all(self.convergencia().values())

    def a_dict(self) -> dict:
        return {'version': VERSION_ARCHIVO, 'robot': self._robot,
                'escalas': {'cd': self._esc.cd, 'ca': self._esc.ca},
                'perfil': {'v_ref': self._v_ref, 'w_ref': self._w_ref},
                'estimador': {'alpha': self._alpha, 'proteger': self._proteger, 'ventana': self._ventana,
                              'tol_convergencia': self._tol},
                'observaciones': len(self._reg)}

    def guardar(self, ruta: str) -> None:
        datos = ye.volcar(self.a_dict(), 'Estado del estimador de escalas, generado por EstimadorEscalas.guardar.\n'
                                         'No editar a mano: la semilla editable es carrito/config/calibracion.yaml.')
        carpeta = os.path.dirname(os.path.abspath(ruta))
        fd, tmp = tempfile.mkstemp(dir=carpeta, prefix='.calibracion_', suffix='.tmp')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(datos)
            os.replace(tmp, ruta)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    @classmethod
    def cargar(cls, ruta: str, robot_esperado: Optional[str] = None) -> 'EstimadorEscalas':
        d = ye.cargar_mapeo(ruta)
        ye.exigir_claves(d, 'calibracion', ('version', 'robot', 'escalas', 'perfil', 'estimador'),
                         ('observaciones',))
        if d['version'] != VERSION_ARCHIVO or isinstance(d['version'], bool):
            raise ValueError('versión de calibración desconocida')
        robot = ye.texto(d, 'robot', 'calibracion', permitir_none=True)
        if robot_esperado is not None and robot != robot_esperado:
            raise ValueError(f'la calibración es del robot {robot!r}, no de {robot_esperado!r}')
        esc = ye.seccion(d, 'escalas', 'calibracion')
        ye.exigir_claves(esc, 'calibracion.escalas', ('cd', 'ca'))
        lo, hi = LIMITES_ESCALA
        cd = ye.numero(esc, 'cd', 'calibracion.escalas', lo, hi)
        ca = ye.numero(esc, 'ca', 'calibracion.escalas', lo, hi)
        per = ye.seccion(d, 'perfil', 'calibracion')
        ye.exigir_claves(per, 'calibracion.perfil', ('v_ref', 'w_ref'))
        v_ref = ye.numero(per, 'v_ref', 'calibracion.perfil', 0, exclusivo_min=True, permitir_none=True)
        w_ref = ye.numero(per, 'w_ref', 'calibracion.perfil', 0, exclusivo_min=True, permitir_none=True)
        est = ye.seccion(d, 'estimador', 'calibracion')
        ye.exigir_claves(est, 'calibracion.estimador', ('alpha', 'proteger', 'ventana', 'tol_convergencia'))
        alpha = ye.numero(est, 'alpha', 'calibracion.estimador', 0, 1, exclusivo_min=True)
        proteger = ye.booleano(est, 'proteger', 'calibracion.estimador')
        ventana = ye.entero(est, 'ventana', 'calibracion.estimador', 2, 100)
        tol = ye.numero(est, 'tol_convergencia', 'calibracion.estimador', 0, 1, exclusivo_min=True)
        return cls(Escalas(cd, ca), alpha, proteger=proteger, robot=robot, v_ref=v_ref, w_ref=w_ref,
                   ventana=ventana, tol_convergencia=tol)

    def exportar_csv(self, ruta: str) -> None:
        campos = [f.name for f in dataclasses.fields(Registro)]
        with open(ruta, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=campos)
            w.writeheader()
            for r in self._reg:
                w.writerow(dataclasses.asdict(r))


@dataclass(frozen=True)
class EvaluacionParadas:
    n: int
    n_mejoran: int
    fraccion: float
    cumple: bool
    n_ya_dentro: int


def evaluar_reduccion(pre_post: Sequence[Tuple[float, float]], umbral: float = 0.70,
                      tolerancia: Optional[float] = None, excluir_dentro: bool = False) -> EvaluacionParadas:
    if not 0 < umbral <= 1:
        raise ValueError('umbral en (0, 1]')
    datos = []
    for pre, post in pre_post:
        if not _finitos(pre, post) or pre < 0 or post < 0:
            raise ValueError('errores no finitos o negativos')
        datos.append((pre, post))
    dentro = sum(1 for pre, _ in datos if tolerancia is not None and pre <= tolerancia)
    if excluir_dentro:
        if tolerancia is None:
            raise ValueError('excluir_dentro requiere tolerancia')
        datos = [(a, b) for a, b in datos if a > tolerancia]
    mejoran = sum(1 for pre, post in datos if post < pre)
    frac = mejoran / len(datos) if datos else 0.0
    return EvaluacionParadas(len(datos), mejoran, frac, bool(datos) and frac >= umbral, dentro)

