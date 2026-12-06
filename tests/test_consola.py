"""Consola web de laboratorio con el brazo simulado y un reloj virtual."""
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from urllib.error import HTTPError

from banco.tanda import Reloj
from jetcobot import consola as co
from jetcobot import pick_place_tablero as ppt
from jetcobot.brazo import BrazoPyMyCobot

LIMITES = [[-168, 168], [-135, 135], [-150, 150], [-145, 145], [-165, 165], [-180, 180]]
CONFIG = {"limites_articulares_deg": LIMITES, "pinza": {}, "velocidad_max": 100, "puerto_serie": "x", "baudios": 1}
POSES = {  # una secuencia J12 válida: saltos < 45° y margen a los límites
    "P0_reposo": [0, 0, 0, 0, 0, -45], "P1_aprox_origen": [20, 10, -10, 0, 0, -45], "P2_agarre": [20, 20, -20, 0, 0, -45],
    "P3_aprox_destino": [-20, 10, -10, 0, 0, -45], "P4_deposito": [-20, 20, -20, 0, 0, -45], "P5_retirada": [0, 0, 0, 0, 0, -45]}


def plantilla(con_poses=False):
    return {"cubo_mm": 30, "velocidad_deg_s": None,
            "poses": {n: {"angulos_deg": list(map(float, q)) if con_poses else None, "coords": None} for n, q in POSES.items()}}


class Base(unittest.TestCase):
    def montar(self, con_poses=False, tolerancia=1.5, config=CONFIG):
        self.reloj = Reloj()
        self.mc = co.McSimulado(self.reloj)
        self.dir = Path(tempfile.mkdtemp())
        self.c = co.Consola(BrazoPyMyCobot(self.mc), json.loads(json.dumps(config)), plantilla(con_poses),
                            self.dir / "poses.json", tolerancia, True, reloj=self.reloj, esperar=lambda _: None,
                            ruta_registro=self.dir / "registro.jsonl")
        return self.c


class SeguridadTest(Base):
    def test_sin_armar_no_mueve_nada(self):
        c = self.montar()
        with self.assertRaisesRegex(co.ErrorConsola, "sin armar"):
            c.articulacion(1, 5, 5)
        with self.assertRaisesRegex(co.ErrorConsola, "sin armar"):
            c.pinza(20, 10)
        with self.assertRaises(co.ErrorConsola):
            c.armar("si")
        self.assertEqual(self.mc.q[0], 0.)

    def test_limites_de_orden(self):
        c = self.montar()
        c.armar("SI")
        for args in ((7, 5, 5), (1, 11, 5), (1, 0, 5), (1, 5, 11), (1, 5, 0), (1, float("nan"), 5), (1, 5, 5.0)):
            with self.subTest(args=args), self.assertRaises(co.ErrorConsola):
                c.articulacion(*args)
        self.mc.q[0] = 160.
        with self.assertRaisesRegex(co.ErrorConsola, "Margen"):
            c.articulacion(1, 5, 5)
        self.assertFalse(c.armado())                      # un error desarma

    def test_el_armado_caduca(self):
        c = self.montar()
        c.armar("SI")
        self.reloj.paso(co.ARMADO_S + 1)
        with self.assertRaisesRegex(co.ErrorConsola, "sin armar"):
            c.articulacion(1, 5, 5)

    def test_paro_durante_un_movimiento_corta_y_desarma(self):
        c = self.montar()
        c.armar("SI")
        lecturas = [0]
        original = c.brazo._b.leer_angulos

        def leer():                                       # el operador pulsa PARO a mitad del movimiento
            lecturas[0] += 1
            if lecturas[0] == 4:
                c.parar_evento.set()
            return original()
        c.brazo._b.leer_angulos = leer
        with self.assertRaisesRegex(co.ErrorConsola, "Paro"):
            c.articulacion(1, 10, 5)
        self.assertGreaterEqual(self.mc.paradas, 1)
        self.assertFalse(c.armado())
        self.assertLess(self.mc.q[0], 9.)

    def test_paro_en_reposo_envia_stop(self):
        c = self.montar()
        c.armar("SI")
        c.parar()
        self.assertEqual(self.mc.paradas, 1)
        self.assertFalse(c.armado())
        self.assertTrue(any(r["tipo"] == "paro" for r in c.registro))

    def test_un_comando_a_la_vez(self):
        c = self.montar()
        c.armar("SI")
        c._lock.acquire()
        try:
            with self.assertRaisesRegex(co.ErrorConsola, "Ocupado"):
                c.articulacion(1, 5, 5)
            self.assertIn("angulos", {**c.estado(), "angulos": None})   # el estado no se bloquea
        finally:
            c._lock.release()


