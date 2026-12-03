"""Signos de dx, dy y dθ y recuento de los 16 pits / 24 manipulaciones en el banco (sin hardware).

Convención que fija el código y que hay que CONFIRMAR con quien mide el ROSCar (C) antes de la tanda:
  PoseDock(dx, dy, dth) = pose del carro respecto al origen ideal del dock, en el marco del dock; dth positivo es
  antihorario. La cuna en el marco de la base es T_B_D · T_D_R(dx, dy, dth) · T_R_C. Si C mide con otros signos, la
  corrección va en el adaptador de la lectura, no en estos tests."""
from math import cos, radians, sin
import unittest

from app_equipo.geometria import PoseDock, Punto, angulo
from banco.tanda import Circuito, mesa_ficticia
from dataclasses import replace


def T(x, y, grados):
    c, s = cos(radians(grados)), sin(radians(grados))
    return [[c, -s, x], [s, c, y], [0, 0, 1]]


def por(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def cuna_independiente(dock, cuna, pose):
    """Composición explícita con matrices 3x3, distinta de la implementación con rotar()."""
    m = por(por(T(dock.x, dock.y, dock.yaw), T(pose.dx, pose.dy, pose.dth)), T(cuna.x, cuna.y, cuna.yaw))
    from math import atan2, degrees
    return m[0][2], m[1][2], degrees(atan2(m[1][0], m[0][0]))


def mesa(yaw_dock, cuna=(0.10, 0.02, 0.0)):
    base = mesa_ficticia()
    return replace(base, dock_en_base=Punto(.4, .2, -.1, yaw_dock), cuna_en_carro=Punto(*cuna[:2], -.04, cuna[2]))


class SignosTest(unittest.TestCase):
    def test_coincide_con_la_composicion_de_matrices_en_muchas_poses(self):
        for yaw in (0, 90, -90, 180, 37):
            m = mesa(yaw)
            for pose in (PoseDock(0, 0, 0), PoseDock(.03, 0, 0), PoseDock(0, -.03, 0), PoseDock(0, 0, 6),
                         PoseDock(.02, .01, -5), PoseDock(-.03, .02, 4)):
                with self.subTest(yaw=yaw, pose=pose):
                    c = m.cuna(pose)
                    ex, ey, eyaw = cuna_independiente(m.dock_en_base, m.cuna_en_carro, pose)
                    self.assertAlmostEqual(c.x, ex)
                    self.assertAlmostEqual(c.y, ey)
                    self.assertAlmostEqual(angulo(c.yaw - eyaw), 0)

    def test_dx_y_dy_positivos_mueven_la_cuna_en_el_marco_del_dock(self):
        # dock girado 0°, 90°, 180° y -90° respecto a la base: el desplazamiento se rota con el dock.
        esperado = {0: (1, 0), 90: (0, 1), 180: (-1, 0), -90: (0, -1)}      # eje x del dock en la base
        for yaw, (ux, uy) in esperado.items():
            m = mesa(yaw)
            c0, cx, cy = m.cuna(PoseDock(0, 0, 0)), m.cuna(PoseDock(.03, 0, 0)), m.cuna(PoseDock(0, .03, 0))
            with self.subTest(yaw=yaw):
                self.assertAlmostEqual(cx.x - c0.x, .03 * ux)
                self.assertAlmostEqual(cx.y - c0.y, .03 * uy)
                self.assertAlmostEqual(cy.x - c0.x, -.03 * uy)       # el eje y del dock es el x girado +90°
                self.assertAlmostEqual(cy.y - c0.y, .03 * ux)
                self.assertAlmostEqual(angulo(cx.yaw - c0.yaw), 0)

    def test_dtheta_positivo_es_antihorario_y_gira_alrededor_del_origen_del_dock(self):
        m = mesa(0, cuna=(0.10, 0.0, 0.0))
        c0, c = m.cuna(PoseDock(0, 0, 0)), m.cuna(PoseDock(0, 0, 10))
        self.assertAlmostEqual(c.x - c0.x, .10 * (cos(radians(10)) - 1))
        self.assertAlmostEqual(c.y - c0.y, .10 * sin(radians(10)))        # hacia +y del dock
        self.assertAlmostEqual(angulo(c.yaw - c0.yaw), 10)
        # El brazo de palanca importa: una cuna en el origen del carro no se desplaza al girar.
        o = mesa(0, cuna=(0.0, 0.0, 0.0))
        self.assertAlmostEqual(o.cuna(PoseDock(0, 0, 10)).x, o.cuna(PoseDock(0, 0, 0)).x)

    def test_signos_opuestos_se_cancelan(self):
        m = mesa(90)
        c0 = m.cuna(PoseDock(0, 0, 0))
        for a, b in ((PoseDock(.02, 0, 0), PoseDock(-.02, 0, 0)), (PoseDock(0, .03, 0), PoseDock(0, -.03, 0))):
            ca, cb = m.cuna(a), m.cuna(b)
            self.assertAlmostEqual(ca.x + cb.x, 2 * c0.x)
            self.assertAlmostEqual(ca.y + cb.y, 2 * c0.y)
        ca, cb = m.cuna(PoseDock(0, 0, 5)), m.cuna(PoseDock(0, 0, -5))
        self.assertAlmostEqual(angulo(ca.yaw + cb.yaw - 2 * c0.yaw), 0)

    def test_el_yaw_se_normaliza_al_cruzar_180(self):
        m = mesa(175)
        self.assertAlmostEqual(m.cuna(PoseDock(0, 0, 10)).yaw, -175)

    def test_tolerancia_simetrica_y_rechazo_de_valores_no_finitos(self):
        for dx, dy, dth in ((.04, 0, 6), (-.04, 0, -6), (0, .04, 0), (0, -.04, 0), (.0282, .0282, 0)):
            self.assertTrue(PoseDock(dx, dy, dth).en_tolerancia(), (dx, dy, dth))
        for dx, dy, dth in ((.0401, 0, 0), (-.0401, 0, 0), (0, 0, 6.01), (0, 0, -6.01), (.03, .03, 0),
                            (float("nan"), 0, 0), (0, float("inf"), 0), (0, 0, float("nan"))):
            self.assertFalse(PoseDock(dx, dy, dth).en_tolerancia(), (dx, dy, dth))

    def test_la_lectura_del_banco_respeta_los_signos_del_marco_del_dock(self):
        b = Circuito()
        g = lambda p: [round(v, 6) for v in (p.dx, p.dy, p.dth)]
        b.real = replace(b.real, x=b.docks[2].x + .03, y=b.docks[2].y, rumbo=b.docks[2].rumbo)   # dock 2 sin giro
        self.assertEqual(g(b.leer_tag(2, 0).pose), [.03, 0, 0])
        b.real = replace(b.real, x=b.docks[3].x + .03, y=b.docks[3].y, rumbo=b.docks[3].rumbo + 8)  # dock 3 girado 90°
        self.assertEqual(g(b.leer_tag(3, 0).pose), [0, -.03, 8])            # +x del mundo = -y del dock; +8° = antihorario


class DieciseisPitsTest(unittest.TestCase):
    def correr(self, **kw):
        b = Circuito(**kw)
        registro = []
        original = b.intercambiar

        def espia(estacion, pose, trae):
            r = original(estacion, pose, trae)
            registro.append((estacion, trae, r.pieza_dejo, r.ok))
            return r
        b.intercambiar = espia
        c = b.carrera()
        c.ejecutar()
        return b, c, registro

    def test_16_pits_y_24_manipulaciones(self):
        b, c, registro = self.correr()
        self.assertEqual(len(c.pits), 16)
        self.assertEqual([s for s, *_ in registro], [1, 2, 3, 4] * 4)
        manip = {n: sum(a[0] == "cerrar" for a in b.estaciones[n].brazo.acciones) for n in b.estaciones}
        soltar = {n: sum(a[0] == "abrir" for a in b.estaciones[n].brazo.acciones) for n in b.estaciones}
        self.assertEqual(manip, {1: 4, 2: 8, 3: 8, 4: 4})                  # 24 en total
        self.assertEqual(manip, soltar)
        self.assertEqual(sum(manip.values()), 24)

    def test_flujo_de_piezas_e_inventario(self):
        b, c, registro = self.correr()
        for estacion, trae, deja in ((1, None, "A"), (2, "A", "B"), (3, "B", "C"), (4, "C", None)):
            self.assertEqual([r for r in registro if r[0] == estacion], [(estacion, trae, deja, True)] * 4)
        self.assertTrue(all(e.ranura == 4 and not e.requiere_revision for e in b.estaciones.values()))
        self.assertIsNone(c.pieza)

    def test_cada_vuelta_usa_la_ranura_siguiente_de_cada_estacion(self):
        b, _, _ = self.correr()
        for n, e in b.estaciones.items():
            puntos = [a[1] for a in e.brazo.acciones if a[0] == "mover"]
            if n > 1:
                recepciones = [p for p in puntos if p in e.mesa.recepciones]
                self.assertEqual([recepciones.count(p) for p in e.mesa.recepciones], [1] * 4, n)
            if n < 4:
                entregas = [p for p in puntos if p in e.mesa.entregas]
                self.assertEqual([entregas.count(p) for p in e.mesa.entregas], [1] * 4, n)

    def test_cada_pit_completo_cabe_en_10_s_en_el_banco(self):
        _, c, _ = self.correr()
        self.assertTrue(all(p["completo"] for p in c.pits))
        self.assertTrue(all(p["duracion_s"] <= 10 and p["en_10s"] for p in c.pits))

    def test_una_quinta_vuelta_no_tiene_ranuras(self):
        b, _, _ = self.correr()
        cuenta = {n: len(e.brazo.acciones) for n, e in b.estaciones.items()}
        for n, e in b.estaciones.items():
            r = e.cambiar(PoseDock(0, 0, 0), {1: None, 2: "A", 3: "B", 4: "C"}[n])
            self.assertFalse(r.ok)
        self.assertEqual({n: len(e.brazo.acciones) for n, e in b.estaciones.items()}, cuenta)

    def test_acople_fuera_de_tolerancia_no_mueve_el_brazo(self):
        b = Circuito()
        e = b.estaciones[2]
        for pose in (PoseDock(.05, 0, 0), PoseDock(0, 0, 7), PoseDock(0, .05, 0)):
            self.assertFalse(e.cambiar(pose, "A").ok)
        self.assertEqual(e.brazo.acciones, [])
        self.assertEqual(e.ranura, 0)


if __name__ == "__main__":
    unittest.main()
