"""Carrito ↔ supervisor ↔ app_equipo de punta a punta con mensajes MQTT del contrato y un brazo simulado."""
import sys
import unittest
from concurrent.futures import Future
from pathlib import Path

from app_equipo.estrategia import EstrategiaDeCambio, INTERCAMBIOS
from banco.tanda import BrazoBanco, Reloj, mesa_ficticia
from jetcobot import supervisor_estacion as se

PAQUETE = Path(__file__).resolve().parents[1] / "carrito" / "granprix_carrito"
sys.path.insert(0, str(PAQUETE))
from granprix_carrito.nucleo import contrato as ct   # noqa: E402  (el contrato real del carrito del Equipo 4)

EQUIPO = 4


class Sincrono:
    """Ejecutor que corre la estrategia al instante: la prueba no depende de hilos."""
    def submit(self, fn, *args):
        f = Future()
        try:
            f.set_result(fn(*args))
        except Exception as e:
            f.set_exception(e)
        return f


class Pendiente:
    """Ejecutor cuya tarea no termina hasta que la prueba lo decida (maniobra en curso)."""
    def __init__(self):
        self.futuro = Future()
        self.llamadas = []

    def submit(self, fn, *args):
        self.llamadas.append(args)
        return self.futuro


class Estacion:
    def __init__(self, n, ejecutor=None, plazo=50., t_max=10.):
        self.reloj, self.brazo = Reloj(), None
        self.brazo = BrazoBanco(self.reloj, .2)
        self.estrategia = EstrategiaDeCambio(n, mesa_ficticia(), self.brazo, 0, plazo, self.reloj)
        self.interrumpida, self.detenida = 0, 0
        original = self.estrategia.interrumpir
        self.estrategia.interrumpir = lambda: (setattr(self, "interrumpida", self.interrumpida + 1), original())[-1]
        self.sup = se.SupervisorEstacion(se.ConfigSupervisor(n, equipo_por_defecto=EQUIPO, t_max_cambio_s=t_max), self.estrategia,
                                         lambda: setattr(self, "detenida", self.detenida + 1), ejecutor or Sincrono())
        self.t = 0.
        self.publicado = []

    def paso(self, dt=.1):
        self.t += dt
        self.publicado += self.sup.paso(self.t)
        return self.publicado

    def pedir(self, dock, dx=0., dy=0., dth=0., pieza=None, equipo=EQUIPO):
        topico = ct.t_solicitud(dock)
        self.sup.recibir(self.t, topico, ct.solicitud(self.t, equipo, dock, dx, dy, dth, pieza))

    def resultados(self):
        return [m for t, m, q, r in self.publicado if t.endswith("/resultado")]

    def estados(self):
        return [m["estado"] for t, m, q, r in self.publicado if t.endswith("/estado")]


def lista(n=2, **kw):
    e = Estacion(n, **kw)
    e.sup.recibir(0., "granprix/carrera/estado", {"v": 1, "fase": "carrera", "equipos": [EQUIPO]})
    e.paso()
    return e


