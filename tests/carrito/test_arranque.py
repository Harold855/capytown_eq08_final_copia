"""Arranque repetible: las órdenes que arma son válidas para cada nodo, el modo robot exige el mando explícito y el lanzador falla rápido y
detiene la misión primero. Se prueba sin ROS: los nodos con el `rclpy` sustituto y los procesos con intérpretes de Python reales."""
import contextlib
import importlib
import io
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / 'scripts' / 'roscar_v01'))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ros_falso as rf
from ros_falso import Node

from carrito import arranque as ar

SIM = str(RAIZ / 'carrito' / 'config' / 'marcos_sim.yaml')
NODOS = {}


def setUpModule():
    rf.instalar()
    for nombre in ('estacion_falsa', 'camara_apriltag_node', 'nodo_reset_pose', 'tag_emulado'):
        NODOS[nombre] = importlib.import_module(f'carrito.nodos.{nombre}')
    NODOS['adaptador'] = importlib.import_module('carrito.granprix_carrito.adaptador_ros')


def tearDownModule():
    rf.desinstalar(*(f'carrito.nodos.{n}' for n in ('estacion_falsa', 'camara_apriltag_node', 'nodo_reset_pose', 'tag_emulado')),
                   'carrito.granprix_carrito.adaptador_ros')


def valor(texto):
    if texto in ('true', 'false'):
        return texto == 'true'
    for tipo in (int, float):
        try:
            return tipo(texto)
        except ValueError:
            pass
    return texto


