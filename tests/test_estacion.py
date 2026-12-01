import unittest
from dataclasses import replace
from threading import Event, Thread
from unittest.mock import patch

from app_equipo.estrategia import EstrategiaDeCambio, INTERCAMBIOS, planificar
from app_equipo.geometria import PoseDock, Punto, cargar_mesa
from banco.tanda import BrazoBanco, Reloj, mesa_ficticia

CENTRO = PoseDock(0, 0, 0)


class EstacionTest(unittest.TestCase):
    def setUp(self):
        self.reloj = Reloj()
        self.brazo = BrazoBanco(self.reloj, .1)
        self.mesa = mesa_ficticia()

    def estrategia(self, estacion=2, plazo=20):
        return EstrategiaDeCambio(estacion, self.mesa, self.brazo, 0, plazo, self.reloj)

    def test_ciclo_de_cuatro_ranuras_por_rol(self):
        for estacion, (entrada, salida) in INTERCAMBIOS.items():
            with self.subTest(estacion=estacion):
                e = self.estrategia(estacion)
                for n in range(4):
                    r = e.cambiar(CENTRO, entrada)
                    self.assertTrue(r.ok, r.error)
                    self.assertEqual(r.pieza_dejo, salida)
                    usados = [p.punto for p, t in e.ultimo_registro]
                    if estacion < 4:
                        self.assertIn(self.mesa.entregas[n], usados)
                    if estacion > 1:
                        self.assertIn(self.mesa.recepciones[n], usados)
                    self.assertEqual(usados[-1], self.mesa.reposo)
                cuenta = len(self.brazo.acciones)
                self.assertFalse(e.cambiar(CENTRO, entrada).ok)
                self.assertEqual(len(self.brazo.acciones), cuenta)

    def test_transformacion_dos_marcos_y_brazo_de_palanca(self):
        m = replace(self.mesa, dock_en_base=Punto(.4, .2, -.1, 90),
                    cuna_en_carro=Punto(.1, 0, .05, 10))
        c = m.cuna(PoseDock(.03, .01, 90))
        for real, esperado in zip((c.x, c.y, c.z, c.yaw), (.29, .23, -.05, -170)):
            self.assertAlmostEqual(real, esperado)

    def test_punto_de_seis_valores_conserva_la_inclinacion(self):
        p = Punto.desde_lista([.1, .2, .3, -178., 2., 45.])
        self.assertEqual((p.rx, p.ry, p.rz, p.yaw), (-178., 2., 45., 45.))
        self.assertEqual(p.a_lista(), [.1, .2, .3, -178., 2., 45.])
        self.assertEqual(p.elevado(.4).a_lista(), [.1, .2, .4, -178., 2., 45.])
        self.assertIsNone(Punto.desde_lista([.1, .2, .3, 45.]).rx)
        with self.assertRaises(ValueError):
            Punto.desde_lista([.1, .2, .3, 45.]).a_lista()
        for malo in ([1, 2, 3], [1, 2, 3, 4, 5], [1, 2, 3, 4, 5, float("nan")], "x", None):
            with self.assertRaises(ValueError):
                Punto.desde_lista(malo)
        with self.assertRaises(ValueError):
            Punto(0, 0, 0, 0, rx=1.)  # una sola inclinación

    def test_la_cuna_hereda_la_inclinacion_de_la_herramienta(self):
        m = replace(self.mesa, cuna_en_carro=Punto(.1, 0, .05, 10, -180., 0.))
        c = m.cuna(PoseDock(.01, 0, 5))
        self.assertEqual((c.rx, c.ry), (-180., 0.))

    def test_formato_legible_en_milimetros_y_grados(self):
        from app_equipo.geometria import formatear
        self.assertIn("[100.0, -50.0, 20.0, -180.0, 0.0, 90.0]", formatear(Punto(.1, -.05, .02, 90, -180, 0)))
        self.assertIn("—", formatear(Punto(0, 0, 0, 0)))

    def test_rechazo_antes_del_primer_movimiento(self):
        e = self.estrategia()
        for pose, pieza in [(CENTRO, "C"), (PoseDock(.03, .03, 0), "A"),
                            (PoseDock(0, 0, 6.001), "A"), (PoseDock(float("nan"), 0, 0), "A")]:
            self.assertFalse(e.cambiar(pose, pieza).ok)
        with patch.object(self.brazo, "validar_recorrido", return_value=False):
            self.assertFalse(e.cambiar(CENTRO, "A").ok)
        self.assertFalse(e.requiere_revision)
        self.assertFalse(self.brazo.acciones)
        self.assertTrue(e.cambiar(PoseDock(.04, 0, -6), "A").ok)

    def test_trayectoria_completa_revisada_antes_de_actuar(self):
        e = self.estrategia()
        with patch.object(self.brazo, "validar_recorrido", autospec=True,
                          side_effect=self.brazo.validar_recorrido) as validar:
            self.assertTrue(e.cambiar(CENTRO, "A").ok)
            self.assertEqual(validar.call_args.args[0], tuple(
                action[1] for action in self.brazo.acciones if action[0] == "mover"))
        with self.assertRaises(ValueError):
            planificar(replace(self.mesa, entregas=(Punto(0, 0, .12, 0),)), 1, 0, CENTRO)

    def test_falla_despues_de_depositar_A_bloquea_repeticion(self):
        e = self.estrategia()
        with patch.object(self.brazo, "cerrar", side_effect=[True, TimeoutError("pinza")]):
            r = e.cambiar(CENTRO, "A")
        self.assertFalse(r.ok)
        self.assertTrue(any(p.accion == "abrir" and p.detalle == "a recepción" for p,t in e.ultimo_registro))
        self.assertTrue(e.requiere_revision)
        acciones = len(self.brazo.acciones)
        self.assertFalse(e.cambiar(CENTRO, "A").ok)
        self.assertEqual(len(self.brazo.acciones), acciones)
        self.assertEqual(e.ranura, 0)

    def test_plazo_en_retiro_final(self):
        e = self.estrategia(1, .85)
        self.assertFalse(e.cambiar(CENTRO, None).ok)
        self.assertEqual(len(e.ultimo_registro), 9)
        self.assertTrue(e.requiere_revision)

    def test_pinza_rechaza_orden_explicita(self):
        e = self.estrategia(1)
        for valor in (False, "vacia", None):
            with self.subTest(valor=valor):
                e = self.estrategia(1)
                with patch.object(self.brazo, "cerrar", return_value=valor):
                    r = e.cambiar(CENTRO, None)
                self.assertFalse(r.ok)
                self.assertIn("Agarre sin confirmar", r.error)
                self.assertTrue(e.requiere_revision)
                self.assertEqual(e.ranura, 0)
                self.assertEqual([p.accion for p,t in e.ultimo_registro], ["mover", "mover"])

    def test_llamadas_solapadas(self):
        e = self.estrategia()
        entrando, continuar = Event(), Event()
        def validar(puntos):
            entrando.set()
            return continuar.wait(2)
        with patch.object(self.brazo, "validar_recorrido", validar):
            respuestas = []
            hilo = Thread(target=lambda: respuestas.append(e.cambiar(CENTRO, "A")))
            hilo.start()
            try:
                self.assertTrue(entrando.wait(2))
                self.assertFalse(e.cambiar(CENTRO, "A").ok)
            finally:
                continuar.set()
                hilo.join(2)
            self.assertTrue(respuestas[0].ok)
            self.assertEqual(e.ranura, 1)

    def test_config_sin_enseñar(self):
        import json
        from pathlib import Path
        plantilla = json.loads((Path(__file__).resolve().parents[1] /
                               "configuracion/mesas.json").read_text())
        for n in INTERCAMBIOS:
            with self.assertRaises(ValueError):
                cargar_mesa(plantilla[f"E{n}"], n)