class FlujoNormalTest(unittest.TestCase):
    def test_solicitud_del_carrito_cambia_la_pieza_y_devuelve_el_resultado(self):
        e = lista(2)
        self.assertEqual(e.estados()[-1], "ESPERANDO")
        e.pedir(2, .021, -.012, 1.8, "A")           # el ejemplo del contrato
        e.paso()
        r = e.resultados()[0]
        self.assertTrue(r["ok"])
        self.assertEqual((r["pieza_dejo"], r["equipo"], r["v"]), ("B", EQUIPO, 1))
        self.assertGreater(r["t_cambio"], 0)
        self.assertEqual(e.estados()[-1], "LISTA")
        self.assertEqual([a[0] for a in e.brazo.acciones].count("cerrar"), 2)     # recibe A y toma B

    def test_los_mensajes_se_ajustan_a_lo_que_lee_el_carrito(self):
        e = lista(2)
        e.pedir(2, 0, 0, 0, "A")
        e.paso()
        topico, msg, qos, retenido = [p for p in e.publicado if p[0].endswith("/resultado")][0]
        self.assertEqual(ct.estacion_de_topico(topico), (2, "resultado"))
        self.assertEqual(qos, 1)
        self.assertFalse(retenido)
        self.assertTrue({"ok", "pieza_dejo", "t_cambio", "equipo"} <= set(msg))     # lo que lee el piloto
        for t, m, q, r in e.publicado:
            if t.endswith("/estado"):
                self.assertTrue(r)
                self.assertIn(m["estado"], {"LIBRE", "ESPERANDO", "CAMBIANDO", "LISTA", "OFFLINE"})
        self.assertEqual(e.sup.ultima_voluntad(), ("granprix/estacion/2/estado", {"v": 1, "ts": 0, "estado": "OFFLINE"}))
        self.assertIn(ct.t_turno(EQUIPO), ["granprix/eq04/turno"])

    def test_cuatro_vueltas_cuatro_estaciones(self):
        estaciones = {n: lista(n) for n in (1, 2, 3, 4)}
        for vuelta in range(4):
            for n, e in estaciones.items():
                entrada, salida = INTERCAMBIOS[n]
                e.t += 2
                e.paso()
                self.assertEqual(e.estados()[-1], "ESPERANDO", (vuelta, n))
                e.pedir(n, .01, -.01, 1., entrada)
                e.paso()
                r = e.resultados()[-1]
                self.assertTrue(r["ok"], (vuelta, n, r))
                self.assertEqual(r["pieza_dejo"], salida)
        self.assertEqual(sum(len(e.resultados()) for e in estaciones.values()), 16)
        e = estaciones[2]
        e.t += 2
        e.paso()
        e.pedir(2, 0, 0, 0, "A")                 # quinta vuelta: no quedan ranuras
        e.paso()
        self.assertFalse(e.resultados()[-1]["ok"])


class RechazosTest(unittest.TestCase):
    def rechazo(self, e):
        r = e.resultados()[-1]
        self.assertFalse(r["ok"])
        return r["motivo"]

    def test_rechazos_con_motivo(self):
        e = lista(2)
        e.pedir(2, equipo=7, pieza="A")
        e.paso()
        self.assertIn("turno", self.rechazo(e))
        e.sup.recibir(e.t, ct.t_solicitud(2), ct.solicitud(e.t, EQUIPO, 3, 0, 0, 0, "A"))   # el dock del mensaje no es el de la estación
        e.paso()
        self.assertIn("dock", self.rechazo(e))
        e.pedir(2, dx=.05, dy=.0, pieza="A")
        e.paso()
        self.assertIn("tolerancia", self.rechazo(e))
        e.pedir(2, dth=6.5, pieza="A")
        e.paso()
        self.assertIn("tolerancia", self.rechazo(e))
        e.sup.recibir(e.t, "granprix/estacion/2/solicitud", {"v": 1, "equipo": EQUIPO, "dock": 2, "pose": {"dx": "x"}})
        e.paso()
        self.assertIn("mal formada", self.rechazo(e))
        self.assertEqual(e.brazo.acciones, [])               # nada se movió
        self.assertEqual(e.estados()[-1], "ESPERANDO")

    def test_pieza_equivocada_la_rechaza_la_estrategia_sin_mover(self):
        e = lista(2)
        e.pedir(2, pieza="B")
        e.paso()
        self.assertFalse(e.resultados()[-1]["ok"])
        self.assertEqual(e.brazo.acciones, [])

    def test_sin_turno_no_hay_pit(self):
        e = Estacion(2)
        e.sup.cfg = se.ConfigSupervisor(2, equipo_por_defecto=None)
        e.paso()
        self.assertEqual(e.estados()[-1], "LIBRE")
        e.pedir(2, pieza="A")
        e.paso()
        self.assertIn("turno", self.rechazo(e))

    def test_turno_de_la_estacion_manda(self):
        e = lista(2)
        e.sup.recibir(e.t, "granprix/estacion/2/turno", {"v": 1, "equipo": 9})
        e.pedir(2, pieza="A")
        e.paso()
        self.assertIn("turno", self.rechazo(e))

    def test_una_segunda_solicitud_durante_el_cambio_se_rechaza(self):
        pend = Pendiente()
        e = lista(2, ejecutor=pend)
        e.pedir(2, pieza="A")
        e.paso()
        self.assertEqual(e.estados()[-1], "CAMBIANDO")
        e.pedir(2, pieza="A")
        e.paso()
        self.assertIn("CAMBIANDO", self.rechazo(e))
        self.assertEqual(len(pend.llamadas), 1)


