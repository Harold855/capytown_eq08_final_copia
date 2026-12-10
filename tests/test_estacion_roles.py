import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from estacion.roles import poses as pz
from estacion.roles.brazo import Abortado, BrazoSimulado
from estacion.roles.estacion import Estacion, Servicio
from estacion.roles.mqtt_min import ClienteMQTT


def datos_de_prueba(n):
    """Poses inventadas, todas distintas y dentro de límites, solo para probar la lógica."""
    c = [0]

    def pose():
        c[0] += 1
        return [10.0 + c[0] % 40, -20.0 - c[0] % 30, 5.0 + c[0] % 20, -10.0 - c[0] % 25, 3.0 + c[0] % 15, -30.0 + c[0] % 50]

    def lugar():
        return {"sobre": pose(), "pose": pose()}
    d = pz.plantilla(n)
    d["pinza"].update(vacia=6.0, con_pieza=19.0, tol=6.5)
    d["reposo"], d["cuna"] = pose(), lugar()
    if "almacen" in d:
        d["almacen"] = [lugar() for _ in range(4)]
    if "recepcion" in d:
        d["recepcion"] = [lugar() for _ in range(4)]
    return d


def nueva(n, tmp, **kw):
    d = datos_de_prueba(n)
    b = BrazoSimulado(d, dormir=lambda s: None)
    for lugar in b.mundo:
        if lugar.startswith("almacen"):
            b.mundo[lugar] = pz.ROLES[n]["entrega"]
    return Estacion(n, d, b, tmp, dormir=lambda s: None), b


def msg(n, trae, dx=0.0, dy=0.0, dth=0.0, equipo=4):
    return {"v": 1, "ts": 1.0, "equipo": equipo, "dock": n, "pose": {"dx": dx, "dy": dy, "dth": dth}, "pieza_trae": trae}


class Poses(unittest.TestCase):
    def test_plantilla_vacia_lista_lo_que_falta(self):
        f = pz.faltantes(pz.plantilla(2), 2)
        self.assertIn("reposo", f)
        self.assertIn("cuna.pose", f)
        self.assertIn("almacen4.sobre", f)
        self.assertIn("recepcion1.pose", f)
        self.assertIn("pinza.vacia", f)

    def test_e1_no_pide_recepcion_y_e4_no_pide_almacen(self):
        self.assertFalse([x for x in pz.faltantes(pz.plantilla(1), 1) if x.startswith("recepcion")])
        self.assertFalse([x for x in pz.faltantes(pz.plantilla(4), 4) if x.startswith("almacen")])

    def test_datos_de_prueba_estan_completos(self):
        for n in (1, 2, 3, 4):
            self.assertEqual(pz.faltantes(datos_de_prueba(n), n), [])

    def test_angulo_fuera_de_limite_es_invalido(self):
        d = datos_de_prueba(1)
        d["cuna"]["pose"][0] = 170.0
        self.assertIn("cuna.pose", pz.faltantes(d, 1))


