"""PuertoConfirmado: un retorno normal significa operación completada; plazo e interrupción detienen el brazo."""
from threading import Event
import unittest

from app_equipo.adaptador import ConfigBrazo, PuertoConfirmado
from app_equipo.geometria import Punto
from app_equipo.puerto import Interrumpido
from banco.tanda import Reloj
from tests.brazo_simulado import BrazoSimulado

CFG = ConfigBrazo(velocidad=30, tolerancia_pos_mm=2., tolerancia_ang_deg=2., pinza_abierta=100., pinza_vacia=0.,
                  pinza_con_pieza=30., tolerancia_pinza=5., area_m=((-.3, .3), (-.3, .3), (0., .25)),
                  inclinacion_deg=(-180., 0.), plazo_pinza_s=3.)


class AdaptadorTest(unittest.TestCase):
    def setUp(self):
        self.reloj = Reloj()
        self.brazo = BrazoSimulado(self.reloj)
        self.puerto = PuertoConfirmado(self.brazo, CFG, self.reloj, self.reloj.paso)

    def test_mover_vuelve_solo_cuando_llego(self):
        self.assertTrue(self.puerto.mover(Punto(.1, .05, .12, 30)))
        x, y, z, *_ = self.brazo.leer_coords()
        self.assertAlmostEqual(x, 100., delta=2)
        self.assertGreater(self.reloj(), 1.0)  # esperó el movimiento (≈ 1,1 s a 100 mm/s)
        self.assertEqual(self.brazo.comandos[0][1][3:], [-180., 0., 30])  # inclinación configurada

    def test_un_punto_con_su_inclinacion_la_conserva(self):
        self.puerto.mover(Punto(.1, 0, .12, 0, -178., 2.))
        self.assertEqual(self.brazo.comandos[0][1][3:5], [-178., 2.])

    def test_mover_a_donde_ya_esta_tambien_confirma(self):
        self.assertTrue(self.puerto.mover(Punto(0, 0, .15, 0)))

    def test_brazo_atascado_lanza_timeout_y_lo_detiene(self):
        self.brazo.atascado = True
        with self.assertRaisesRegex(TimeoutError, "llegar al punto"):
            self.puerto.mover(Punto(.1, 0, .12, 0), plazo_s=1.)
        self.assertEqual(self.brazo.detenciones, 1)
        self.assertAlmostEqual(self.reloj(), 1., delta=.1)  # no esperó más que el plazo

    def test_una_operacion_bloqueante_se_corta_en_el_plazo_aunque_dure_mas(self):
        self.brazo.v = 10.  # 150 mm tardarían 15 s
        with self.assertRaises(TimeoutError):
            self.puerto.mover(Punto(.15, 0, .15, 0), plazo_s=2.)
        self.assertLess(self.reloj(), 2.5)

    def test_interrupcion_detiene_y_lanza(self):
        cancelar = Event()
        pasos = {"n": 0}
        original = self.reloj.paso

        def paso(s):
            pasos["n"] += 1
            if pasos["n"] == 4:
                cancelar.set()
            return original(s)
        puerto = PuertoConfirmado(self.brazo, CFG, self.reloj, paso)
        with self.assertRaises(Interrumpido):
            puerto.mover(Punto(.2, 0, .12, 0), plazo_s=10., cancelar=cancelar)
        self.assertEqual(self.brazo.detenciones, 1)

    def test_sin_lecturas_no_se_confirma(self):
        self.brazo.sin_lectura = True
        with self.assertRaises(TimeoutError):
            self.puerto.mover(Punto(.1, 0, .12, 0), plazo_s=1.)

    def test_destino_fuera_del_area_o_sin_inclinacion_se_rechaza(self):
        with self.assertRaises(ValueError):
            self.puerto.mover(Punto(.5, 0, .1, 0))
        self.assertEqual(self.brazo.comandos, [])
        sin = PuertoConfirmado(self.brazo, ConfigBrazo(**{**CFG.__dict__, "inclinacion_deg": None}), self.reloj, self.reloj.paso)
        self.assertFalse(sin.validar_recorrido((Punto(0, 0, .1, 0),)))
        self.assertTrue(sin.validar_recorrido((Punto(0, 0, .1, 0, -180, 0),)))
        self.assertFalse(self.puerto.validar_recorrido((Punto(0, 0, .1, 0), Punto(0, .31, .1, 0))))

    def test_cerrar_con_pieza_es_true_y_vacia_o_desconocida_es_false(self):
        self.assertTrue(self.puerto.cerrar())
        self.brazo.hay_pieza = False
        self.brazo.pinza = 100.
        self.assertFalse(self.puerto.cerrar())  # se cerró del todo: no hay pieza
        self.brazo.hay_pieza = True
        self.brazo.sin_lectura = True
        with self.assertRaises(TimeoutError):  # no se puede saber si hay pieza
            self.puerto.cerrar()

    def test_abrir_exige_la_pinza_abierta(self):
        self.puerto.cerrar()
        self.assertTrue(self.puerto.abrir())
        self.assertAlmostEqual(self.brazo.leer_pinza(), 100., delta=5)
        self.brazo.pinza_con_pieza = 50.  # la pinza se queda a medias
        self.brazo._pinza_destino = 50.
        orig = self.brazo.enviar_pinza
        self.brazo.enviar_pinza = lambda v, s: (orig(v, s), setattr(self.brazo, "_pinza_destino", 50.))[0]
        with self.assertRaisesRegex(RuntimeError, "no quedó abierta"):
            self.puerto.abrir()

    def test_configuracion_incoherente_se_rechaza(self):
        for cambio in ({"pinza_con_pieza": 2.}, {"tolerancia_pos_mm": 0.}, {"area_m": ((0, 0), (0, 1), (0, 1))},
                       {"velocidad": float("nan")}):
            with self.assertRaises(ValueError):
                ConfigBrazo(**{**CFG.__dict__, **cambio})