class OrdenesTest(Base):
    def test_pinza_ya_en_posicion_no_falla_ni_se_envia(self):
        c = self.montar()
        c.armar("SI")
        self.mc.pinza = 97.                              # la pinza abierta del brazo 3 lee 97 con la orden 100
        r = c.pinza(100, 10)
        self.assertEqual(r["t_reposo_s"], 0.)
        self.assertTrue(c.armado())
        self.assertIsNone(self.mc._pin)

    def test_la_lectura_de_estado_no_hace_fallar_una_orden(self):
        c = self.montar()
        c.armar("SI")
        import threading
        c._lock.acquire()                                # simula la lectura periódica con el puerto ocupado
        threading.Timer(.2, c._lock.release).start()
        c.articulacion(1, 2, 5)                          # espera hasta 1 s en vez de fallar con «Ocupado: None»
        self.assertTrue(c.armado())

    def test_otra_orden_en_curso_falla_rapido_con_su_nombre(self):
        c = self.montar()
        c.armar("SI")
        c.ocupado = "J2 +5°"
        with self.assertRaisesRegex(co.ErrorConsola, "Ocupado: J2"):
            c.articulacion(1, 2, 5)

    def test_salto_max_se_puede_subir_conscientemente(self):
        c = self.montar(con_poses=True)
        c.poses["poses"]["P3_aprox_destino"]["angulos_deg"][0] = 60.     # P1 está en 20°: salto de 40° pasa; con 30° no
        c.salto_max = 30.
        self.assertTrue(any("salto" in e for e in c.estado()["j12"]["errores"]))
        c.salto_max = 90.
        self.assertFalse(c.estado()["j12"]["errores"])


    def test_articulacion_pinza_y_registro(self):
        c = self.montar()
        c.armar("SI")
        r = c.articulacion(2, 5, 5)
        self.assertAlmostEqual(r["final"], 4.7, delta=.05)
        p = c.pinza(20, 10)
        self.assertLessEqual(p["lectura_final"], 21)
        self.assertGreater(p["t_reposo_s"], 1.)
        self.assertTrue(c.armado())
        lineas = (self.dir / "registro.jsonl").read_text().splitlines()
        self.assertGreaterEqual(len(lineas), 3)

    def test_mover_articulacion_exige_pinza_abierta(self):
        c = self.montar()
        c.armar("SI")
        c.pinza(20, 10)
        with self.assertRaisesRegex(co.ErrorConsola, "Pinza abierta"):
            c.articulacion(1, 5, 5)

    def test_guardar_pose_escribe_lo_leido(self):
        c = self.montar()
        c.guardar_pose("P2_agarre")
        guardado = json.loads((self.dir / "poses.json").read_text())["poses"]["P2_agarre"]
        self.assertEqual(guardado["angulos_deg"], [0., 0., 0., 0., 0., -45.])
        with self.assertRaises(co.ErrorConsola):
            c.guardar_pose("otra")


