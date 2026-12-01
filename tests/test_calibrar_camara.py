"""Calibración con tablero: imágenes sintéticas con intrínsecos conocidos."""
import itertools
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

try:
    import cv2
    import numpy as np
except ModuleNotFoundError:
    cv2 = None

if cv2 is not None:
    from roscar.herramientas import calibrar_camara as cc

K_REAL = np.array([[600., 0, 320.], [0, 600., 240.], [0, 0, 1.]]) if cv2 is not None else None
TABLERO, CUADRO = (9, 6), .025


def tablero_sintetico(rx, ry, tx, ty, tz, tam=(640, 480), px=40):
    """Imagen del tablero plano visto desde una pose conocida (sin distorsión)."""
    c, f = TABLERO
    patron = np.full(((f + 1) * px, (c + 1) * px), 255, np.uint8)
    for i in range(c + 1):
        for j in range(f + 1):
            if (i + j) % 2 == 0:
                patron[j * px:(j + 1) * px, i * px:(i + 1) * px] = 0
    R, _ = cv2.Rodrigues(np.array([rx, ry, 0.]))
    A = np.array([[CUADRO / px, 0, -CUADRO], [0, CUADRO / px, -CUADRO], [0, 0, 1.]])
    H = K_REAL @ np.column_stack([R[:, 0], R[:, 1], [tx, ty, tz]]) @ A
    return cv2.warpPerspective(patron, H, tam, borderValue=255)


@unittest.skipIf(cv2 is None, "Instalar numpy y opencv para probar la visión")
class CalibrarCamaraTest(unittest.TestCase):
    poses = [(.0, .0, -.1, -.07, .4), (.35, .0, -.1, -.07, .4), (-.35, .1, -.1, -.07, .4), (.0, .4, -.1, -.07, .4),
             (.1, -.4, -.1, -.07, .4), (.3, .3, -.15, -.1, .45), (-.3, -.3, -.05, -.05, .45), (.2, .0, -.12, -.09, .35),
             (.0, .25, -.07, -.06, .5), (-.25, .2, -.13, -.08, .42), (.15, -.25, -.08, -.04, .38), (.0, .0, -.1, -.07, .3)]

    def imagenes(self):
        return [tablero_sintetico(*p) for p in self.poses]

    def test_recupera_los_intrinsecos_conocidos(self):
        r = cc.calibrar(self.imagenes(), TABLERO, CUADRO)
        self.assertEqual(len(r["usadas"]), len(self.poses))
        self.assertAlmostEqual(r["K"][0][0], 600., delta=600 * .03)
        self.assertAlmostEqual(r["K"][1][2], 240., delta=8)
        self.assertLess(r["rms_px"], .5)
        self.assertEqual(r["tamano_px"], [640, 480])

    def test_rechaza_pocas_imagenes_o_sin_tablero(self):
        with self.assertRaisesRegex(ValueError, "se necesitan"):
            cc.calibrar(self.imagenes()[:4], TABLERO, CUADRO)
        vacias = [np.full((480, 640), 128, np.uint8)] * 12
        with self.assertRaisesRegex(ValueError, "Solo 0"):
            cc.calibrar(vacias, TABLERO, CUADRO)
        with self.assertRaises(ValueError):
            cc.calibrar([np.zeros((480, 640), np.uint8), np.zeros((100, 100), np.uint8)], TABLERO, CUADRO)

    def test_las_imagenes_sin_tablero_se_descartan_y_se_cuentan(self):
        imgs = self.imagenes() + [np.full((480, 640), 200, np.uint8)]
        r = cc.calibrar(imgs, TABLERO, CUADRO)
        self.assertEqual(r["descartadas"], [len(self.poses)])

    def test_veredicto_avisa_de_poca_cobertura_y_rms_alto(self):
        r = {"rms_px": 1.2, "errores_px": [1., 1.1, 4.0], "usadas": [0, 1, 2], "cobertura": (3, 9)}
        avisos = " ".join(cc.veredicto(r))
        self.assertIn("RMS", avisos)
        self.assertIn("la imagen 2", avisos)
        self.assertIn("3 de 9", avisos)

    def amplias(self):
        """Poses repartidas por la imagen: cubren al menos 6 de 9 zonas."""
        rejilla = [(.2 * (1 if k % 2 else -1), .25 * (1 if k % 3 else -1), tx, ty, .4)
                   for k, (tx, ty) in enumerate(itertools.product((-.18, -.1, -.025), (-.14, -.0625, .01)))]
        return [tablero_sintetico(*p) for p in rejilla] + self.imagenes()

    def ejecutar(self, imagenes):
        with TemporaryDirectory() as d:
            carpeta = Path(d) / "img"
            carpeta.mkdir()
            for i, img in enumerate(imagenes):
                cv2.imwrite(str(carpeta / f"c{i:02d}.png"), img)
            vision = Path(d) / "vision.json"
            vision.write_text(json.dumps({"K": None, "dist": None, "tamano_px": None}))
            codigo = cc.main(["calibrar", "--imagenes", str(carpeta), "--cuadro-mm", "25", "--tablero", "9x6",
                              "--vision", str(vision), "--escribir-vision"])
            return codigo, json.loads(vision.read_text())

    def test_linea_de_comandos_escribe_vision_si_no_hay_avisos(self):
        codigo, datos = self.ejecutar(self.amplias())
        self.assertEqual(codigo, 0)
        self.assertAlmostEqual(datos["K"][0][0], 600., delta=18)
        self.assertEqual(datos["tamano_px"], [640, 480])

    def test_con_avisos_no_escribe_vision(self):
        codigo, datos = self.ejecutar(self.imagenes())  # todas casi centradas: cobertura insuficiente
        self.assertEqual(codigo, 1)
        self.assertIsNone(datos["K"])


if __name__ == "__main__":
    unittest.main()