def parametros(proceso):
    c = proceso.cmd
    resto = list(c[c.index('--ros-args') + 1:]) if '--ros-args' in c else []
    assert resto[::2] == ['-p'] * (len(resto) // 2), resto
    return {k: valor(v) for k, v in (x.split(':=', 1) for x in resto[1::2])}


def por_nombre(lista):
    return {p.nombre: p for p in lista}


ROBOT = dict(cmd_topic='/mux/entrada_equipo', camara_yaml='cam.yaml', tamano_mm=60.0)


class TestOrdenes(unittest.TestCase):
    def test_pc_arma_tag_emulado_estacion_falsa_reset_y_mision_en_ese_orden(self):
        lista = ar.procesos('pc', carpeta='/tmp/x')
        self.assertEqual([p.nombre for p in lista], ['estacion_falsa', 'tag_emulado', 'reset', 'mision'])
        m = parametros(por_nombre(lista)['mision'])
        self.assertEqual((m['perfil'], m['marcos_yaml'], m['resultados_dir']), ('simulado', SIM, '/tmp/x/resultados'))
        self.assertNotIn('cmd_topic', m)                                       # el simulador del docente escucha en /cmd_vel (valor por defecto)
        self.assertEqual(parametros(por_nombre(lista)['estacion_falsa'])['autoiniciar_s'], 20.0)
        self.assertEqual(parametros(por_nombre(lista)['tag_emulado']), {'marcos_yaml': SIM, 'publicar_dock': False})

    def test_robot_arma_camara_sin_tag_id_reset_y_mision_con_el_mando_explicito(self):
        lista = ar.procesos('robot', carpeta='/tmp/x', **ROBOT)
        self.assertEqual([p.nombre for p in lista], ['camara', 'reset', 'mision'])
        cam = parametros(por_nombre(lista)['camara'])
        self.assertNotIn('tag_id', cam)                                        # sigue a /pit/dock: mide las 4 estaciones
        self.assertEqual((cam['camara_yaml'], cam['tamano_mm']), ('cam.yaml', 60.0))
        m = parametros(por_nombre(lista)['mision'])
        self.assertEqual((m['perfil'], m['cmd_topic']), ('fisico', '/mux/entrada_equipo'))
        self.assertTrue(m['marcos_yaml'].endswith('marcos.yaml') and 'sim' not in m['marcos_yaml'])
        self.assertEqual(lista[-1].nombre, 'mision')

    def test_robot_con_estacion_falsa_no_da_el_turno_por_si_sola(self):
        lista = ar.procesos('robot', carpeta='/tmp/x', con_estacion_falsa=True, **ROBOT)
        self.assertEqual(lista[0].nombre, 'estacion_falsa')
        self.assertLess(parametros(lista[0])['autoiniciar_s'], 0)
        self.assertEqual(parametros(ar.procesos('robot', carpeta='/tmp/x', con_estacion_falsa=True, autoiniciar_s=5.0, **ROBOT)[0])['autoiniciar_s'], 5.0)

    def test_robot_falla_si_falta_el_mando_la_camara_o_el_tamano(self):
        for quita in ('cmd_topic', 'camara_yaml', 'tamano_mm'):
            kw = {k: v for k, v in ROBOT.items() if k != quita}
            with self.assertRaises(ValueError, msg=quita):
                ar.procesos('robot', carpeta='/tmp/x', **kw)
        with self.assertRaises(ValueError):
            ar.procesos('robot', carpeta='/tmp/x', **{**ROBOT, 'cmd_topic': 'sin_barra'})
        with self.assertRaises(ValueError):
            ar.procesos('robot', carpeta='/tmp/x', **{**ROBOT, 'tamano_mm': 0.0})
        with self.assertRaises(ValueError):
            ar.procesos('laboratorio', carpeta='/tmp/x')

    def test_pc_acepta_un_mando_distinto_y_una_mision_propia(self):
        m = parametros(por_nombre(ar.procesos('pc', carpeta='/tmp/x', cmd_topic='/sim/cmd', mision_yaml='m.yaml'))['mision'])
        self.assertEqual((m['cmd_topic'], m['mision_yaml']), ('/sim/cmd', 'm.yaml'))

    def test_los_modos_de_falla_de_la_estacion_falsa_pasan_tal_cual(self):
        f = parametros(ar.procesos('pc', carpeta='/tmp/x', modo_estacion='falla_manipulacion', estacion_modo=2, t_cambio_s=4.0)[0])
        self.assertEqual((f['modo'], f['estacion_modo'], f['t_cambio_s']), ('falla_manipulacion', 2, 4.0))

    def test_cada_parametro_existe_en_su_nodo(self):
        propios = {'estacion_falsa': NODOS['estacion_falsa'].PARAMETROS, 'camara': NODOS['camara_apriltag_node'].PARAMETROS,
                   'reset': NODOS['nodo_reset_pose'].PARAMETROS, 'tag_emulado': NODOS['tag_emulado'].PARAMETROS,
                   'mision': NODOS['adaptador'].PARAMETROS}
        casos = (ar.procesos('pc', carpeta='/tmp/x', mision_yaml='m.yaml'), ar.procesos('robot', carpeta='/tmp/x', con_estacion_falsa=True,
                                                                                       mision_yaml='m.yaml', **ROBOT))
        for lista in casos:
            for p in lista:
                desconocidos = set(parametros(p)) - set(propios[p.nombre])
                self.assertEqual(desconocidos, set(), msg=p.nombre)
                self.assertTrue(Path(p.cmd[1]).is_file(), msg=p.cmd[1])

    def test_los_parametros_de_pc_hacen_arrancar_los_nodos_reales_con_el_rclpy_sustituto(self):
        self.addCleanup(lambda: setattr(Node, 'sobrescribe', {}))
        with tempfile.TemporaryDirectory() as d:
            lista = por_nombre(ar.procesos('pc', carpeta=d))
            publicados = {}
            for nombre, modulo in (('mision', 'adaptador'), ('estacion_falsa', 'estacion_falsa'), ('tag_emulado', 'tag_emulado')):
                Node.sobrescribe = parametros(lista[nombre])
                with mock.patch('time.monotonic', lambda: 1000.0):
                    nodo = NODOS[modulo]._clase_nodo()()
                publicados[nombre] = {t for _, t, _ in nodo.pubs}
        self.assertIn('/cmd_vel', publicados['mision'])                          # perfil simulado: el del simulador del docente
        self.assertIn('/tag/pose', publicados['tag_emulado'])
        self.assertIn('/granprix/turno', publicados['estacion_falsa'])

    def test_los_parametros_de_robot_sin_marcos_medidos_no_arrancan_la_mision(self):
        lista = por_nombre(ar.procesos('robot', carpeta='/tmp/x', **ROBOT))
        Node.sobrescribe = parametros(lista['mision'])
        self.addCleanup(lambda: setattr(Node, 'sobrescribe', {}))
        with self.assertRaisesRegex(ValueError, 'falta medir'):
            NODOS['adaptador']._clase_nodo()()


class TestEntorno(unittest.TestCase):
    def test_siempre_el_mismo_dominio_y_solo_local(self):
        e = ar.entorno({'ROS_DOMAIN_ID': '3', 'ROS_LOCALHOST_ONLY': '0', 'OTRA': 'x'})
        self.assertEqual((e['ROS_DOMAIN_ID'], e['ROS_LOCALHOST_ONLY'], e['OTRA']), ('8', '1', 'x'))


def dormir(codigo='', extra=''):
    return f'import sys, time\n{extra}\n{codigo}\ntime.sleep(60)'


MARCADOR = ('import signal, sys, time\n'
            'def h(*a):\n    open(sys.argv[1], "w").write(str(time.monotonic()))\n    sys.exit(0)\n'
            'signal.signal(signal.SIGINT, h)\ntime.sleep(60)\n')


class TestEjecucion(unittest.TestCase):
    def proc(self, nombre, guion, *args):
        return ar.Proceso(nombre, (sys.executable, '-c', guion, *args))

    def test_si_un_nodo_muere_al_arrancar_se_detiene_todo_y_se_muestra_su_registro(self):
        salida = []
        with tempfile.TemporaryDirectory() as d:
            lista = [self.proc('largo', dormir()), self.proc('malo', 'import sys; print("boom: falta marcos_yaml"); sys.exit(3)')]
            t0 = time.monotonic()
            rc = ar.ejecutar(lista, Path(d), espera_s=5.0, sondeo_s=0.05, esperas=(1.0, 0.5, 0.5), salida=salida.append)
            self.assertEqual(rc, 1)
            self.assertLess(time.monotonic() - t0, 8.0)
            texto = '\n'.join(salida)
            self.assertIn('FALLA: malo terminó al arrancar con código 3', texto)
            self.assertIn('boom: falta marcos_yaml', texto)
            self.assertTrue((Path(d) / 'logs' / 'largo.log').exists())
        self.assertEqual(salida[-1], 'todo detenido')

    def test_al_parar_se_detiene_primero_la_mision_con_sigint(self):
        with tempfile.TemporaryDirectory() as d:
            marcas = {n: os.path.join(d, f'{n}.t') for n in ('estacion', 'camara', 'mision')}
            lista = [self.proc(n, MARCADOR, marcas[n]) for n in ('estacion', 'camara', 'mision')]
            parar = threading.Event()
            threading.Timer(1.0, parar.set).start()
            rc = ar.ejecutar(lista, Path(d), espera_s=0.1, sondeo_s=0.05, esperas=(3.0, 1.0, 1.0), parar=parar, salida=lambda *_: None)
            self.assertEqual(rc, 0)
            t = {n: float(Path(ruta).read_text()) for n, ruta in marcas.items()}      # todos recibieron SIGINT (no SIGTERM)
            self.assertLessEqual(t['mision'], t['camara'])
            self.assertLessEqual(t['camara'], t['estacion'])

    def test_un_nodo_que_ignora_las_senales_termina_con_sigkill(self):
        guion = 'import signal, time\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(60)'
        with tempfile.TemporaryDirectory() as d:
            parar = threading.Event()
            threading.Timer(1.0, parar.set).start()
            t0 = time.monotonic()
            ar.ejecutar([self.proc('tozudo', guion)], Path(d), espera_s=0.1, sondeo_s=0.05, esperas=(0.3, 0.3, 2.0), parar=parar,
                        salida=lambda *_: None)
            self.assertLess(time.monotonic() - t0, 6.0)

    def test_un_nodo_que_cae_en_marcha_se_informa_como_tal(self):
        salida = []
        with tempfile.TemporaryDirectory() as d:
            rc = ar.ejecutar([self.proc('cae', 'import time, sys; time.sleep(0.6); sys.exit(4)'), self.proc('largo', dormir())], Path(d),
                             espera_s=0.2, sondeo_s=0.05, esperas=(1.0, 0.5, 0.5), salida=salida.append)
        self.assertEqual(rc, 1)
        self.assertIn('FALLA: cae terminó en marcha con código 4', '\n'.join(salida))


class TestLineaDeOrdenes(unittest.TestCase):
    def correr(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = ar.main(list(argv))
        return rc, out.getvalue()

    def test_dry_run_muestra_el_entorno_y_las_ordenes_sin_lanzar_nada(self):
        with mock.patch.object(ar, 'ejecutar') as ej:
            rc, texto = self.correr('pc', '--dry-run', '--carpeta', '/tmp/x')
        ej.assert_not_called()
        self.assertEqual(rc, 0)
        for esperado in ('ROS_DOMAIN_ID=8', 'ROS_LOCALHOST_ONLY=1', 'tag_emulado.py', 'perfil:=simulado', 'estacion_falsa.py'):
            self.assertIn(esperado, texto)

    def test_robot_sin_mando_explicito_ni_se_intenta(self):
        with mock.patch.object(ar, 'ejecutar') as ej, contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as c:
                ar.main(['robot', '--dry-run', '--camara-yaml', 'c.yaml', '--tamano-mm', '60'])
        self.assertEqual(c.exception.code, 2)
        self.assertIn('cmd_topic', err.getvalue())
        ej.assert_not_called()

    def test_archivos_inexistentes_se_avisan_antes_de_lanzar(self):
        with mock.patch.object(ar, 'ejecutar') as ej, contextlib.redirect_stderr(io.StringIO()) as err, contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit):
                ar.main(['pc', '--mision-yaml', '/no/existe.yaml'])
        self.assertIn('no existe', err.getvalue())
        ej.assert_not_called()

    def test_lanza_con_el_entorno_fijo(self):
        with mock.patch.object(ar, 'ejecutar', return_value=0) as ej:
            rc, _ = self.correr('pc', '--carpeta', '/tmp/x')
        self.assertEqual(rc, 0)
        lista, carpeta = ej.call_args.args
        self.assertEqual([p.nombre for p in lista], ['estacion_falsa', 'tag_emulado', 'reset', 'mision'])
        self.assertEqual(str(carpeta), '/tmp/x')


if __name__ == '__main__':
    unittest.main()
