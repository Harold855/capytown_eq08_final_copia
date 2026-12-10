import argparse
import importlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RAIZ = Path(__file__).resolve().parents[1]
TEACH = RAIZ / "experimentos" / "teach_replay_20261207"


def preparar():
    """Copia a una carpeta temporal los archivos del equipo y los nuevos con los nombres que llevan en la Jetson."""
    tmp = Path(tempfile.mkdtemp())
    shutil.copy(TEACH / "evidencia_20261207" / "pick_place_simple_con_apertura.py", tmp / "pick_place_simple.py")
    shutil.copy(TEACH / "estacion_brazo.py", tmp / "estacion_brazo.py")
    shutil.copy(RAIZ / "estacion" / "brazo_doble" / "ciclo_doble.py", tmp / "ciclo_doble.py")
    shutil.copy(RAIZ / "estacion" / "brazo_doble" / "estacion_brazo_doble.py", tmp / "estacion_brazo_doble.py")
    datos = json.loads((TEACH / "pick_place_poses_FINAL.json").read_text(encoding="utf-8"))
    datos["poses"]["sobre_salida"] = {"angulos": [60.0, -40.0, 0.0, -20.0, 0.0, -20.0], "coords": None}
    datos["poses"]["salida"] = {"angulos": [60.0, -55.0, 0.0, -20.0, 0.0, -20.0], "coords": None}
    (tmp / "pick_place_poses.json").write_text(json.dumps(datos), encoding="utf-8")
    for m in ("pick_place_simple", "estacion_brazo", "ciclo_doble", "estacion_brazo_doble"):
        sys.modules.pop(m, None)
    sys.path.insert(0, str(tmp))
    return tmp, datos


class McSimulado:
    """pymycobot mínimo con un mundo de cubos: origen, cuna y depósito."""

    def __init__(self, datos, origen=True, cuna=True):
        self.P = {k: tuple(v["angulos"]) for k, v in datos["poses"].items()}
        self.a = self.P["reposo"]
        self.lugares = {self.P["agarre"]: "origen", self.P["deposito"]: "cuna", self.P["salida"]: "deposito"}
        self.mundo = {"origen": origen, "cuna": cuna, "deposito": False}
        self.sostiene, self.cerrada, self.caidos, self.orden = False, False, 0, []

    def get_angles(self):
        return list(self.a)

    def send_angles(self, a, v):
        self.a = tuple(float(x) for x in a)

    def is_moving(self):
        return 0

    def stop(self):
        pass

    def is_gripper_moving(self):
        return 0

    def set_gripper_value(self, v, s):
        lugar = self.lugares.get(self.a)
        cerrando = v <= 50
        if cerrando and not self.cerrada:
            if lugar and self.mundo[lugar] and not self.sostiene:
                self.mundo[lugar], self.sostiene = False, True
                self.orden.append(f"toma:{lugar}")
        elif not cerrando and self.cerrada and self.sostiene:
            if lugar and not self.mundo[lugar]:
                self.mundo[lugar], self.sostiene = True, False
                self.orden.append(f"deja:{lugar}")
            else:
                self.caidos += 1
                self.sostiene = False
        self.cerrada = cerrando

    def get_gripper_value(self):
        if not self.cerrada:
            return 100
        return 19 if self.sostiene else 6