class RegistroYExportacionTest(Base):
    def test_armar_acepta_la_casilla_o_el_texto_SI_y_nada_mas(self):
        c = self.montar()
        for malo in (False, None, "si", "", 1, "sí"):
            with self.subTest(malo=malo), self.assertRaises(co.ErrorConsola):
                c.armar(malo)
        c.armar(True)
        self.assertTrue(c.armado())
        c.desarmar()
        c.armar("SI")
        self.assertTrue(c.armado())

    def test_exportar_numera_registro_1_2_3_y_no_sobrescribe(self):
        c = self.montar()
        c.armar(True)
        c.articulacion(1, 5, 5)
        c.pinza(20, 10)
        nombres = [c.exportar_csv()[0] for _ in range(3)]
        self.assertEqual(nombres, ["registro_1.csv", "registro_2.csv", "registro_3.csv"])
        for n in nombres:
            self.assertTrue((self.dir / n).is_file())
        (self.dir / "registro_4.csv").write_text("ya existe")
        self.assertEqual(c.exportar_csv()[0], "registro_5.csv")
        self.assertEqual((self.dir / "registro_4.csv").read_text(), "ya existe")

    def test_el_csv_trae_los_resultados_de_cada_orden(self):
        import csv as _csv
        import io as _io
        c = self.montar()
        c.armar(True)
        c.articulacion(2, 5, 5)
        c.pinza(20, 10)
        c.guardar_pose("P0_reposo")
        nombre, texto = c.exportar_csv()
        filas = list(_csv.DictReader(_io.StringIO(texto)))
        self.assertEqual(list(filas[0])[:3], ["n", "hora_reloj_jetson", "tipo"])
        j = next(f for f in filas if f["orden"] == "articulacion")
        self.assertEqual((j["articulacion"], j["delta_deg"], j["velocidad"], j["pedido_deg"]), ("2", "5", "5", "5.0"))
        self.assertAlmostEqual(float(j["final_deg"]), 4.7, delta=.05)
        self.assertAlmostEqual(float(j["error_deg"]), -.3, delta=.05)
        p = next(f for f in filas if f["orden"] == "pinza")
        self.assertEqual(p["consigna"], "20")
        self.assertGreater(float(p["t_mecanico_s"]), 1.)
        self.assertEqual(next(f for f in filas if f["orden"] == "guardar_pose")["pose"], "P0_reposo")
        self.assertEqual([f["n"] for f in filas], [str(i) for i in range(1, len(filas) + 1)])

    def test_el_csv_no_se_interpreta_como_formula(self):
        c = self.montar()
        c.anotar("=HYPERLINK(\"http://x\")", "info")
        c.anotar("-5 cosa", "info")
        texto = c.exportar_csv()[1]
        self.assertIn("'=HYPERLINK", texto)
        self.assertIn("'-5 cosa", texto)


class J12Test(Base):
    def correr(self, c, n):
        for _ in range(n):
            c.paso_siguiente(10)

    def test_secuencia_completa_con_confirmacion_visual(self):
        c = self.montar(con_poses=True)
        c.armar("SI")
        self.mc.cubo = True
        self.correr(c, 5)                                 # P0, abrir, P1, P2, cerrar
        self.assertEqual(ppt.GUION[c.paso_j12][0], "verificar")
        r = c.paso_siguiente(10)
        self.assertTrue(r["esperando_agarre"])
        with self.assertRaisesRegex(co.ErrorConsola, "Confirmar"):
            c.paso_siguiente(10)
        c.confirmar_agarre(True)
        self.correr(c, len(ppt.GUION) - c.paso_j12)
        self.assertEqual(c.paso_j12, len(ppt.GUION))
        self.assertTrue(all(abs(a - b) < 1 for a, b in zip(self.mc.q, POSES["P5_retirada"])))
        with self.assertRaisesRegex(co.ErrorConsola, "terminada"):
            c.paso_siguiente(10)

    def test_agarre_automatico_con_j11_medido(self):
        cfg = {**CONFIG, "pinza": {"con_pieza": 48, "tolerancia": 3}}
        c = self.montar(con_poses=True, config=cfg)
        c.armar("SI")
        self.mc.cubo = True
        self.correr(c, 6)                                 # verificar pasa solo, sin confirmación visual
        self.assertFalse(c.esperando_agarre)
        self.assertEqual(c.paso_j12, 6)

    def test_agarre_sin_cubo_falla_si_j11_esta_medido(self):
        cfg = {**CONFIG, "pinza": {"con_pieza": 48, "tolerancia": 3}}
        c = self.montar(con_poses=True, config=cfg)
        c.armar("SI")
        self.correr(c, 5)
        with self.assertRaisesRegex(co.ErrorConsola, "Agarre no confirmado"):
            c.paso_siguiente(10)
        self.assertFalse(c.armado())

    def test_no_ejecuta_sin_tolerancia_ni_con_poses_pendientes(self):
        c = self.montar(con_poses=True, tolerancia=None)
        c.armar("SI")
        with self.assertRaisesRegex(co.ErrorConsola, "tolerancia"):
            c.paso_siguiente(10)
        c = self.montar(con_poses=False)
        c.armar("SI")
        with self.assertRaisesRegex(co.ErrorConsola, "dry-run"):
            c.paso_siguiente(10)

    def test_salto_grande_desde_la_pose_actual_se_rechaza(self):
        c = self.montar(con_poses=True)
        c.armar("SI")
        self.mc.q[0] = 60.
        with self.assertRaisesRegex(co.ErrorConsola, "Salto"):
            c.paso_siguiente(10)
        self.assertEqual(self.mc.q[0], 60.)

    def test_llegada_fuera_de_tolerancia_detiene_la_secuencia(self):
        c = self.montar(con_poses=True, tolerancia=.1)    # el simulador se queda 0,3° corto
        c.armar("SI")
        self.mc.q[1] = 5.
        with self.assertRaisesRegex(co.ErrorConsola, "error"):
            c.paso_siguiente(10)
        self.assertEqual(c.paso_j12, 0)


