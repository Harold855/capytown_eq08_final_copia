"""Editor de mesas.json: poses [x, y, z, rx, ry, rz], revisión y configuraciones articulares verificadas."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app_equipo.adaptador import ConfigBrazo, PuertoConfirmado
from app_equipo.geometria import PoseDock, Punto, cargar_mesa
from banco.tanda import Reloj
from jetcobot import editor_mesas as ed
from jetcobot.brazo import BrazoPyMyCobot
from tests.brazo_simulado import BrazoSimulado, McFalso

CFG = ConfigBrazo(velocidad=30, tolerancia_pos_mm=2., tolerancia_ang_deg=2., pinza_abierta=100., pinza_vacia=0.,
                  pinza_con_pieza=30., tolerancia_pinza=5., area_m=((-.3, .3), (-.3, .3), (-.2, .25)),
                  inclinacion_deg=(-180., 0.))
INC = [-180., 0.]


def seis(x, y, z, yaw=0.):
    return [x, y, z, *INC, yaw]


def datos_completos():
    def est(n):
        return {"dock_en_base": seis(.10, 0, 0), "cuna_en_carro": seis(0, -.08, -.04), "reposo": seis(0, 0, .12),
                "z_transito": .12,
                "entregas": [seis(i * .03, .12, 0) for i in range(4)] if n < 4 else [],
                "recepciones": [seis(i * .03, -.12, 0) for i in range(4)] if n > 1 else []}
    return {f"E{n}": est(n) for n in range(1, 5)}


def vacios():
    d = datos_completos()
    for e in d.values():
        e.update(dock_en_base=None, cuna_en_carro=None, reposo=None, z_transito=None)
        e["entregas"] = [None] * len(e["entregas"])
        e["recepciones"] = [None] * len(e["recepciones"])
    return d


class PosesTest(unittest.TestCase):
    def test_parsea_seis_valores_en_mm_y_grados(self):
        p = ed.parsear_pose("[100.5, -50, 20, -180, 0, 90]")
        self.assertEqual((p.x, p.y, p.z, p.rx, p.ry, p.rz), (.1005, -.05, .02, -180., 0., 90.))
        self.assertEqual(ed.parsear_pose("1,5 2 3 4 5 6").x, .0015)   # coma decimal
        for malo in ("1 2 3", "a b c d e f", "1 2 3 4 5 6 7", ""):
            with self.assertRaises(ValueError):
                ed.parsear_pose(malo)

    def test_asignar_escribe_seis_valores_y_reposo_fija_el_plano_de_transito(self):
        d = vacios()
        ed.asignar(d, 2, "reposo", Punto(.0, .0, .1234567, 0, -180., 0.))
        self.assertEqual(d["E2"]["reposo"], [0., 0., .123457, -180., 0., 0.])
        self.assertEqual(d["E2"]["z_transito"], .123457)
        ed.asignar(d, 2, "entrega3", Punto(.06, .12, 0., 0, -180., 0.))
        self.assertEqual(d["E2"]["entregas"][2][:3], [.06, .12, 0.])
        self.assertEqual(ed.faltan(d, 2), ["dock_en_base", "cuna_en_carro", "recepcion1", "recepcion2", "recepcion3", "recepcion4",
                                           "entrega1", "entrega2", "entrega4"])
        with self.assertRaisesRegex(ValueError, "E4 no usa entrega1"):
            ed.asignar(d, 4, "entrega1", Punto(0, 0, 0, 0, 1., 1.))
        with self.assertRaises(ValueError):
            ed.asignar(d, 2, "entrega9", Punto(0, 0, 0, 0, 1., 1.))

    def test_nombres_por_rol(self):
        self.assertEqual([n for n in ed.nombres(1) if "entrega" in n or "recepcion" in n], ["entrega1", "entrega2", "entrega3", "entrega4"])
        self.assertEqual(len(ed.nombres(2)), 11)
        self.assertEqual(len(ed.nombres(4)), 7)

    def test_guardar_es_atomico_y_deja_copia(self):
        with TemporaryDirectory() as d:
            ruta = Path(d) / "mesas.json"
            ed.guardar(ruta, {"a": 1})
            ed.guardar(ruta, {"a": 2})
            self.assertEqual(json.loads(ruta.read_text()), {"a": 2})
            self.assertEqual(json.loads((Path(d) / "mesas.json.bak").read_text()), {"a": 1})
            self.assertFalse((Path(d) / "mesas.json.tmp").exists())

    def test_la_plantilla_entregada_se_puede_recorrer(self):
        plantilla = json.loads((Path(__file__).resolve().parents[1] / "configuracion/mesas.json").read_text())
        self.assertEqual(len(ed.faltan(plantilla, 2)), 11)
        self.assertTrue(all(t == "sin enseñar" for _, t in ed.tabla_poses(plantilla, 3)))


class RevisionTest(unittest.TestCase):
    def test_estacion_completa_pasa_sin_errores(self):
        for e in range(1, 5):
            pend, errores, avisos = ed.revisar_estacion(datos_completos(), e, CFG)
            self.assertEqual((pend, errores), ([], []), (e, errores))

    def test_pendientes_se_listan_sin_validar_el_resto(self):
        pend, errores, _ = ed.revisar_estacion(vacios(), 3, CFG)
        self.assertEqual(len(pend), 11)
        self.assertEqual(errores, [])

    def test_inclinacion_distinta_area_y_separacion(self):
        d = datos_completos()
        d["E2"]["entregas"][1] = [.03, .12, 0, -170., 0., 0.]        # inclinada 10°
        d["E2"]["recepciones"][2] = [.5, -.12, 0, -180., 0., 0.]      # fuera del área
        d["E2"]["recepciones"][0] = [.0, -.12, 0, -180., 0., 0.]
        d["E2"]["recepciones"][3] = [.01, -.12, 0, -180., 0., 0.]     # a 10 mm de la 1
        _, errores, _ = ed.revisar_estacion(d, 2, CFG)
        texto = " | ".join(errores)
        self.assertIn("entrega2: inclinación", texto)
        self.assertIn("recepcion3: fuera del área", texto)
        self.assertIn("recepciones 1 y 4 están a 10 mm", texto)

    def test_cuna_en_los_extremos_del_dock_fuera_del_area(self):
        d = datos_completos()
        d["E2"]["dock_en_base"] = seis(.28, 0, 0)   # con +4 cm la cuna se sale de ±300 mm
        d["E2"]["cuna_en_carro"] = seis(0, 0, -.04)
        _, errores, _ = ed.revisar_estacion(d, 2, CFG)
        self.assertTrue(any("la cuna con el carro en dx=40" in e for e in errores))

    def test_transito_bajo_y_puntos_de_cuatro_valores_son_avisos(self):
        d = datos_completos()
        d["E1"]["reposo"] = seis(0, 0, .02)
        d["E1"]["z_transito"] = .02
        d["E1"]["entregas"][0] = [0., .12, 0., 0.]   # legado de cuatro valores
        pend, errores, avisos = ed.revisar_estacion(d, 1, CFG)
        self.assertEqual(errores, [])
        self.assertTrue(any("tránsito" in a for a in avisos))
        self.assertTrue(any("sin inclinación" in a and "entrega1" in a for a in avisos))

    def test_plano_de_transito_bajo_las_piezas_es_error(self):
        d = datos_completos()
        d["E1"]["reposo"] = seis(0, 0, -.01)
        d["E1"]["z_transito"] = -.01
        _, errores, _ = ed.revisar_estacion(d, 1, CFG)
        self.assertTrue(errores)


class SecuenciaTest(unittest.TestCase):
    def mesa(self, e=2):
        return cargar_mesa(datos_completos()[f"E{e}"], e)

    def test_puntos_unicos_en_orden_de_la_estrategia(self):
        puntos = ed.puntos_de_secuencia(self.mesa(), 2)
        self.assertEqual(len({p for _, p in puntos}), len(puntos))
        self.assertGreater(len(puntos), 10)
        self.assertIn("ranura 1", puntos[0][0])

    def test_los_extremos_anaden_puntos_de_la_cuna(self):
        base = ed.puntos_de_secuencia(self.mesa(), 2, ranuras=(0,))
        con = ed.puntos_de_secuencia(self.mesa(), 2, ranuras=(0,), extremos=True)
        self.assertGreater(len(con), len(base))
        solo_recepcion = ed.puntos_de_secuencia(self.mesa(4), 4, ranuras=(0,))
        self.assertEqual(len(solo_recepcion), 5)   # alto, origen, alto, salida+destino... sin entregas en E4

    def test_clave_redondea_a_decima_de_mm(self):
        self.assertEqual(ed.clave([100.04, -50.06, 20, -180, 0, 90]), "100.0,-50.1,20.0,-180.0,0.0,90.0")


class VerificacionTest(unittest.TestCase):
    def montar(self, **kw):
        reloj = Reloj()
        sim = BrazoSimulado(reloj, velocidad_mm_s=200., **kw)
        brazo = BrazoPyMyCobot(McFalso(sim))
        return reloj, sim, brazo, PuertoConfirmado(brazo, CFG, reloj, reloj.paso)

    def test_verifica_cada_punto_y_guarda_angulos_y_error(self):
        reloj, sim, brazo, puerto = self.montar()
        mesa = cargar_mesa(datos_completos()["E1"], 1)
        puntos = ed.puntos_de_secuencia(mesa, 1, ranuras=(0,))
        guardados, articulares = [], {}
        hechos, fallos = ed.verificar_en_brazo(puerto, brazo, 1, puntos, articulares, lambda d: guardados.append(json.dumps(d)),
                                               ahora=lambda: __import__("datetime").datetime(2026, 12, 1), avisar=lambda *_: None)
        self.assertEqual((hechos, fallos), (len(puntos), []))
        reg = articulares["E1"]
        self.assertEqual(len(reg), len(puntos))
        un = next(iter(reg.values()))
        self.assertEqual(len(un["angulos"]), 6)
        self.assertLess(un["error_mm"], 2.)
        self.assertEqual(len(guardados), len(puntos))   # se guarda tras cada punto
        # con todo verificado, la revisión articular no tiene objeciones
        self.assertEqual(ed.revisar_articulares(articulares, 1, puntos, puerto), [])

    def test_sin_verificar_o_con_error_se_informa(self):
        reloj, sim, brazo, puerto = self.montar()
        puntos = ed.puntos_de_secuencia(cargar_mesa(datos_completos()["E1"], 1), 1, ranuras=(0,))
        problemas = ed.revisar_articulares({}, 1, puntos, puerto)
        self.assertEqual(len(problemas), len(puntos))
        self.assertTrue(problemas[0].startswith("sin verificar"))
        k = ed.clave(puerto.coords_destino(puntos[0][1]))
        malo = {"E1": {k: {"angulos": [0] * 6, "error_mm": 5., "error_deg": 0., "hora": "x"}}}
        self.assertTrue(any("error de 5.0 mm" in p for p in ed.revisar_articulares(malo, 1, puntos[:1], puerto)))
        limite = {"E1": {k: {"angulos": [167.] + [0] * 5, "error_mm": 0., "error_deg": 0., "hora": "x"}}}
        self.assertTrue(any("cerca de su límite" in p for p in ed.revisar_articulares(limite, 1, puntos[:1], puerto, [(-168, 168)] * 6)))

    def test_se_detiene_en_el_primer_fallo_y_conserva_lo_hecho(self):
        reloj, sim, brazo, puerto = self.montar()
        puntos = ed.puntos_de_secuencia(cargar_mesa(datos_completos()["E1"], 1), 1, ranuras=(0,))
        articulares = {}
        orig = brazo.enviar_coords
        cuenta = {"n": 0}

        def enviar(c, v):
            cuenta["n"] += 1
            if cuenta["n"] == 3:
                sim.atascado = True
            orig(c, v)
        brazo.enviar_coords = enviar
        hechos, fallos = ed.verificar_en_brazo(puerto, brazo, 1, puntos, articulares, lambda d: None, plazo_s=1., avisar=lambda *_: None)
        self.assertEqual(hechos, 2)
        self.assertEqual(len(fallos), 1)
        self.assertIn("Venció el plazo", fallos[0])
        self.assertEqual(len(articulares["E1"]), 2)
        self.assertGreaterEqual(sim.detenciones, 1)

    def test_si_el_brazo_llega_pero_no_devuelve_angulos(self):
        reloj, sim, brazo, puerto = self.montar()
        puntos = ed.puntos_de_secuencia(cargar_mesa(datos_completos()["E1"], 1), 1, ranuras=(0,))[:1]
        brazo.leer_angulos = lambda: None
        hechos, fallos = ed.verificar_en_brazo(puerto, brazo, 1, puntos, {}, lambda d: None, avisar=lambda *_: None)
        self.assertEqual(hechos, 0)
        self.assertIn("no devolvió", fallos[0])

    def test_una_articulacion_en_el_limite_detiene_la_verificacion(self):
        reloj, sim, brazo, puerto = self.montar()
        puntos = ed.puntos_de_secuencia(cargar_mesa(datos_completos()["E1"], 1), 1, ranuras=(0,))
        hechos, fallos = ed.verificar_en_brazo(puerto, brazo, 1, puntos, {}, lambda d: None, avisar=lambda *_: None,
                                               limites=[(-1., 100.)] + [(-500., 500.)] * 5)
        self.assertEqual(hechos, 1)
        self.assertIn("límite", fallos[0])


class AsistenteTest(unittest.TestCase):
    def test_teclear_saltar_y_repetir_ante_error(self):
        d = vacios()
        respuestas = iter(["mal", "100 0 0 -180 0 0", "0 -80 -40 -180 0 0", "0 0 120 -180 0 0"] + ["s"] * 20)
        guardados = []
        with redirect_stdout(io.StringIO()):
            ed.asistente(d, 4, lambda _: next(respuestas), lambda x: guardados.append(json.dumps(x)))
        self.assertEqual(d["E4"]["dock_en_base"][:3], [.1, 0., 0.])
        self.assertEqual(d["E4"]["cuna_en_carro"][1], -.08)
        self.assertEqual(d["E4"]["reposo"][2], .12)
        self.assertEqual(d["E4"]["z_transito"], .12)
        self.assertEqual(len(guardados), 3)    # progreso guardado tras cada pose

    def test_capturar_con_enter_lee_el_brazo_y_recupera_el_torque(self):
        d = vacios()
        eventos = []
        lecturas = iter([[100., 0., 0., -180., 0., 0.]] + [None] * 30)
        respuestas = iter([""] + ["s"] * 30)
        with redirect_stdout(io.StringIO()):
            ed.asistente(d, 1, lambda _: next(respuestas), lambda x: None, lambda: next(lecturas),
                         lambda: eventos.append("soltar"), lambda: eventos.append("recuperar"))
        self.assertEqual(d["E1"]["dock_en_base"], [.1, 0., 0., -180., 0., 0.])
        self.assertEqual(eventos[:2], ["soltar", "recuperar"])

    def test_lectura_fallida_no_escribe_nada_y_vuelve_a_preguntar(self):
        d = vacios()
        respuestas = iter(["", "s"] + ["s"] * 30)
        with redirect_stdout(io.StringIO()) as salida:
            ed.asistente(d, 1, lambda _: next(respuestas), lambda x: None, lambda: None)
        self.assertIsNone(d["E1"]["dock_en_base"])
        self.assertIn("No se pudo leer el brazo", salida.getvalue())


class LineaDeComandosTest(unittest.TestCase):
    def ejecutar(self, tmp, *args):
        with redirect_stdout(io.StringIO()) as s:
            try:
                codigo = ed.main(["--mesas", str(tmp / "m.json"), "--articulares", str(tmp / "a.json"),
                                  "--config", str(tmp / "c.json"), *args])
            except SystemExit as e:
                codigo = e.code
        return codigo, s.getvalue()

    def preparar(self, tmp, datos=None):
        (tmp / "m.json").write_text(json.dumps(datos or datos_completos()))
        (tmp / "c.json").write_text(json.dumps({
            "puerto_serie": "/dev/x", "baudios": 1, "clase": "MyCobot280", "modo_coords": 1, "velocidad": 30,
            "tolerancia_pos_mm": 2., "tolerancia_ang_deg": 2., "area_m": [[-.3, .3], [-.3, .3], [-.2, .25]],
            "inclinacion_deg": [-180., 0.], "limites_articulares_deg": None,
            "pinza": {"abierta": 100., "vacia": 0., "con_pieza": 30., "tolerancia": 5., "plazo_s": 3.}}))

    def test_mostrar_e_introducir(self):
        with TemporaryDirectory() as t:
            tmp = Path(t)
            self.preparar(tmp, vacios())
            codigo, texto = self.ejecutar(tmp, "introducir", "3", "reposo", "0 0 120 -180 0 0")
            self.assertEqual(codigo, 0)
            codigo, texto = self.ejecutar(tmp, "mostrar", "3")
            self.assertIn("[0.0, 0.0, 120.0, -180.0, 0.0, 0.0]", texto)
            self.assertIn("sin enseñar", texto)
            self.assertNotEqual(self.ejecutar(tmp, "introducir", "3", "reposo", "1 2")[0], 0)

    def test_revisar_pide_verificacion_articular_y_pasa_cuando_esta(self):
        with TemporaryDirectory() as t:
            tmp = Path(t)
            self.preparar(tmp)
            codigo, texto = self.ejecutar(tmp, "revisar", "1")
            self.assertEqual(codigo, 1)
            self.assertIn("ARTICULAR sin verificar", texto)
            reloj = Reloj()
            sim = BrazoSimulado(reloj, velocidad_mm_s=300.)
            brazo = BrazoPyMyCobot(McFalso(sim))
            with patch.object(ed, "abrir_brazo", lambda *a: brazo), \
                    patch.object(ed, "PUERTO", lambda b, c: PuertoConfirmado(b, c, reloj, reloj.paso)):
                codigo, texto = self.ejecutar(tmp, "verificar", "1", "--zona-segura")
            self.assertEqual(codigo, 0, texto)
            self.assertIn("sin fallos", texto)
            codigo, texto = self.ejecutar(tmp, "revisar", "1")
            self.assertEqual((codigo, "ARTICULAR" in texto), (0, False), texto)

    def test_verificar_exige_zona_segura_y_poses_completas(self):
        with TemporaryDirectory() as t:
            tmp = Path(t)
            self.preparar(tmp)
            self.assertNotEqual(self.ejecutar(tmp, "verificar", "1")[0], 0)
            self.preparar(tmp, vacios())
            codigo, texto = self.ejecutar(tmp, "verificar", "1", "--zona-segura")
            self.assertNotEqual(codigo, 0)


if __name__ == "__main__":
    unittest.main()
