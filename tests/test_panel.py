"""Panel web del JetCobot: lógica de seguridad y servidor HTTP con el brazo simulado."""
import json
from threading import Thread
import unittest
import urllib.error
import urllib.request

from jetcobot import panel as pn
from jetcobot.brazo import BrazoPyMyCobot

DATOS = {"limites_articulares_deg": [[-168, 168], [-135, 135], [-150, 150], [-145, 145], [-165, 165], [-180, 180]],
         "pinza": {"orden_abrir": 100, "orden_cerrar": 20, "velocidad": 10}}


class Reloj:
    t = 1000.

    def __call__(self):
        return self.t


def montar(datos=DATOS, ruta_poses=None):
    reloj = Reloj()
    mc = pn.McSimulado(reloj)
    return pn.Panel(BrazoPyMyCobot(mc), datos, True, reloj, ruta_poses), reloj, mc


class LogicaTest(unittest.TestCase):
    def test_sin_armar_no_se_mueve_nada(self):
        panel, _, mc = montar()
        with self.assertRaisesRegex(pn.ErrorPanel, "sin armar"):
            panel.mover_articulacion(1, 2., 5)
        with self.assertRaisesRegex(pn.ErrorPanel, "sin armar"):
            panel.pinza("abrir")
        self.assertEqual(mc.get_angles(), [0.] * 6)

    def test_armar_exige_confirmacion_y_caduca(self):
        panel, reloj, _ = montar()
        for malo in (False, None, "true", 1):
            with self.assertRaises(pn.ErrorPanel):
                panel.armar(malo)
        panel.armar(True)
        self.assertTrue(panel.armado())
        reloj.t += pn.ARMADO_S + 1
        self.assertFalse(panel.armado())

    def test_limites_de_paso_velocidad_y_margen_articular(self):
        panel, reloj, mc = montar()
        panel.armar(True)
        for args in ((0, 2., 5), (7, 2., 5), (1, .5, 5), (1, 11., 5), (1, 2., 11), (1, 2., 0), (1, float("nan"), 5), (1, 2, 5.5), (True, 2., 5)):
            with self.assertRaises(pn.ErrorPanel, msg=args):
                panel.mover_articulacion(*args)
        mc._dest = mc._origen = [160., 0, 0, 0, 0, 0]       # J1 a 160°: +10° dejaría 170° > 168° − 5°
        with self.assertRaisesRegex(pn.ErrorPanel, "margen"):
            panel.mover_articulacion(1, 10., 5)
        panel.mover_articulacion(1, -10., 5)
        self.assertEqual(mc._dest[0], 150.)

    def test_un_movimiento_a_la_vez_y_parar_desarma(self):
        panel, reloj, mc = montar()
        panel.armar(True)
        panel.mover_articulacion(2, 5., 5)
        with self.assertRaisesRegex(pn.ErrorPanel, "siguen en movimiento"):
            panel.mover_articulacion(2, 5., 5)
        reloj.t += 1
        panel.mover_articulacion(2, 5., 5)             # ya quieto: se admite otro
        panel.parar()
        self.assertFalse(panel.armado())
        with self.assertRaisesRegex(pn.ErrorPanel, "sin armar"):
            panel.mover_articulacion(2, 5., 5)

    def test_pinza_usa_solo_las_ordenes_configuradas(self):
        panel, reloj, mc = montar()
        panel.armar(True)
        panel.pinza("cerrar")
        self.assertEqual(mc._g, 20)
        with self.assertRaises(pn.ErrorPanel):
            panel.pinza("50")
        sin, _, _ = montar({**DATOS, "pinza": {"orden_abrir": None, "orden_cerrar": None, "velocidad": None}})
        sin.armar(True)
        with self.assertRaisesRegex(pn.ErrorPanel, "Completar pinza"):
            sin.pinza("abrir")
        self.assertFalse(sin.estado()["pinza_lista"])