class HttpTest(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        (d / "c.json").write_text(json.dumps(CONFIG))
        (d / "p.json").write_text(json.dumps(plantilla()))
        self.srv, self.c, self.token = co.main(["--simulado", "--config", str(d / "c.json"), "--poses", str(d / "p.json"),
                                                "--salida-poses", str(d / "s.json"), "--carpeta", str(d), "--web-puerto", "0"], servir=False)
        self.puerto = self.srv.server_address[1]
        self.srv.RequestHandlerClass = co.manejador(self.c, self.token, self.puerto)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()

    def pedir(self, ruta, cuerpo=None, token=True, host=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.puerto}{ruta}", data=None if cuerpo is None else json.dumps(cuerpo).encode(),
                                   method="GET" if cuerpo is None else "POST")
        if token:
            r.add_header("X-Token", self.token)
        if host:
            r.add_header("Host", host)
        try:
            with urllib.request.urlopen(r, timeout=5) as f:
                return f.status, f.read()
        except HTTPError as e:
            return e.code, e.read()

    def test_token_y_host(self):
        self.assertEqual(self.pedir("/api/estado", token=False)[0], 403)
        self.assertEqual(self.pedir("/api/parar", {}, token=False)[0], 403)
        self.assertEqual(self.pedir("/api/estado", host="evil.example:80")[0], 403)
        self.assertEqual(self.pedir(f"/?t={self.token}", token=False)[0], 200)
        self.assertEqual(self.pedir(f"/api/estado?t={self.token}", token=False)[0], 403)   # la API exige cabecera

    def test_exportar_por_http_descarga_registro_n_csv(self):
        self.pedir("/api/armar", {"confirmo": True})
        self.pedir("/api/articulacion", {"joint": 1, "delta": 2, "velocidad": 5})
        import urllib.request
        for esperado in ("registro_1.csv", "registro_2.csv"):
            r = urllib.request.Request(f"http://127.0.0.1:{self.puerto}/api/exportar", headers={"X-Token": self.token})
            with urllib.request.urlopen(r, timeout=5) as f:
                self.assertEqual(f.headers["X-Nombre"], esperado)
                self.assertIn(esperado, f.headers["Content-Disposition"])
                self.assertTrue(f.read().decode("utf-8-sig").startswith("n,hora_reloj_jetson"))
        self.assertEqual(self.pedir("/api/exportar", token=False)[0], 403)

    def test_estado_y_ordenes(self):
        codigo, cuerpo = self.pedir("/api/estado")
        e = json.loads(cuerpo)
        self.assertEqual(codigo, 200)
        self.assertTrue(e["simulado"])
        self.assertEqual(len(e["angulos"]), 6)
        self.assertEqual(self.pedir("/api/articulacion", {"joint": 1, "delta": 5, "velocidad": 5})[0], 400)
        self.assertEqual(self.pedir("/api/armar", {"texto": "SI"})[0], 200)
        self.assertEqual(self.pedir("/api/parar", {})[0], 200)
        self.assertFalse(json.loads(self.pedir("/api/estado")[1])["armado"])


class MainTest(unittest.TestCase):
    def test_brazo_real_exige_zona_segura(self):
        with self.assertRaises(SystemExit), open("/dev/null", "w") as nulo:
            import contextlib
            with contextlib.redirect_stderr(nulo):
                co.main(["--web-puerto", "0", "--carpeta", tempfile.mkdtemp()], servir=False)


if __name__ == "__main__":
    unittest.main()
