"""El render usa la pose verdadera del carro. El detector recibe solo los píxeles."""
import unittest
try:
    import cv2
    import numpy as np
except ImportError:
    cv2 = None


@unittest.skipIf(cv2 is None, "Instalar requirements-vision.txt para probar visión")
class VisionTest(unittest.TestCase):
    def setUp(self):
        from roscar.vision import CamaraDock
        self.K = np.array([[800.,0,320],[0,800,240],[0,0,1]])
        self.bc = np.array([[0,0,1,.05],[-1,0,0,0],[0,-1,0,.12],[0,0,0,1.]])
        self.dt = np.array([[0,0,-1,.48],[-1,0,0,0],[0,1,0,.12],[0,0,0,1.]])
        self.dist = np.zeros(5)
        self.camara = CamaraDock(13, .08, self.K, self.dist, self.dt, self.bc, 2., (640,480))

    def escena(self, x, y, yaw, id_tag=13):
        from math import radians, sin, cos
        a = radians(yaw)
        db = np.array([[cos(a),-sin(a),0,x],[sin(a),cos(a),0,y],
                       [0,0,1,0],[0,0,0,1.]])
        ct = np.linalg.inv(db @ self.bc) @ self.dt
        r,_ = cv2.Rodrigues(ct[:3,:3])
        corners = np.array([[-.04,.04,0],[.04,.04,0],[.04,-.04,0],[-.04,-.04,0]])
        uv,_ = cv2.projectPoints(corners, r, ct[:3,3], self.K, self.dist)
        dic = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_APRILTAG_36h11)
        tag = cv2.aruco.generateImageMarker(dic, id_tag, 200)
        H = cv2.getPerspectiveTransform(np.float32([[0,0],[199,0],[199,199],[0,199]]),
                                        uv.reshape(4,2).astype("float32"))
        return cv2.warpPerspective(tag, H, (640,480), flags=cv2.INTER_NEAREST, borderValue=255)

    def test_pose_estimada_desde_pixeles(self):
        # Una sola marca planar puede ser ambigua cerca de la vista frontal.
        for x,y,yaw in [(0,0,0), (.02,-.01,12), (-.01,.012,-15)]:
            with self.subTest(yaw=yaw):
                p = self.camara.medir(self.escena(x,y,yaw))
                self.assertAlmostEqual(p.dx, x, delta=.012)
                self.assertAlmostEqual(p.dy, y, delta=.023)
                self.assertAlmostEqual(p.dth, yaw, delta=3.)

    def test_id_ausente_y_resolucion(self):
        with self.assertRaises(ValueError):
            self.camara.medir(self.escena(0,0,0, id_tag=6))
        with self.assertRaises(ValueError):
            self.camara.medir(np.full((240,320), 255, np.uint8))

    def test_extrinseca_rechaza_reflexion(self):
        from roscar.vision import rigida
        with self.assertRaises(ValueError):
            rigida(np.diag([1,1,-1,1]))

    def test_rafaga_de_imagenes_reales_para_el_detector(self):
        from roscar.vision import ObservadorAprilTag
        imagenes = [self.escena(.02, -.01, 12.) for _ in range(4)]
        imagenes[1] = self.escena(.02, -.01, 12., id_tag=6)
        imagenes[2] = cv2.GaussianBlur(imagenes[2], (3, 3), .5)
        capturas = list(zip((1.03, 1.06, 1.09, 1.12), imagenes))
        observador = ObservadorAprilTag({2: self.camara}, lambda desde: iter(capturas))
        lectura = observador.observacion(2, 1.)
        self.assertEqual(lectura.estacion, 2)
        self.assertEqual(lectura.instante, 1.03)
        self.assertAlmostEqual(lectura.pose.dth, 12., delta=3.)

    def test_rafaga_descarta_atrasadas_duplicadas_y_atipicas(self):
        from unittest.mock import patch
        from app_equipo.geometria import PoseDock
        a, b, c = PoseDock(0,.001,179.5), PoseDock(.002,.002,-179.), PoseDock(.001,0,179.)
        atipica = PoseDock(.3, .3, 120.)
        con_sello = [(1., atipica), (1.02,a), (1.02,atipica), (1.04,atipica), (1.08,b), (1.12,c)]
        with patch.object(self.camara, "medir", side_effect=lambda pose: pose):
            instante, pose = self.camara.medir_rafaga(con_sello, 1.)
        self.assertEqual(instante, 1.02)
        self.assertAlmostEqual(pose.dx, .001)
        self.assertAlmostEqual(pose.dth, 179.5)

    def test_rafaga_exige_tres_capturas_recientes_y_coherentes(self):
        from unittest.mock import patch
        from app_equipo.geometria import PoseDock
        from roscar.vision import PoseNoMedible
        cerca = PoseDock(0,0,0)
        lejos = PoseDock(.08,0,0)
        casos = [
            [(1.01,cerca), (1.02,cerca), (1.03,lejos)],
            [(1.01,cerca), (1.28,cerca), (1.29,cerca)],
            [(1.01,cerca), (1.01,cerca), (1.01,cerca)],
        ]
        with patch.object(self.camara, "medir", side_effect=lambda pose: pose):
            for capturas in casos:
                with self.assertRaises(PoseNoMedible):
                    self.camara.medir_rafaga(capturas, 1.)

    def test_limites_del_plano_configurables(self):
        from roscar.vision import CamaraDock, PoseNoMedible
        marco = self.dt.copy()
        marco[2, 3] += .06
        argumentos = (13, .08, self.K, self.dist, marco, self.bc, 2., (640, 480))
        frente = self.escena(0., 0., 0.)
        with self.assertRaises(PoseNoMedible):
            CamaraDock(*argumentos).medir(frente)
        CamaraDock(*argumentos, max_altura_m=.08, max_inclinacion_deg=15.).medir(frente)
        with self.assertRaises(ValueError):
            CamaraDock(*argumentos, max_inclinacion_deg=0.)