class PosesTest(unittest.TestCase):
    def test_guardar_persistir_e_ir_con_limites(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as t:
            ruta = Path(t) / "sub" / "poses.json"
            panel, reloj, mc = montar(ruta_poses=ruta)
            for malo in ("", "a/b", "x" * 33, None, 5):
                with self.assertRaises(pn.ErrorPanel):
                    panel.guardar_pose(malo)
            mc._dest = mc._origen = [10., 0, 0, 0, 0, 0]
            panel.guardar_pose("uno")
            self.assertEqual(json.loads(ruta.read_text())["uno"][0], 10.)
            self.assertEqual(montar(ruta_poses=ruta)[0].poses["uno"][0], 10.)      # sobrevive al reinicio
            mc._dest = mc._origen = [0.] * 6
            with self.assertRaisesRegex(pn.ErrorPanel, "sin armar"):
                panel.ir_pose("uno", 5)
            panel.armar(True)
            with self.assertRaises(pn.ErrorPanel):
                panel.ir_pose("no existe", 5)
            panel.ir_pose("uno", 5)
            self.assertEqual(mc._dest[0], 10.)
            reloj.t += 1
            panel.poses["lejos"] = [60., 0, 0, 0, 0, 0]
            with self.assertRaisesRegex(pn.ErrorPanel, "tope"):
                panel.ir_pose("lejos", 5)
            panel.poses["fuera"] = [10., 0, 0, 0, 0, 178.]
            with self.assertRaisesRegex(pn.ErrorPanel, "margen"):
                panel.ir_pose("fuera", 5)
            self.assertTrue(any("Ir a" in r[1] for r in panel.registro))


class ServidorTest(unittest.TestCase):
    def setUp(self):
        self.panel, self.reloj, _ = montar()
        self.token = "tok"
        self.srv = pn.ThreadingHTTPServer(("127.0.0.1", 0), pn.manejador(self.panel, self.token))
        Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def llamar(self, ruta, cuerpo=None, token="tok"):
        req = urllib.request.Request(self.base + ruta, method="POST" if cuerpo is not None else "GET",
                                     data=None if cuerpo is None else json.dumps(cuerpo).encode(),
                                     headers={"X-Token": token} if token else {})
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_sin_token_nada_responde(self):
        self.assertEqual(self.llamar("/api/estado", token=None)[0], 403)
        self.assertEqual(self.llamar("/api/parar", {}, token="otro")[0], 403)
        self.assertEqual(self.llamar("/", token=None)[0], 403)

    def test_pagina_estado_y_ordenes(self):
        codigo, html = self.llamar("/")
        self.assertEqual(codigo, 200)
        self.assertIn("PARAR", html)
        codigo, cuerpo = self.llamar("/api/estado")
        self.assertEqual((codigo, json.loads(cuerpo)["armado"]), (200, False))
        codigo, cuerpo = self.llamar("/api/articulacion", {"joint": 1, "delta": 2, "velocidad": 5})
        self.assertEqual(codigo, 400)
        self.assertIn("sin armar", cuerpo)
        self.assertEqual(self.llamar("/api/armar", {"confirmo": True})[0], 200)
        codigo, cuerpo = self.llamar("/api/articulacion", {"joint": 1, "delta": 2, "velocidad": 5})
        self.assertEqual((codigo, json.loads(cuerpo)["objetivo"]), (200, 2.0))
        self.assertEqual(self.llamar("/api/parar", {})[0], 200)
        self.assertFalse(json.loads(self.llamar("/api/estado")[1])["armado"])
        self.assertEqual(self.llamar("/api/inexistente", {})[0], 404)
        self.assertEqual(self.llamar("/api/articulacion", {"joint": "uno"})[0], 400)


class CamaraTest(unittest.TestCase):
    def test_transmite_fotogramas_y_exige_token(self):
        class Falsa:
            n = 0

            def read(self):
                Falsa.n += 1
                return b"\xff\xd8jpeg%d\xff\xd9" % Falsa.n

            def close(self):
                pass
        cam = pn.Camara("0", abrir=lambda f: Falsa(), intervalo_s=.01).iniciar()
        self.addCleanup(cam.detener)
        panel, _, _ = montar()
        srv = pn.ThreadingHTTPServer(("127.0.0.1", 0), pn.manejador(panel, "tok", cam))
        Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(base + "/camara.mjpg")
        self.assertEqual(e.exception.code, 403)
        with urllib.request.urlopen(base + "/camara.mjpg?t=tok") as r:
            self.assertIn("multipart/x-mixed-replace", r.headers["Content-Type"])
            self.assertIn(b"image/jpeg", r.read(200))
        req = urllib.request.Request(base + "/api/estado", headers={"X-Token": "tok"})
        self.assertTrue(json.load(urllib.request.urlopen(req))["camara"]["activa"])

    def test_sin_imagen_informa_el_error(self):
        cam = pn.Camara(0, abrir=lambda f: None).iniciar()
        self.addCleanup(cam.detener)
        for _ in range(100):
            if cam.error:
                break
            pn.sleep(.01)
        self.assertEqual((cam.estado()["activa"], cam.error), (False, "No se pudo abrir la cámara"))


class ArranqueTest(unittest.TestCase):
    def test_brazo_real_exige_zona_segura(self):
        with self.assertRaises(SystemExit):
            pn.main([])


if __name__ == "__main__":
    unittest.main()