class SeguridadTest(unittest.TestCase):
    def test_tiempo_maximo_corta_y_publica_ok_false(self):
        pend = Pendiente()
        e = lista(2, ejecutor=pend, t_max=10.)
        e.pedir(2, pieza="A")
        e.paso(5.)
        self.assertEqual(e.resultados(), [])
        e.paso(6.)
        r = e.resultados()[-1]
        self.assertFalse(r["ok"])
        self.assertIn("tiempo máximo", r["motivo"])
        self.assertEqual((e.interrumpida, e.detenida), (1, 1))
        self.assertEqual(e.estados()[-1], "LISTA")

    def test_bandera_roja_durante_el_cambio_corta_y_rechaza_despues(self):
        pend = Pendiente()
        e = lista(2, ejecutor=pend)
        e.pedir(2, pieza="A")
        e.paso()
        e.sup.recibir(e.t, "granprix/carrera/bandera", {"v": 1, "bandera": "roja"})
        e.paso()
        self.assertFalse(e.resultados()[-1]["ok"])
        self.assertEqual((e.interrumpida, e.detenida), (1, 1))
        e.paso(2.)
        e.pedir(2, pieza="A")
        e.paso()
        self.assertEqual(e.resultados()[-1]["motivo"], "bandera roja")
        e.sup.recibir(e.t, "granprix/carrera/bandera", {"v": 1, "bandera": "verde"})
        e.paso()
        self.assertEqual(e.estados()[-1], "ESPERANDO")

    def test_sin_broker_mas_de_3_s_corta_y_al_volver_sigue(self):
        e = lista(2)
        e.sup.enlace(e.t, False)
        e.paso(2.)
        self.assertEqual(e.detenida, 0)
        e.paso(1.5)
        self.assertEqual((e.interrumpida, e.detenida), (1, 1))
        e.sup.enlace(e.t, True)
        e.paso(1.5)
        self.assertEqual(e.estados()[-1], "ESPERANDO")
        e.pedir(2, pieza="A")
        e.paso()
        self.assertTrue(e.resultados()[-1]["ok"])

    def test_un_error_de_la_estrategia_no_tumba_al_supervisor_y_ordena_detener(self):
        e = lista(2)
        e.estrategia.cambiar = lambda pose, pieza: 1 / 0
        e.pedir(2, pieza="A")
        e.paso()
        r = e.resultados()[-1]
        self.assertFalse(r["ok"])
        self.assertIn("ZeroDivisionError", r["motivo"])
        self.assertEqual(e.detenida, 1)

    def test_fallo_de_la_pinza_deja_ok_false_y_bloquea_hasta_reconciliar(self):
        e = lista(2)
        e.brazo.cerrar = lambda: False
        e.pedir(2, pieza="A")
        e.paso()
        self.assertFalse(e.resultados()[-1]["ok"])
        e.t += 2
        e.paso()
        e.pedir(2, pieza="A")
        e.paso()
        self.assertIn("Reconciliar", e.resultados()[-1]["motivo"])

    def test_el_supervisor_no_suelta_el_torque(self):
        import inspect
        self.assertNotIn("soltar", inspect.getsource(se).lower().replace("nunca suelta", "").replace("no suelta", "")
                         .replace("soltar el torque", ""))


