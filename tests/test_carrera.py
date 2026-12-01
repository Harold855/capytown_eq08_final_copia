import unittest
from dataclasses import replace
from unittest.mock import patch

from app_equipo.geometria import PoseDock
from banco.tanda import Circuito
from roscar.nucleo.tipos import FalloDeCarrera, Lectura
from roscar.nucleo.navegacion import Marco


class CarreraTest(unittest.TestCase):
    def setUp(self):
        self.b = Circuito()
        self.c = self.b.carrera()

    def test_tanda_completa_con_calibracion(self):
        self.c.ejecutar()
        self.assertEqual(self.b.solicitudes, [1, 2, 3, 4] * 4)
        self.assertEqual([v for v,t in self.c.cierres], [1, 2, 3, 4])
        self.assertTrue(all(p["completo"] for p in self.c.pits))
        self.assertTrue(self.b.frenado)
        self.assertIsNone(self.c.pieza)
        self.assertAlmostEqual(self.c.escalas.cd, self.b.cd_real, delta=.002)
        self.assertAlmostEqual(self.c.escalas.ca, self.b.ca_real, delta=.002)

    def test_retornar_a_E1_sin_solicitud_extra(self):
        original = self.b.leer_tag
        def perder_meta(estacion, posterior):
            lectura = original(estacion, posterior)
            if estacion == 1 and self.b.solicitudes == [1, 2, 3, 4]:
                return replace(lectura, estacion=3)
            return lectura
        with patch.object(self.b, "leer_tag", perder_meta), self.assertRaises(FalloDeCarrera):
            self.c.ejecutar(1)
        self.assertEqual(self.b.solicitudes, [1, 2, 3, 4])
        self.assertFalse(self.c.cierres)
        self.assertTrue(self.b.frenado)

    def test_barrido_de_escalas_en_cuatro_vueltas(self):
        for cd in (.95, .98, 1., 1.02, 1.05):
            for ca in (.97, 1., 1.03):
                with self.subTest(cd=cd, ca=ca):
                    circuito = Circuito(cd, ca)
                    carrera = circuito.carrera()
                    self.assertEqual(len(carrera.ejecutar()), 16)
                    self.assertEqual(len(carrera.cierres), 4)
                    self.assertTrue(all(e.ranura == 4 for e in circuito.estaciones.values()))

    def test_lectura_posterior_obligatoria(self):
        original = self.b.leer_tag
        def repetida(estacion, desde):
            actual = original(estacion, desde)
            return replace(actual, instante=desde) if self.b.solicitudes else actual
        with patch.object(self.b, "leer_tag", repetida), self.assertRaises(FalloDeCarrera):
            self.c.ejecutar(1)
        self.assertEqual(self.b.solicitudes, [1])
        self.assertEqual(self.c.pieza, "A")
        self.assertFalse(self.c.pits[0]["completo"])

    def test_tag_caducado_y_de_otro_dock(self):
        for modo in ("viejo", "ajeno"):
            b = Circuito()
            def lectura(estacion, desde):
                sello = b.reloj.paso(.01)
                b.reloj.paso(1 if modo == "viejo" else .01)
                return Lectura(2 if modo == "ajeno" else 1, sello, PoseDock(0,0,0))
            with patch.object(b, "leer_tag", lectura), self.assertRaises(FalloDeCarrera):
                b.carrera().ejecutar(1)
            self.assertFalse(b.solicitudes)

    def test_acople_agotado_sin_solicitud(self):
        self.b.real = Marco(.08, 0, -90)
        with patch.object(self.b, "ajustar") as accion, self.assertRaises(FalloDeCarrera):
            self.c.ejecutar(1)
        self.assertEqual(accion.call_count, 3)
        self.assertEqual((self.c.pits[0]["correcciones"], self.c.pits[0]["reintentos"]), (3, 2))
        self.assertFalse(self.b.solicitudes)

    def test_tercera_correccion_puede_recuperar_el_acople(self):
        self.b = Circuito(1, 1)
        self.c = self.b.carrera()
        self.b.real = Marco(.08, 0, -90)
        def corregir_a_la_tercera(_):
            if self.c.pits[0]["correcciones"] == 3:
                self.b.real = self.b.docks[1]
        with patch.object(self.b, "ajustar", corregir_a_la_tercera):
            self.c.ejecutar(1)
        self.assertEqual(self.c.pits[0]["reintentos"], 2)
        self.assertEqual(self.b.solicitudes, [1, 2, 3, 4])

    def test_margen_lineal_y_angular_antes_de_solicitar(self):
        for origen in (Marco(.038, 0, -90), Marco(0, 0, -84.5), Marco(.04,0,-84)):
            with self.subTest(origen=origen):
                b = Circuito(1, 1)
                b.real = origen
                with patch.object(b, "intercambiar", wraps=b.intercambiar) as cambio:
                    c = b.carrera()
                    c.ejecutar(1)
                estacion, pose, trae = cambio.call_args_list[0].args
                self.assertTrue(pose.en_tolerancia(.035, 5.))
                self.assertEqual((c.pits[0]["correcciones"], c.pits[0]["reintentos"]), (1,0))

    def test_espera_y_vuelve_a_medir_antes_de_solicitar(self):
        def estado(estacion):
            if estacion == 1 and self.b.reloj() < .21:
                return "LISTA"
            return "ESPERANDO"
        with (patch.object(self.b, "estado_estacion", estado),
              patch.object(self.b, "leer_tag", wraps=self.b.leer_tag) as leer,
              patch.object(self.b, "intercambiar", wraps=self.b.intercambiar) as cambio):
            pits = self.c.ejecutar(1)
        self.assertGreater(pits[0]["espera_estacion_s"], .1)
        self.assertGreaterEqual(leer.call_args_list[1].args[1], .21)
        self.assertEqual(cambio.call_count, 4)
        self.assertGreater(pits[0]["duracion_s"], 2.2)

    def test_expira_la_espera_o_se_revoca_permiso_sin_solicitar(self):
        for revocar in (False, True):
            with self.subTest(revocar=revocar):
                b = Circuito()
                c = b.carrera()
                def espera(s):
                    b.reloj.paso(s)
                    if revocar:
                        b.habilitado = False
                with (patch.object(c, "esperar", espera),
                      patch.object(b, "estado_estacion", return_value="CAMBIANDO")):
                    with self.assertRaisesRegex(FalloDeCarrera, "permiso|ESPERANDO"):
                        c.ejecutar(1)
                self.assertEqual(b.solicitudes, [])
                self.assertTrue(b.frenado)
                self.assertFalse(c.pits[0]["completo"])
                self.assertLessEqual(c.pits[0]["espera_estacion_s"], 3.000001)

    def test_fuera_de_captura(self):
        self.b.real = Marco(1, 0, -90)
        with patch.object(self.b, "ajustar") as accion, self.assertRaises(FalloDeCarrera):
            self.c.ejecutar(1)
        accion.assert_not_called()

    def test_correccion_lateral_excede_giro_ensenado(self):
        self.b.real = Marco(.08, 0, -90)
        self.c.giro_acople_max_deg = 15.
        with patch.object(self.b, "ajustar") as accion, self.assertRaises(FalloDeCarrera):
            self.c.ejecutar(1)
        accion.assert_not_called()

    def test_respuesta_dudosa_no_se_repite(self):
        for campos in [dict(ok=False), dict(equipo=1), dict(estacion=3),
                       dict(pieza_dejo="C"), dict(instante=0.)]:
            with self.subTest(campos=campos):
                b = Circuito()
                original = b.intercambiar
                with patch.object(b, "intercambiar", lambda *args: replace(original(*args), **campos)):
                    c = b.carrera()
                    with self.assertRaises(FalloDeCarrera):
                        c.ejecutar(1)
                    with self.assertRaises(ValueError):
                        c.ejecutar(1)
                self.assertEqual(b.solicitudes, [1])
                self.assertTrue(b.frenado)

    def test_rechazo_previo_confirmado_se_reintenta_dos_veces(self):
        from roscar.nucleo.tipos import Respuesta
        original = self.b.intercambiar
        intentos = []
        def respuesta(estacion, pose, pieza):
            intentos.append(estacion)
            if len(intentos) <= 2:
                return Respuesta(estacion, self.b.equipo_prueba, self.b.reloj.paso(.1),
                                 False, None, True)
            return original(estacion, pose, pieza)
        with patch.object(self.b, "intercambiar", respuesta):
            self.c.ejecutar(1)
        self.assertEqual(intentos, [1, 1, 1, 2, 3, 4])
        self.assertEqual(self.c.pits[0]["rechazos_previos"], 2)
        self.assertEqual(self.b.estaciones[1].ranura, 1)

    def test_se_agotan_dos_reenvios_sin_consumir_inventario(self):
        from roscar.nucleo.tipos import Respuesta
        def rechazo(estacion, *_):
            return Respuesta(estacion, self.b.equipo_prueba, self.b.reloj.paso(.1),
                             False, None, True)
        with patch.object(self.b, "intercambiar", side_effect=rechazo) as enviar:
            with self.assertRaisesRegex(FalloDeCarrera, "dos reintentos"):
                self.c.ejecutar(1)
        self.assertEqual(enviar.call_count, 3)
        self.assertEqual(self.b.estaciones[1].ranura, 0)

    def test_tope_por_fase_se_registra_sin_abortar(self):
        eventos = []
        c = self.b.carrera(registro=eventos.append, presupuesto_fases_s={"intercambiar": 3., "acoplar": 5.})
        c.ejecutar(1)
        excedidos = [e for e in eventos if e["evento"] == "fase_excedida"]
        self.assertEqual({e["estado_pit"] for e in excedidos}, {"intercambiar"})
        self.assertTrue(all(e["exceso_s"] > 0 for e in excedidos))
        self.assertIn("intercambiar", c.pits[1]["excesos_s"])
        self.assertNotIn("excesos_s", c.pits[0])

    def test_topes_invalidos_o_que_suman_mas_que_el_pit(self):
        for fases in ({"salir": 0}, {"otra": 1.}, {"acoplar": 6., "intercambiar": 6.}):
            with self.assertRaises(ValueError):
                self.b.carrera(presupuesto_fases_s=fases)
        self.b.carrera(presupuesto_fases_s={"acoplar": None, "intercambiar": 4.})
        self.b.carrera(pit_s=6., presupuesto_fases_s={"intercambiar": 6.})

    def test_acople_aborta_si_el_pit_ya_agoto_su_presupuesto(self):
        def lento(orden):
            self.b.reloj.paso(1.)
        with patch.object(self.b, "ajustar", lento), self.assertRaisesRegex(FalloDeCarrera, "durante el acople"):
            self.b.carrera(pit_s=.8).ejecutar(1)

    def test_pit_s_define_el_cumplimiento(self):
        c = self.b.carrera(pit_s=3.)
        c.ejecutar(1)
        self.assertEqual([p["en_10s"] for p in c.pits], [p["duracion_s"] <= 3. for p in c.pits])
        self.assertIn(False, [p["en_10s"] for p in c.pits])

    def test_sin_estado_no_solicita_por_defecto(self):
        with patch.object(self.b, "estado_estacion", return_value=None):
            with self.assertRaisesRegex(FalloDeCarrera, "ESPERANDO"):
                self.c.ejecutar(1)
        self.assertEqual(self.b.solicitudes, [])

    def test_sin_estado_hace_una_solicitud_inicial_sin_autorizar_reenvio(self):
        self.c = self.b.carrera(permitir_sin_estado=True)
        with patch.object(self.b, "estado_estacion", return_value=None):
            self.c.ejecutar(1)
        self.assertEqual(self.b.solicitudes, [1, 2, 3, 4])
        self.assertGreaterEqual(self.c.pits[0]["espera_estacion_s"], .25)
        self.assertIsNone(self.c.pits[0]["estado_al_pedir"])

        from roscar.nucleo.tipos import Respuesta
        b = Circuito()
        with (patch.object(b, "estado_estacion", return_value=None),
              patch.object(b, "intercambiar", side_effect=lambda n, *_: Respuesta(
                  n, b.equipo_prueba, b.reloj.paso(.1), False, None, True)) as enviar):
            with self.assertRaises(FalloDeCarrera):
                b.carrera(permitir_sin_estado=True).ejecutar(1)
        enviar.assert_called_once()

    def test_estado_conocido_ocupado_no_se_convierte_en_permiso(self):
        with patch.object(self.b, "estado_estacion",
                          side_effect=lambda _: "CAMBIANDO" if self.b.reloj() < .2 else None):
            with self.assertRaisesRegex(FalloDeCarrera, "ESPERANDO"):
                self.c.ejecutar(1)
        self.assertEqual(self.b.solicitudes, [])

    def test_solicitud_inhibida_localmente_reintenta_sin_contarla(self):
        from roscar.nucleo.tipos import SolicitudNoEnviada
        original = self.b.intercambiar
        def enviar(*args):
            if enviar_mock.call_count == 1:
                raise SolicitudNoEnviada("estado cambiado al publicar")
            return original(*args)
        with patch.object(self.b, "intercambiar", side_effect=enviar) as enviar_mock:
            self.c.ejecutar(1)
        self.assertEqual(enviar_mock.call_count, 5)
        self.assertEqual(self.c.pits[0]["solicitudes"], 1)
        self.assertEqual(self.c.pits[0]["rechazos_previos"], 0)

    def test_reserva_impide_empezar_un_intercambio_tarde(self):
        b = Circuito()
        c = b.carrera(reserva_s={"1": 8.})
        with patch.object(b, "estado_estacion", return_value="LISTA"):
            with self.assertRaisesRegex(FalloDeCarrera, "presupuesto"):
                c.ejecutar(1)
        self.assertFalse(b.solicitudes)
        self.assertAlmostEqual(c.pits[0]["tiempo_hasta_fallo_s"], 2.)
        self.assertIsNone(c.pits[0]["en_10s"])

    def test_timeout_estacion_no_repite_el_cambio(self):
        with patch.object(self.b, "intercambiar", side_effect=TimeoutError) as solicitud:
            with self.assertRaises(TimeoutError):
                self.c.ejecutar(1)
            solicitud.assert_called_once()

    def test_reset_degradado_sigue_desde_pose_medida_y_registra(self):
        for resultado in (False, None, TimeoutError()):
            with self.subTest(resultado=resultado):
                b = Circuito(1,1)
                b.real = Marco(.03, .01, -90)
                c = b.carrera()
                with (patch.object(b, "reset_confirmado", side_effect=[resultado, True, True, True]),
                      patch.object(b, "iniciar_tramo", wraps=b.iniciar_tramo) as iniciar):
                    c.ejecutar(1)
                self.assertEqual(iniciar.call_args_list[0].args[0].origen, Marco(.03,.01,-90))
                self.assertEqual(b.solicitudes, [1, 2, 3, 4])
                self.assertFalse(c.pits[0]["reset_confirmado"])
                self.assertFalse(c.pits[0]["completo"])
                self.assertTrue(c.pits[0]["detalle_reset"])
                self.assertEqual(c.pits[0]["etapa"], "en marcha sin reset")
                self.assertTrue(c.pits[1]["completo"])

    def test_permiso_al_inicio_y_revocado_en_el_reset(self):
        self.b.habilitado = False
        with self.assertRaises(FalloDeCarrera):
            self.c.ejecutar(1)
        self.assertFalse(self.b.solicitudes)
        b = Circuito()
        def reset(pose):
            b.habilitado = False
            return True
        with patch.object(b, "reset_confirmado", reset), patch.object(b, "iniciar_tramo") as iniciar:
            with self.assertRaises(FalloDeCarrera):
                b.carrera().ejecutar(1)
        iniciar.assert_not_called()

    def test_pit_lento_preserva_inventario_y_duracion(self):
        b = Circuito(1, 1, paso_brazo=.7)
        pits = b.carrera().ejecutar(1)
        self.assertEqual([p["en_10s"] for p in pits], [True, False, False, True])
        self.assertGreater(pits[1]["duracion_s"], 17*.7)
        self.assertEqual(b.solicitudes, [1, 2, 3, 4])

    def test_limite_inclusivo_de_diez_segundos(self):
        for duracion, esperado in [(10., True), (10.001, False)]:
            b = Circuito(1,1)
            c = b.carrera()
            original = b.iniciar_tramo
            def arrancar(tramo):
                original(tramo)
                b.reloj.t = c.pits[-1]["freno"] + duracion
                return b.reloj()
            with patch.object(b, "iniciar_tramo", arrancar):
                self.assertEqual(c.ejecutar(1)[0]["en_10s"], esperado)