class Roles(unittest.TestCase):
    def test_cuatro_vueltas_de_las_cuatro_estaciones(self):
        with tempfile.TemporaryDirectory() as tmp:
            est = {n: nueva(n, tmp) for n in (1, 2, 3, 4)}
            carro = None
            for vuelta in range(1, 5):
                for n in (1, 2, 3, 4):
                    r = est[n][0].procesar(msg(n, carro))
                    self.assertTrue(r["ok"], (vuelta, n, r))
                    carro = r["pieza_dejo"]
                self.assertIsNone(carro)  # tras E4 el carro vuelve vacío
            for n, (e, b) in est.items():
                if n > 1:  # recibió A, B y C en las ranuras de recepción, una por vuelta
                    esperado = pz.ROLES[n]["recibe"]
                    self.assertEqual([b.mundo[f"recepcion{i}"] for i in range(1, 5)], [esperado] * 4)
                if n < 4:  # y vació el almacén
                    self.assertEqual([b.mundo[f"almacen{i}"] for i in range(1, 5)], [None] * 4)
                self.assertEqual(e.vuelta, 5)
                self.assertEqual(b.caidos, [])

    def test_quinta_vuelta_dice_ranuras_agotadas(self):
        with tempfile.TemporaryDirectory() as tmp:
            e, b = nueva(1, tmp)
            for _ in range(4):
                self.assertTrue(e.procesar(msg(1, None))["ok"])
            r = e.procesar(msg(1, None))
            self.assertFalse(r["ok"])
            self.assertEqual(r["motivo"], "ranuras agotadas")

    def test_pinza_sin_cubo_no_avanza_y_reintenta_sin_repetir_lo_hecho(self):
        with tempfile.TemporaryDirectory() as tmp:
            e, b = nueva(2, tmp)
            b.mundo["almacen1"] = None  # falta el cubo B en el almacén
            r = e.procesar(msg(2, "A"))
            self.assertFalse(r["ok"])
            self.assertIn("pinza sin cubo en almacen1", r["motivo"])
            self.assertEqual(e.vuelta, 1)
            self.assertEqual(e.hecho, ["recibir"])  # lo recibido ya está en la recepción
            self.assertEqual(b.mundo["recepcion1"], "A")
            b.mundo["almacen1"] = "B"  # alguien repone el cubo y el carro reintenta
            r = e.procesar(msg(2, "A"))
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["pieza_dejo"], "B")
            self.assertEqual(b.mundo["recepcion1"], "A")  # no se recibió dos veces
            self.assertEqual(e.vuelta, 2)

    def test_cuna_vacia_en_estacion_que_recibe(self):
        with tempfile.TemporaryDirectory() as tmp:
            e, b = nueva(4, tmp)
            b.sincronizar_cuna = lambda pieza: b.mundo.__setitem__("cuna", None)  # el carro dice C pero no hay cubo
            r = e.procesar(msg(4, "C"))
            self.assertFalse(r["ok"])
            self.assertIn("pinza sin cubo en cuna", r["motivo"])

    def test_el_estado_sobrevive_a_un_reinicio(self):
        with tempfile.TemporaryDirectory() as tmp:
            e, _ = nueva(1, tmp)
            e.procesar(msg(1, None))
            e.procesar(msg(1, None))
            otra, _ = nueva(1, tmp)
            self.assertEqual(otra.vuelta, 3)
            otra.reiniciar()
            self.assertEqual(otra.vuelta, 1)


class Rechazos(unittest.TestCase):
    def prueba(self, n, trae, motivo, **kw):
        with tempfile.TemporaryDirectory() as tmp:
            e, b = nueva(n, tmp)
            if kw.pop("roja", False):
                e.bandera(True)
            if "turno" in kw:
                e.turno_equipo = kw.pop("turno")
            r = e.procesar(msg(n, trae, **kw))
            self.assertFalse(r["ok"])
            self.assertIn(motivo, r["motivo"])
            self.assertEqual(b.registro, [])  # un rechazo no mueve el brazo
            return e

    def test_pose_fuera_de_tolerancia(self):
        self.prueba(1, None, "pose fuera de tolerancia", dx=0.05)
        self.prueba(1, None, "pose fuera de tolerancia", dth=7.0)

    def test_dock_distinto(self):
        with tempfile.TemporaryDirectory() as tmp:
            e, _ = nueva(1, tmp)
            m = msg(1, None)
            m["dock"] = 2
            self.assertIn("dock", e.procesar(m)["motivo"])

    def test_bandera_roja_y_turno(self):
        self.prueba(1, None, "bandera roja", roja=True)
        self.prueba(1, None, "turno de otro equipo", turno=7)

    def test_pieza_inesperada(self):
        self.prueba(2, "B", "pieza inesperada")
        self.prueba(2, None, "pieza inesperada")
        self.prueba(1, "A", "pieza inesperada")

    def test_solicitud_mal_formada(self):
        with tempfile.TemporaryDirectory() as tmp:
            e, _ = nueva(1, tmp)
            self.assertEqual(e.procesar({"pose": {"dx": "x"}})["motivo"], "solicitud mal formada")

    def test_abortar_en_pleno_cambio_exige_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            e, b = nueva(1, tmp)
            original = b.ir
            n = [0]

            def ir(*a, **k):
                n[0] += 1
                if n[0] == 3:
                    raise Abortado("bandera roja")
                return original(*a, **k)
            b.ir = ir
            r = e.procesar(msg(1, None))
            self.assertFalse(r["ok"])
            self.assertIn("Requiere revisión", r["motivo"])
            b.ir = original
            r2 = e.procesar(msg(1, None))
            self.assertIn("requiere revisión", r2["motivo"])
            e.reconciliar()
            self.assertTrue(e.procesar(msg(1, None))["ok"])