class FalsoCliente:
    """Cliente MQTT de mentira: entrega al supervisor lo que la prueba le diga y guarda lo que se publica."""
    def __init__(self, mensajes, cuando_espera=()):
        """`mensajes` llegan al conectar; `cuando_espera` (el carrito) solo cuando la estación publica ESPERANDO."""
        self.mensajes, self.cuando_espera, self.publicado, self.suscrito, self.cerrado = mensajes, list(cuando_espera), [], [], False
        self.on_connect = self.on_disconnect = self.on_message = None

    def connect_async(self, broker, puerto, keepalive=60):
        self.destino = (broker, puerto)

    def loop_start(self):
        self.on_connect(self)
        import json
        from types import SimpleNamespace
        for topico, msg in self.mensajes:
            self.on_message(self, None, SimpleNamespace(topic=topico, payload=json.dumps(msg).encode()))
        self.on_message(self, None, SimpleNamespace(topic="granprix/estacion/2/solicitud", payload=b"no es json"))

    def subscribe(self, topico, qos=0):
        self.suscrito.append(topico)

    def publish(self, topico, payload, qos=0, retain=False):
        import json
        mensaje = json.loads(payload)
        self.publicado.append((topico, mensaje, qos, retain))
        if topico.endswith("/estado") and mensaje["estado"] == "ESPERANDO" and self.cuando_espera:
            from types import SimpleNamespace
            for t, m in self.cuando_espera:
                self.on_message(self, None, SimpleNamespace(topic=t, payload=json.dumps(m).encode()))
            self.cuando_espera = []

    def loop_stop(self):
        pass

    def disconnect(self):
        self.cerrado = True


class CorredorMqttTest(unittest.TestCase):
    def correr(self, mensajes, argv=("--estacion", "2", "--simulado"), cuando_espera=()):
        import time
        from jetcobot import supervisor_mqtt as sm
        cliente = FalsoCliente(mensajes, cuando_espera)
        reloj = Reloj()
        sm.main(list(argv), crear_cliente=lambda *a: cliente, reloj=lambda: reloj.paso(.1), esperar=lambda _: time.sleep(.003),
                iteraciones=120)
        return cliente

    def test_de_punta_a_punta_con_el_broker_de_mentira(self):
        solicitud = ct.solicitud(1., EQUIPO, 2, .02, -.01, 2., "A")
        c = self.correr([("granprix/carrera/estado", {"v": 1, "fase": "carrera", "equipos": [EQUIPO]})],
                        cuando_espera=[(ct.t_solicitud(2), solicitud)])
        self.assertEqual(c.suscrito, ["granprix/carrera/#", "granprix/estacion/2/#"])
        resultados = [m for t, m, q, r in c.publicado if t.endswith("/resultado")]
        self.assertEqual(len(resultados), 1)
        self.assertTrue(resultados[0]["ok"])
        self.assertEqual(resultados[0]["pieza_dejo"], "B")
        estados = [m["estado"] for t, m, q, r in c.publicado if t.endswith("/estado")]
        self.assertIn("CAMBIANDO", estados)
        self.assertEqual(estados[-1], "OFFLINE")                # al salir deja el último testamento
        self.assertTrue(c.cerrado)

    def test_un_mensaje_invalido_no_tumba_nada(self):
        c = self.correr([("granprix/carrera/estado", {"v": 1, "fase": "carrera", "equipos": [EQUIPO]})])
        self.assertTrue(any(m.get("estado") == "ESPERANDO" for t, m, q, r in c.publicado))

    def test_argumentos_peligrosos(self):
        import contextlib
        import io
        from jetcobot import supervisor_mqtt as sm
        for argv in (["--estacion", "2"], ["--estacion", "2", "--brazo-directo"],
                     ["--estacion", "2", "--simulado", "--brazo-directo"],
                     ["--estacion", "2", "--simulado", "--plazo-s", "20"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                sm.main(argv, crear_cliente=lambda *a: None)

    def test_brazo_real_exige_configuracion_y_mesa_completas(self):
        import contextlib
        import io
        import tempfile
        from jetcobot import supervisor_mqtt as sm
        vacio = Path(tempfile.mkdtemp()) / "m.json"
        vacio.write_text('{"E2": {}}')
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            sm.main(["--estacion", "2", "--brazo-directo", "--zona-segura", "--mesas", str(vacio)], crear_cliente=lambda *a: None,
                    abrir=lambda *a: self.fail("no debe abrir el brazo con la mesa o la configuración incompletas"))


if __name__ == "__main__":
    unittest.main()
