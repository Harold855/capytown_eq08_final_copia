"""Sección 2.6: confirmación de operaciones, agarre explícito y plazo interrumpible."""
from threading import Thread
import unittest
from unittest.mock import patch

from app_equipo.adaptador import ConfigBrazo, PuertoConfirmado
from app_equipo.cronometro import Cronometro, PuertoCronometrado
from app_equipo.estrategia import EstrategiaDeCambio
from app_equipo.geometria import Mesa, PoseDock, Punto
from banco.tanda import BrazoBanco, Reloj, mesa_ficticia
from tests.brazo_simulado import BrazoSimulado

CENTRO = PoseDock(0, 0, 0)
CFG = ConfigBrazo(velocidad=30, tolerancia_pos_mm=2., tolerancia_ang_deg=2., pinza_abierta=100., pinza_vacia=0.,
                  pinza_con_pieza=30., tolerancia_pinza=5., area_m=((-.3, .3), (-.3, .3), (-.2, .25)),
                  inclinacion_deg=(-180., 0.), plazo_pinza_s=3.)


class Ambiguo(BrazoBanco):
    """Un puerto que devuelve None en mover y abrir: no se sabe si terminaron."""
    def mover(self, punto):
        super().mover(punto)

    def abrir(self):
        super().abrir()


class ConfirmacionTest(unittest.TestCase):
    def setUp(self):
        self.reloj = Reloj()

    def test_none_en_mover_no_se_toma_como_exito(self):
        e = EstrategiaDeCambio(2, mesa_ficticia(), Ambiguo(self.reloj, .1), 0, 20, self.reloj)
        r = e.cambiar(CENTRO, "A")
        self.assertFalse(r.ok)
        self.assertIn("mover sin confirmar", r.error)
        self.assertTrue(e.requiere_revision)

    def test_none_en_abrir_tampoco(self):
        class SoloAbrir(BrazoBanco):
            def abrir(self):
                super().abrir()
        e = EstrategiaDeCambio(1, mesa_ficticia(), SoloAbrir(self.reloj, .1), 0, 20, self.reloj)
        r = e.cambiar(CENTRO, None)
        self.assertFalse(r.ok)
        self.assertIn("abrir sin confirmar", r.error)

    def test_se_puede_aceptar_none_si_se_decide_explicitamente(self):
        e = EstrategiaDeCambio(2, mesa_ficticia(), Ambiguo(self.reloj, .1), 0, 20, self.reloj, exigir_confirmacion=False)
        self.assertTrue(e.cambiar(CENTRO, "A").ok)

    def test_valores_raros_tampoco_son_exito(self):
        for valor in ("ok", 1, 0):
            with self.subTest(valor=valor):
                brazo = BrazoBanco(self.reloj, .1)
                e = EstrategiaDeCambio(2, mesa_ficticia(), brazo, 0, 20, self.reloj)
                with patch.object(brazo, "mover", return_value=valor):
                    self.assertFalse(e.cambiar(CENTRO, "A").ok)