def puerto_libre():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class PorMQTT(unittest.TestCase):
    def test_solicitud_resultado_y_estados_por_un_broker_real(self):
        import importlib.util
        ruta = Path(__file__).resolve().parents[1] / "carrito" / "herramientas" / "pista_local.py"
        spec = importlib.util.spec_from_file_location("pista_local_prueba", ruta)
        pl = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(pl)
        puerto = puerto_libre()
        broker = pl.Broker(puerto)
        threading.Thread(target=broker.correr, daemon=True).start()
        with tempfile.TemporaryDirectory() as tmp:
            e, b = nueva(2, tmp)
            svc = Servicio(e, "127.0.0.1", puerto, 4, t_estado=0.2, t_lista=0.1)
            threading.Thread(target=svc.correr, daemon=True).start()
            recibidos = []
            carro = ClienteMQTT("127.0.0.1", puerto, "carro_prueba", lambda t, m: recibidos.append((t, m)))
            carro.suscribir("granprix/estacion/2/resultado")
            carro.suscribir("granprix/estacion/2/estado")
            threading.Thread(target=carro.correr, daemon=True).start()
            carro.conectado.wait(5)
            t0 = time.time()
            while not any(m.get("estado") == "ESPERANDO" for t, m in recibidos if t.endswith("/estado")) and time.time() - t0 < 5:
                time.sleep(0.05)
            carro.publicar("granprix/estacion/2/solicitud", msg(2, "A", 0.01, -0.01, 2.0), qos=1)
            t0 = time.time()
            while not any(t.endswith("/resultado") for t, m in recibidos) and time.time() - t0 < 8:
                time.sleep(0.05)
            res = [m for t, m in recibidos if t.endswith("/resultado")]
            self.assertTrue(res and res[0]["ok"], recibidos)
            self.assertEqual(res[0]["pieza_dejo"], "B")
            estados = [m["estado"] for t, m in recibidos if t.endswith("/estado")]
            self.assertIn("CAMBIANDO", estados)
            self.assertIn("LISTA", estados)
            carro.publicar("granprix/estacion/2/solicitud", msg(2, "A", 0.09), qos=1)
            time.sleep(1.0)
            res = [m for t, m in recibidos if t.endswith("/resultado")]
            self.assertEqual(res[-1]["motivo"], "pose fuera de tolerancia")
            svc.parar.set()
            carro.cerrar()


if __name__ == "__main__":
    unittest.main()


class Ensenar(unittest.TestCase):
    class Brazo:
        def __init__(self, lecturas):
            self.lecturas, self.eventos = list(lecturas), []

        def angulos(self):
            return self.lecturas.pop(0)

        def liberar(self):
            self.eventos.append("liberar")

        def bloquear(self):
            self.eventos.append("bloquear")

    def test_enseña_solo_lo_que_falta_y_guarda_cada_pose(self):
        from estacion.roles import ensenar as en
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "p.json"
            d = datos_de_prueba(1)
            d["cuna"]["pose"] = None
            d["almacen"][2]["sobre"] = None
            en.guardar(ruta, d)
            b = self.Brazo([[10, 10, 10, 10, 10, 10], [20, 20, 20, 20, 20, 20]])
            respuestas = iter(["s", "", "", "q"])  # s: salta el tránsito opcional
            en.ensenar(d, 1, ruta, b, pedir=lambda m: next(respuestas), imprimir=lambda *a: None)
            g = json.loads(ruta.read_text(encoding="utf-8"))
            self.assertEqual(g["cuna"]["pose"], [10.0] * 6)
            self.assertEqual(g["almacen"][2]["sobre"], [20.0] * 6)
            self.assertEqual(pz.faltantes(g, 1), [])

    def test_lectura_cerca_del_limite_se_rechaza(self):
        from estacion.roles import ensenar as en
        with tempfile.TemporaryDirectory() as tmp:
            ruta = Path(tmp) / "p.json"
            d = datos_de_prueba(1)
            d["cuna"]["pose"] = None
            b = self.Brazo([[168, 0, 0, 0, 0, 0], [10, 10, 10, 10, 10, 10]])
            respuestas = iter(["s", "", "", "q"])
            en.ensenar(d, 1, ruta, b, pedir=lambda m: next(respuestas), imprimir=lambda *a: None)
            self.assertEqual(d["cuna"]["pose"], [10.0] * 6)

    def test_con_torque_suelto_siempre_se_vuelve_a_bloquear(self):
        from estacion.roles import ensenar as en
        with tempfile.TemporaryDirectory() as tmp:
            d = datos_de_prueba(1)
            d["cuna"]["pose"] = None
            b = self.Brazo([[10, 10, 10, 10, 10, 10]])
            ent = iter(["s", "", "", "", "q"])

            def pedir(m):
                x = next(ent)
                return x
            en.ensenar(d, 1, Path(tmp) / "p.json", b, pedir=pedir, imprimir=lambda *a: None, soltar=True)
            self.assertEqual(b.eventos, ["liberar", "bloquear"])
