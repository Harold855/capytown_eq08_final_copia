import unittest
from banco.calibrar import estimar
from banco.tanda import Reloj
from roscar.nucleo.movimiento import Ejecutor, Limites, Sintonizacion
from roscar.nucleo.navegacion import Escalas, Marco, Tramo
from roscar.nucleo.plantilla import Estado, Plantilla


class MovimientoTest(unittest.TestCase):
    def setUp(self):
        self.reloj = Reloj()
        self.ordenes = []
        self.permiso = True
        self.motor = self.crear("/mux/equipo", "/mux/equipo")

    def crear(self, topico, aprobado):
        return Ejecutor(lambda t,v,w: self.ordenes.append((v,w)), lambda: self.permiso,
                        Sintonizacion(.1, 1., .05), topico, aprobado, self.reloj, self.reloj.paso)

    def test_mux(self):
        for ruta, aprobada in [(None,None),("/cmd_vel","/cmd_vel"),("/x","/y"),("x","x")]:
            with self.assertRaises(ValueError):
                self.crear(ruta, aprobada)

    def test_limites_rechazan_sintonizacion_y_mandos_excesivos(self):
        publicar = lambda t, v, w: self.ordenes.append((v, w))
        with self.assertRaises(ValueError):
            Ejecutor(publicar, lambda: True, Sintonizacion(.4, 1., .05), "/mux/equipo", "/mux/equipo",
                     limites=Limites(.3, 1.))
        motor = Ejecutor(publicar, lambda: True, Sintonizacion(.1, 1., .05), "/mux/equipo", "/mux/equipo",
                         self.reloj, self.reloj.paso, limites=Limites(.3, 1.))
        list(motor.pulsos(0, .1))
        self.assertTrue(self.ordenes)
        self.ordenes.clear()
        for lineal, angular in ((.31, 0.), (0., -1.2)):
            with self.assertRaises(ValueError):
                motor._enviar(lineal, angular)
        self.assertEqual(self.ordenes, [])
        for malo in ((0, 1), (.3, 0), (float("nan"), 1)):
            with self.assertRaises(ValueError):
                Limites(*malo)

    def test_revocar_permiso_emite_cero(self):
        it = self.motor.pulsos(-90, 1.)
        next(it)
        self.permiso = False
        with self.assertRaises(RuntimeError):
            next(it)
        self.assertEqual(self.ordenes, [(0.,-1.)] + [(0.,0.)] * 3)

    def test_tiempo_giro_recta(self):
        list(self.motor.pulsos(90, -.1, -90))
        from math import pi
        self.assertAlmostEqual(self.motor.ultimo_freno, pi + 1)
        self.assertAlmostEqual(self.reloj(), pi + 1.1)
        self.assertIn((-.1,0.), self.ordenes)
        self.assertEqual(self.ordenes[-1], (0.,0.))

    def test_plantilla_separa_arranque_confirmado_de_fin_de_sector(self):
        from unittest.mock import Mock
        io = Mock()
        io.primer_movimiento_desde.side_effect = lambda t: self.reloj() if self.reloj() > t else None
        io.confirmado_quieto.side_effect = lambda desde: desde + .02
        p = Plantilla(io, self.motor)
        t = p.iniciar_tramo(Tramo(Marco(0,0,0), 0, .1))
        self.assertAlmostEqual(t, .05)
        self.assertAlmostEqual(p.esperar_llegada_y_frenar(2), 1.02)
        self.assertEqual(self.ordenes[-1], (0.,0.))

    def test_parada_repite_si_se_pierde_el_primer_envio(self):
        intentos = []
        def publicar(topico, v, w):
            intentos.append((self.reloj(), topico, v, w))
            if len(intentos) == 1:
                raise OSError("envío perdido")
        self.motor.publicar = publicar
        self.motor.detener()
        self.assertEqual(intentos, [(t, "/mux/equipo", 0., 0.) for t in (0., .05, .1)])
        self.assertEqual(self.motor.ultimo_freno, .05)

    def test_parada_reporta_fallo_si_ningun_cero_sale(self):
        from unittest.mock import Mock
        self.motor.publicar = Mock(side_effect=OSError("publicador desconectado"))
        with self.assertRaisesRegex(RuntimeError, "todos los envíos"):
            self.motor.detener()
        self.assertEqual(self.motor.publicar.call_count, 3)

    def test_autorizacion_explicita(self):
        self.assertTrue(Estado(True,True,True,True).habilitado())
        for n in range(4):
            for ausente in (False,None):
                p = [True]*4
                p[n] = ausente
                self.assertFalse(Estado(*p).habilitado())

    def test_plantilla_vuelve_a_comprobar_estacion_al_enviar(self):
        from unittest.mock import Mock
        from app_equipo.geometria import PoseDock
        from roscar.nucleo.tipos import FalloDeCarrera
        io = Mock()
        io.estado.return_value = Estado(True, True, True, True)
        io.estado_estacion.return_value = "CAMBIANDO"
        plantilla = Plantilla(io, self.motor)
        with self.assertRaises(FalloDeCarrera):
            plantilla.intercambiar(2, PoseDock(0, 0, 0), "A")
        io.cambio_en_turno.assert_not_called()

    def test_ema_limita_paso_y_omite_giro_nulo(self):
        e = Escalas(1,1,.5,.05)
        origen = Marco(0,0,0)
        t = e.hacia(origen, Marco(1,0,0))
        nuevo = e.observar(t, Marco(1.5,0,10))
        self.assertAlmostEqual(nuevo.cd, 1.05)
        self.assertEqual(nuevo.ca, 1)
        self.assertAlmostEqual(nuevo.hacia(origen, Marco(1,0,0)).distancia_m, 1/1.05)

    def test_csv_filtra_robot_y_sesion(self):
        def fila(robot,sesion,tipo,comando,medido):
            return dict(robot=robot,sesion=sesion,tipo=tipo,comandado=comando,medido=medido)
        filas = [fila("1","a","recta_m",1,.98),fila("1","a","giro_deg",-90,-91),
                 fila("4","a","recta_m",1,2),fila("1","b","giro_deg",90,2)]
        datos = estimar(filas, "a")
        self.assertEqual(datos["cd"]["mediana"], .98)
        self.assertAlmostEqual(datos["ca"]["mediana"], 91/90)
        self.assertEqual(datos["ca"]["n"], 1)
        with self.assertRaises(ValueError):
            estimar(filas,"b")
        with self.assertRaises(ValueError):
            estimar(filas + [fila("1","a","recta_m",0,0)],"a")