class CunaADeposito(unittest.TestCase):
    def setUp(self):
        self.tmp, self.datos = preparar()
        self.datos["pinza"].update(vacia=6.0, con_pieza=19.0, tol=6.5)
        import pick_place_simple as pp
        import ciclo_doble as cd
        self.pp, self.cd = pp, cd
        self.dormir = mock.patch("time.sleep", lambda s: None)
        self.dormir.start()

    def tearDown(self):
        self.dormir.stop()
        sys.path.remove(str(self.tmp))
        shutil.rmtree(self.tmp, ignore_errors=True)

    def brazo(self, **kw):
        mc = McSimulado(self.datos, **kw)
        return self.pp.Brazo(mc, 30, 50), mc

    def test_cuna_con_cubo_va_al_deposito(self):
        b, mc = self.brazo(origen=False, cuna=True)
        ok, motivo, hubo = self.cd.cuna_a_deposito(b, self.datos, 30, 15, 0.1)
        self.assertEqual((ok, hubo), (True, True), motivo)
        self.assertEqual(mc.mundo, {"origen": False, "cuna": False, "deposito": True})
        self.assertEqual(mc.caidos, 0)
        self.assertEqual(mc.orden, ["toma:cuna", "deja:deposito"])
        self.assertEqual(mc.a, mc.P["sobre_origen"])  # termina esperando sobre el origen

    def test_demostracion_origen_cuna_home_cuna_deposito_home(self):
        b, mc = self.brazo(origen=True, cuna=False)
        ns = argparse.Namespace(j6_fijo=False, t_suelta=0.1, lineal=False, sin_reposo=True, vel=30, vel_fino=15)
        ok, motivo = self.cd.origen_a_cuna_y_a_deposito(b, self.datos, ns, 30, 15, 0.1)
        self.assertTrue(ok, motivo)
        self.assertEqual(mc.orden, ["toma:origen", "deja:cuna", "toma:cuna", "deja:deposito"])
        self.assertEqual(mc.mundo, {"origen": False, "cuna": False, "deposito": True})
        self.assertEqual(mc.caidos, 0)
        self.assertEqual(mc.a, mc.P["reposo"])  # termina en home

    def test_cuna_vacia_se_salta_sin_error(self):
        b, mc = self.brazo(cuna=False)
        ok, motivo, hubo = self.cd.cuna_a_deposito(b, self.datos, 30, 15, 0.1, "saltar", imprimir=lambda *a: None)
        self.assertEqual((ok, hubo), (True, False))
        self.assertEqual(mc.orden, [])

    def test_cuna_vacia_con_error(self):
        b, mc = self.brazo(cuna=False)
        ok, motivo, hubo = self.cd.cuna_a_deposito(b, self.datos, 30, 15, 0.1, "error")
        self.assertFalse(ok)
        self.assertEqual(motivo, "pinza sin cubo en la cuna")

    def test_sin_las_poses_nuevas_no_mueve_nada(self):
        b, mc = self.brazo()
        del self.datos["poses"]["salida"]
        ok, motivo, _ = self.cd.cuna_a_deposito(b, self.datos, 30, 15, 0.1)
        self.assertFalse(ok)
        self.assertIn("salida", motivo)
        self.assertEqual(mc.orden, [])

    def test_estacion_doble_cuenta_los_cambios(self):
        import estacion_brazo_doble as ebd
        mc = McSimulado(self.datos, origen=True, cuna=False)
        b = self.pp.Brazo(mc, 30, 50)
        a = argparse.Namespace(estacion=1, broker="127.0.0.1", puerto=1883, vel=30, vel_fino=15, vel_pinza=50,
                               t_suelta=0.1, t_salida=0.0, pieza_dejo="A", tol_pos=0.04, tol_ang=6.0, sin_brazo=True)
        extra = argparse.Namespace(doble_desde=2, cuna_vacia="saltar")
        e = ebd.EstacionDoble(a, b, self.datos, extra)
        # 1er cambio (primera vuelta de E1): solo origen -> cuna
        ok, motivo = e.transferir()
        self.assertTrue(ok, motivo)
        self.assertEqual(mc.orden, ["toma:origen", "deja:cuna"])
        # 2do cambio: el carro llegó con el cubo en la cuna: primero cuna -> depósito, luego origen -> cuna
        mc.mundo["origen"] = True
        mc.orden.clear()
        ok, motivo = e.transferir()
        self.assertTrue(ok, motivo)
        self.assertEqual(mc.orden, ["toma:cuna", "deja:deposito", "toma:origen", "deja:cuna"])
        self.assertEqual(mc.caidos, 0)
        self.assertEqual(mc.mundo, {"origen": False, "cuna": True, "deposito": True})

    def test_si_falla_el_segundo_no_se_repite_el_primero(self):
        import estacion_brazo_doble as ebd
        mc = McSimulado(self.datos, origen=False, cuna=True)  # falta el cubo del origen
        b = self.pp.Brazo(mc, 30, 50)
        a = argparse.Namespace(estacion=1, broker="127.0.0.1", puerto=1883, vel=30, vel_fino=15, vel_pinza=50,
                               t_suelta=0.1, t_salida=0.0, pieza_dejo="A", tol_pos=0.04, tol_ang=6.0, sin_brazo=True)
        e = ebd.EstacionDoble(a, b, self.datos, argparse.Namespace(doble_desde=1, cuna_vacia="saltar"))
        ok, motivo = e.transferir()
        self.assertFalse(ok)
        self.assertEqual(mc.orden, ["toma:cuna", "deja:deposito"])
        mc.mundo["origen"] = True  # reponen el cubo y el carro reintenta
        mc.orden.clear()
        ok, motivo = e.transferir()
        self.assertTrue(ok, motivo)
        self.assertEqual(mc.orden, ["toma:origen", "deja:cuna"])  # la cuna ya está vacía: no repite el depósito


if __name__ == "__main__":
    unittest.main()
