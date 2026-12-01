"""Pose de la base respecto al dock desde un AprilTag y extrínsecas enseñadas."""
from collections import deque
from math import atan2, degrees, hypot
from statistics import median

import cv2
import numpy as np
from app_equipo.geometria import PoseDock, angulo, finitos
from .nucleo.tipos import Lectura


class PoseNoMedible(ValueError):
    """El fotograma no contiene una pose utilizable."""


def rigida(matriz):
    t = np.asarray(matriz, dtype=float)
    if (t.shape != (4, 4) or not np.isfinite(t).all()
            or not np.allclose(t[3], [0, 0, 0, 1])
            or not np.allclose(t[:3, :3].T @ t[:3, :3], np.eye(3), atol=1e-5)
            or not np.isclose(np.linalg.det(t[:3, :3]), 1, atol=1e-5)):
        raise ValueError("Extrínseca inválida. Usar transformación rígida 4x4 en metros")
    return t


class CamaraDock:
    """Una instancia por dock; la marca temporal de captura la aporta el adaptador."""
    def __init__(self, id_tag, lado_m, K, dist, dock_desde_tag, base_desde_camara,
                 max_error_px, tamano_px, max_altura_m=.04, max_inclinacion_deg=10.):
        if (not finitos(lado_m, max_error_px) or min(lado_m, max_error_px) <= 0
                or type(id_tag) is not int or not 0 <= id_tag < 587):
            raise ValueError("Completar calibración de cámara y tag")
        if (not finitos(max_altura_m, max_inclinacion_deg)
                or max_altura_m <= 0 or not 0 < max_inclinacion_deg <= 90):
            raise ValueError("Límites del plano del dock inválidos")
        self.max_altura, self.max_inclinacion = max_altura_m, max_inclinacion_deg
        self.K = np.asarray(K, dtype=float)
        self.dist = np.asarray(dist, dtype=float).reshape(-1)
        if (self.K.shape != (3, 3) or not np.isfinite(self.K).all()
                or self.K[0, 0] <= 0 or self.K[1, 1] <= 0
                or not np.allclose(self.K[2], [0, 0, 1])
                or len(self.dist) not in (4, 5, 8, 12, 14)
                or not np.isfinite(self.dist).all()):
            raise ValueError("Intrínsecos o distorsión inválidos")
        self.tamano = tuple(tamano_px)
        if len(self.tamano) != 2 or any(type(v) is not int or v <= 0 for v in self.tamano):
            raise ValueError("Completar resolución calibrada [ancho, alto]")
        self.dock_tag = rigida(dock_desde_tag)
        self.camara_base = np.linalg.inv(rigida(base_desde_camara))
        self.id_tag, self.max_error = id_tag, max_error_px
        a = lado_m / 2
        self.esquinas = np.array([[-a,a,0], [a,a,0], [a,-a,0], [-a,-a,0]], dtype=float)
        dic = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
        parametros = cv2.aruco.DetectorParameters()
        parametros.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        self.detector = cv2.aruco.ArucoDetector(dic, parametros)

    def medir(self, imagen):
        if imagen.shape[1::-1] != self.tamano:
            raise ValueError("Resolución diferente de la calibración")
        esquinas, ids, _ = self.detector.detectMarkers(imagen)
        indices = [] if ids is None else np.flatnonzero(ids.ravel() == self.id_tag)
        if len(indices) != 1:
            raise PoseNoMedible("Falta el tag esperado o hay más de uno con el mismo ID")
        pixeles = esquinas[indices[0]].reshape(4, 2).astype(float)
        _, rotaciones, traslaciones, _ = cv2.solvePnPGeneric(
            self.esquinas, pixeles, self.K, self.dist, flags=cv2.SOLVEPNP_IPPE_SQUARE)
        candidatas = []
        for r, t in zip(rotaciones, traslaciones):
            if not np.isfinite(r).all() or not np.isfinite(t).all():
                continue
            refinada = cv2.solvePnPRefineLM(self.esquinas, pixeles, self.K, self.dist,
                                           r.copy(), t.copy())
            for rvec, tvec in ((r, t), refinada):
                candidata = self._evaluar(rvec, tvec, pixeles)
                if candidata is not None:
                    candidatas.append(candidata)
        if not candidatas:
            raise PoseNoMedible("Sin solución compatible con la reproyección y el plano del dock")
        mejor_error = min(c[0] for c in candidatas)
        # En un empate de reproyección, favorecer la base apoyada en la pista.
        cercanas = (c for c in candidatas if c[0] <= mejor_error + .35)
        _, _, base = min(cercanas, key=lambda c: (c[1], c[0]))
        return PoseDock(float(base[0, 3]), float(base[1, 3]),
                        degrees(atan2(base[1, 0], base[0, 0])))

    def _evaluar(self, r, t, pixeles):
        if not np.isfinite(r).all() or not np.isfinite(t).all():
            return None
        R, _ = cv2.Rodrigues(r)
        if ((R @ self.esquinas.T + t)[2] <= 0).any():
            return None
        pred, _ = cv2.projectPoints(self.esquinas, r, t, self.K, self.dist)
        error = float(np.max(np.linalg.norm(pred.reshape(4, 2) - pixeles, axis=1)))
        if not finitos(error) or error > self.max_error:
            return None
        camara_tag = np.eye(4)
        camara_tag[:3, :3], camara_tag[:3, 3] = R, t.ravel()
        dock_base = self.dock_tag @ np.linalg.inv(camara_tag) @ self.camara_base
        if not np.isfinite(dock_base).all():
            return None
        altura = abs(dock_base[2, 3])
        inclinacion = degrees(atan2(hypot(*dock_base[:2, 2]), dock_base[2, 2]))
        if altura > self.max_altura or inclinacion > self.max_inclinacion:
            return None
        return error, altura / self.max_altura + inclinacion / self.max_inclinacion, dock_base

    def medir_rafaga(self, fotogramas, posterior_a, *, cuadros_min=3, ventana_s=.25,
                     dispersion_m=.012, dispersion_deg=2.5):
        """Devuelve (captura más antigua usada, pose) de varias imágenes coherentes."""
        if (type(cuadros_min) is not int or cuadros_min < 3
                or not finitos(posterior_a, ventana_s, dispersion_m, dispersion_deg)
                or min(ventana_s, dispersion_m, dispersion_deg) <= 0):
            raise ValueError("Parámetros de ráfaga inválidos")
        muestras = deque()
        ultimo = posterior_a
        for instante, imagen in fotogramas:
            if not finitos(instante) or instante <= ultimo:
                continue
            ultimo = instante
            while muestras and instante - muestras[0][0] > ventana_s:
                muestras.popleft()
            try:
                muestras.append((instante, self.medir(imagen)))
            except PoseNoMedible:
                continue
            if len(muestras) < cuadros_min:
                continue
            referencia = muestras[-1][1].dth
            centro = PoseDock(median(p.dx for _, p in muestras), median(p.dy for _, p in muestras),
                              referencia + median(angulo(p.dth - referencia) for _, p in muestras))
            coherentes = [(t, p) for t, p in muestras
                          if hypot(p.dx - centro.dx, p.dy - centro.dy) <= dispersion_m
                          and abs(angulo(p.dth - centro.dth)) <= dispersion_deg]
            if len(coherentes) >= cuadros_min and len(coherentes) > len(muestras) / 2:
                return coherentes[0][0], PoseDock(
                    median(p.dx for _, p in coherentes), median(p.dy for _, p in coherentes),
                    angulo(centro.dth + median(angulo(p.dth - centro.dth) for _, p in coherentes)))
        raise PoseNoMedible("No hay suficientes fotogramas recientes y coherentes")


class ObservadorAprilTag:
    """Provee el callback observacion de la plantilla con capturas reales o grabadas."""
    def __init__(self, camaras, capturar, **parametros):
        self.camaras = camaras
        self.capturar = capturar
        self.parametros = parametros

    def observacion(self, estacion, desde):
        instante, pose = self.camaras[estacion].medir_rafaga(
            self.capturar(desde), desde, **self.parametros)
        return Lectura(estacion, instante, pose)