if __name__ == "__main__":
    unittest.main()


class OrdenYLecturaTest(unittest.TestCase):
    """La consigna enviada a la pinza y la lectura esperada son valores distintos (J09: orden 100 → lectura 99)."""
    def test_abre_con_la_orden_y_confirma_con_la_lectura(self):
        reloj = Reloj()
        sim = BrazoSimulado(reloj)
        enviados = []
        orig = sim.enviar_pinza

        def enviar(v, s):
            enviados.append((v, s))
            orig(v, s)
            sim._pinza_destino = 99. if v == 100 else sim._pinza_destino
        sim.enviar_pinza = enviar
        cfg = ConfigBrazo(**{**CFG.__dict__, "pinza_abierta": 99., "orden_abrir": 100., "velocidad_pinza": 50.,
                             "tolerancia_pinza": .5})
        self.assertTrue(PuertoConfirmado(sim, cfg, reloj, reloj.paso).abrir())
        self.assertEqual(enviados[-1], (100., 50.))

    def test_cierra_con_la_orden_de_cierre(self):
        reloj = Reloj()
        sim = BrazoSimulado(reloj, hay_pieza=True)
        cfg = ConfigBrazo(**{**CFG.__dict__, "orden_cerrar": 20.})
        self.assertTrue(PuertoConfirmado(sim, cfg, reloj, reloj.paso).cerrar())
        self.assertEqual(sim.comandos[-1], ("pinza", 20.))

    def test_ordenes_y_velocidad_fuera_de_rango(self):
        for cambio in ({"orden_abrir": 101.}, {"orden_cerrar": -1.}, {"velocidad_pinza": 0.}, {"velocidad_pinza": 200.}):
            with self.assertRaises(ValueError):
                ConfigBrazo(**{**CFG.__dict__, **cambio})
        self.assertEqual(CFG.consigna_abrir, CFG.pinza_abierta)
        self.assertEqual(CFG.rapidez_pinza, CFG.velocidad)