class PlazoTest(unittest.TestCase):
    def montar(self, plazo, **brazo):
        reloj = Reloj()
        sim = BrazoSimulado(reloj, **brazo)
        puerto = PuertoConfirmado(sim, CFG, reloj, reloj.paso)
        mesa = Mesa(Punto(.10, 0, 0, 0), Punto(0, -.08, -.04, 0), Punto(0, 0, .12, 0), .12,
                    tuple(Punto(i * .03, .12, 0, 0) for i in range(4)), tuple(Punto(i * .03, -.12, 0, 0) for i in range(4)))
        return reloj, sim, EstrategiaDeCambio(2, mesa, puerto, 0, plazo, reloj)

    def test_ciclo_completo_con_el_puerto_confirmado(self):
        _, sim, e = self.montar(120.)
        r = e.cambiar(CENTRO, "A")
        self.assertTrue(r.ok, r.error)
        self.assertEqual(r.pieza_dejo, "B")
        self.assertFalse(e.requiere_revision)
        self.assertEqual(sim.detenciones, 0)

    def test_pinza_vacia_aborta_antes_de_mover_la_pieza(self):
        _, sim, e = self.montar(120., hay_pieza=False)
        r = e.cambiar(CENTRO, "A")
        self.assertFalse(r.ok)
        self.assertIn("Agarre sin confirmar", r.error)
        self.assertTrue(e.requiere_revision)

    def test_una_operacion_bloqueante_se_corta_en_el_plazo_de_la_maniobra(self):
        reloj, sim, e = self.montar(5.)
        sim.v = 5.   # cada traslado tardaría decenas de segundos
        r = e.cambiar(CENTRO, "A")
        self.assertFalse(r.ok)
        self.assertIn("plazo", r.error)
        self.assertLess(r.t_cambio, 5.5)        # no esperó a que terminara el traslado
        self.assertEqual(sim.detenciones, 1)
        self.assertTrue(e.requiere_revision)

    def test_el_puerto_recibe_el_plazo_restante_y_la_senal_de_cancelar(self):
        reloj = Reloj()
        recibido = []

        class Puerto(BrazoBanco):
            def mover(self, punto, plazo_s=None, cancelar=None):
                recibido.append((plazo_s, cancelar))
                return super().mover(punto)
        e = EstrategiaDeCambio(1, mesa_ficticia(), Puerto(reloj, .1), 0, 10, reloj)
        self.assertTrue(e.cambiar(CENTRO, None).ok)
        self.assertAlmostEqual(recibido[0][0], 10.)
        self.assertLess(recibido[-1][0], recibido[0][0])
        self.assertFalse(recibido[0][1].is_set())

    def test_interrumpir_corta_la_maniobra_sin_soltar_torque(self):
        import time
        sim_reloj = Reloj()
        sim = BrazoSimulado(sim_reloj)
        base = PuertoConfirmado(sim, CFG, sim_reloj, lambda s: (time.sleep(.002), sim_reloj.paso(s))[1])
        e = EstrategiaDeCambio(2, mesa_ficticia(), base, 0, 1000, sim_reloj)
        sim.atascado = True       # el primer traslado nunca termina por sí solo
        resultados = []
        hilo = Thread(target=lambda: resultados.append(e.cambiar(CENTRO, "A")))
        hilo.start()
        time.sleep(.1)
        e.interrumpir()
        hilo.join(3)
        self.assertFalse(hilo.is_alive())
        r = resultados[0]
        self.assertFalse(r.ok)
        self.assertIn("nterrump", r.error)
        self.assertEqual(sim.detenciones, 1)
        self.assertTrue(e.requiere_revision)
        self.assertFalse(e.cambiar(CENTRO, "A").ok)   # bloqueada hasta reconciliar

    def test_interrumpir_antes_de_empezar_se_limpia_en_el_siguiente_turno(self):
        reloj = Reloj()
        e = EstrategiaDeCambio(1, mesa_ficticia(), BrazoBanco(reloj, .1), 0, 20, reloj)
        e.interrumpir()
        self.assertTrue(e.cambiar(CENTRO, None).ok)


class CronometroTest(unittest.TestCase):
    def test_vueltas_acumulado_y_margen(self):
        reloj = Reloj()
        c = Cronometro(reloj)
        c.iniciar()
        reloj.paso(1.5)
        c.vuelta("acercar")
        reloj.paso(2.)
        c.vuelta("cerrar")
        t = c.tabla(plazo_s=6.)
        self.assertEqual([(v["nombre"], v["duracion_s"], v["acumulado_s"], v["margen_s"]) for v in t],
                         [("acercar", 1.5, 1.5, 4.5), ("cerrar", 2., 3.5, 2.5)])
        self.assertEqual(c.total_s, 3.5)

    def test_medir_registra_aunque_falle(self):
        reloj = Reloj()
        c = Cronometro(reloj)
        with self.assertRaises(RuntimeError), c.medir("x"):
            reloj.paso(.5)
            raise RuntimeError("fallo")
        self.assertEqual(c.vueltas[0]["duracion_s"], .5)
        with self.assertRaises(RuntimeError):
            Cronometro(reloj).vuelta("sin iniciar")

    def test_puerto_cronometrado_mide_cada_operacion_y_reenvia_solo_lo_que_acepta(self):
        reloj = Reloj()
        brazo = BrazoBanco(reloj, .25)
        c = Cronometro(reloj)
        e = EstrategiaDeCambio(1, mesa_ficticia(), PuertoCronometrado(brazo, c), 0, 20, reloj)
        self.assertTrue(e.cambiar(CENTRO, None).ok)
        nombres = [v["nombre"] for v in c.vueltas]
        self.assertEqual(nombres[0], "validar")
        self.assertEqual(nombres.count("mover"), 7)
        self.assertAlmostEqual(c.total_s, 9 * .25)
        self.assertEqual(len(brazo.acciones), 9)


if __name__ == "__main__":
    unittest.main()
