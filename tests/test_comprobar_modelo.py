"""Comprobación del modelo MoveIt frente al firmware con un modelo y un brazo simulados."""
import io
import json
from contextlib import redirect_stdout
from math import cos, degrees, radians, sin
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app_equipo.geometria import Punto
from jetcobot import comprobar_modelo as cm
from jetcobot.moveit import cuaternion

INCL = (-180., 0.)


def modelo(q):
    """Cinemática simulada: posición circular y yaw = q1; con la convención del planificador."""
    x, y, z = .15 * cos(q[0]) + .05 * cos(q[0] + q[1]), .15 * sin(q[0]) + .05 * sin(q[0] + q[1]), .2 + .05 * sin(q[2])
    return (x, y, z), cuaternion(Punto(x, y, z, degrees(q[0]), *INCL), INCL)


def firmware(angulos_deg, offset_mm=(0, 0, 0), signo_yaw=1., tilt=INCL):
    """Lo que informaría el firmware: coincide con el modelo salvo el error inyectado."""
    q = [radians(a) for a in angulos_deg]
    (x, y, z), _ = modelo(q)
    return [x * 1000 + offset_mm[0], y * 1000 + offset_mm[1], z * 1000 + offset_mm[2], tilt[0], tilt[1], signo_yaw * angulos_deg[0]]


def fk(q):
    return modelo(q)


def poses(n=10):
    return [[20 * k - 90 + 5 * (k % 3), 25 * (k % 4) - 40, 30 * ((k * 7) % 5) - 60, 10 * k - 50, 15 * (k % 3), 20 * k - 100]
            for k in range(n)]


def lectura(angulos, **kw):
    return lambda: (angulos, firmware(angulos, **kw))


class ComparacionTest(unittest.TestCase):
    def muestras(self, **kw):
        return [cm.muestra(a, firmware(a, **kw), fk, INCL) for a in poses()]

    def test_angulo_entre_cuaterniones(self):
        self.assertAlmostEqual(cm.angulo_entre((0, 0, 0, 1), (0, 0, 0, 1)), 0.)
        self.assertAlmostEqual(cm.angulo_entre((0, 0, 0, 1), (0, 0, sin(radians(45)), cos(radians(45)))), 90.)
        self.assertAlmostEqual(cm.angulo_entre((0, 0, 0, 1), (0, 0, 0, -1)), 0.)   # q y −q son la misma rotación

    def test_modelo_coherente_pasa(self):
        r = cm.evaluar(self.muestras(), 2., 2.)
        self.assertTrue(r["ok"], r["avisos"])
        self.assertLess(r["pos_max_mm"], 1e-6)
        self.assertLess(r["ang_max_deg"], 1e-4)

    def test_desfase_constante_se_diagnostica_como_tcp_o_base(self):
        r = cm.evaluar(self.muestras(offset_mm=(0, 0, 12)), 2., 2.)
        self.assertFalse(r["ok"])
        self.assertAlmostEqual(r["desfase_mm"][2], -12., places=3)
        self.assertTrue(any("casi constante" in a and "TCP" in a for a in r["avisos"]), r["avisos"])

    def test_convencion_de_angulos_distinta_se_diagnostica(self):
        r = cm.evaluar(self.muestras(signo_yaw=-1.), 2., 2.)
        self.assertFalse(r["ok"])
        self.assertGreater(r["ang_max_deg"], 10.)
        self.assertTrue(any("convención" in a for a in r["avisos"]), r["avisos"])

    def test_error_variable_se_diagnostica_como_modelo(self):
        ms = self.muestras()
        for i, m in enumerate(ms):
            m["delta_mm"] = [(-1) ** i * 9, 0., 0.]
            m["error_pos_mm"] = 9.
        r = cm.evaluar(ms, 2., 2.)
        self.assertTrue(any("varía" in a for a in r["avisos"]))

    def test_pocas_poses_o_articulaciones_quietas_no_validan(self):
        ms = self.muestras()
        r = cm.evaluar(ms[:5], 2., 2.)
        self.assertFalse(r["ok"])
        self.assertTrue(any("al menos 8" in a for a in r["avisos"]))
        quietas = [cm.muestra([a[0], 0, 0, 0, 0, 0], firmware([a[0], 0, 0, 0, 0, 0]), fk, INCL) for a in poses()]
        r = cm.evaluar(quietas, 2., 2.)
        self.assertFalse(r["ok"])
        self.assertTrue(any("casi no se movieron" in a for a in r["avisos"]))
        with self.assertRaises(ValueError):
            cm.evaluar([], 2., 2.)


class CapturaTest(unittest.TestCase):
    def test_captura_n_poses_y_rechaza_lecturas_dudosas(self):
        lista = poses(4)
        indice = {"i": 0}
        lecturas = iter([
            (None, None), (None, None),                                   # sin lectura
            (lista[0], firmware(lista[0])), ([lista[0][0] + 5] + lista[0][1:], firmware(lista[0])),   # se movió
            (lista[1], firmware(lista[1])), (lista[1], firmware(lista[1])),
            (lista[2], firmware(lista[2])), (lista[2], firmware(lista[2]))])
        mensajes = []
        ms = cm.capturar(lambda: next(lecturas), lambda _: "", fk, INCL, 2, mensajes.append)
        self.assertEqual(len(ms), 2)
        self.assertTrue(any("no se pudieron leer" in m for m in mensajes))
        self.assertTrue(any("se movió" in m for m in mensajes))

    def test_q_termina_y_un_fallo_de_moveit_no_guarda(self):
        def mala(q):
            raise ValueError("sin IK")
        respuestas = iter(["", "q"])
        mensajes = []
        ms = cm.capturar(lambda: (poses(1)[0], firmware(poses(1)[0])), lambda _: next(respuestas), mala, INCL, 5, mensajes.append)
        self.assertEqual(ms, [])
        self.assertTrue(any("sin IK" in m for m in mensajes))


class CompuertaTest(unittest.TestCase):
    def test_el_informe_vale_solo_con_las_mismas_configuraciones(self):
        with TemporaryDirectory() as d:
            d = Path(d)
            (d / "m.json").write_text('{"a": 1}')
            (d / "j.json").write_text('{"b": 2}')
            inf = d / "modelo.json"
            self.assertFalse(cm.modelo_valido(inf, d / "m.json", d / "j.json")[0])
            inf.write_text(json.dumps({"ok": True, "huella": cm.huella(d / "m.json", d / "j.json")}))
            self.assertEqual(cm.modelo_valido(inf, d / "m.json", d / "j.json"), (True, ""))
            (d / "m.json").write_text('{"a": 2}')
            ok, motivo = cm.modelo_valido(inf, d / "m.json", d / "j.json")
            self.assertFalse(ok)
            self.assertIn("cambiaron", motivo)
            inf.write_text(json.dumps({"ok": False, "huella": cm.huella(d / "m.json", d / "j.json")}))
            self.assertIn("no pasó", cm.modelo_valido(inf, d / "m.json", d / "j.json")[1])


if __name__ == "__main__":
    unittest.main()
