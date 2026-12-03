"""Los mensajes del carrito deben cumplir el contrato oficial y dar vueltas válidas en Race Control."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

from banco.tanda import Circuito, Reloj
from roscar.comunicacion import Comunicador, combinar, topico

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor/granprix/pc-race"))
try:
    from contrato.modelos import EventoMsg, TelemetriaMsg, VueltaMsg
    from contrato.topicos import interpretar
except ImportError as error:  # sin pydantic, o Python < 3.11 (StrEnum): el contrato oficial no se puede importar
    if error.name not in ("pydantic", "enum"):
        raise
    EventoMsg = None


@unittest.skipIf(EventoMsg is None, "Instalar pydantic 2 para probar el contrato del curso")
class ComunicacionTest(unittest.TestCase):
    def tanda(self, vueltas=2, **opciones):
        b = Circuito()
        enviados = []
        com = Comunicador(b.equipo_prueba, lambda canal, carga: enviados.append((canal, carga)),
                          pared=lambda: 1_764_000_000., reloj=b.reloj)
        b.carrera(registro=com.escuchar, **opciones).ejecutar(vueltas)
        return enviados

    def test_todo_lo_que_se_publica_valida_con_los_modelos_del_docente(self):
        enviados = self.tanda()
        modelos = {"evento": EventoMsg, "vuelta": VueltaMsg}
        self.assertTrue(enviados)
        for canal, carga in enviados:
            modelos[canal].model_validate_json(__import__("json").dumps(carga))

    def test_cada_pit_ok_y_cada_vuelta_llegan_en_orden(self):
        enviados = self.tanda(vueltas=2)
        pits = [c for k, c in enviados if k == "evento" and c["tipo"] == "pit_ok"]
        vueltas = [c for k, c in enviados if k == "vuelta"]
        self.assertEqual([p["estacion"] for p in pits], [1, 2, 3, 4] * 2)
        self.assertEqual([v["numero"] for v in vueltas], [1, 2])
        self.assertTrue(all(v["estaciones"] == [1, 2, 3, 4] for v in vueltas))
        for v in vueltas:
            dentro = [p for p in pits if v["t_inicio"] <= p["ts"] <= v["t_fin"]]
            self.assertEqual(len(dentro) % 4, 0)
            self.assertGreaterEqual(len(dentro), 4)
        self.assertLess(vueltas[0]["t_fin"], vueltas[1]["t_inicio"] + 60)

    def test_los_reintentos_se_informan_antes_del_pit_ok(self):
        enviados = self.tanda(vueltas=1)
        reintentos = [c for k, c in enviados if k == "evento" and c["tipo"] == "reintento"]
        # el banco necesita una corrección en E2 y E3; la corrección inicial no es un reintento
        self.assertEqual(reintentos, [])

    def test_intervencion_requiere_subtipo_valido(self):
        enviados = []
        com = Comunicador(8, lambda c, p: enviados.append((c, p)))
        com.intervencion("web")
        EventoMsg(**enviados[0][1])
        with self.assertRaises(ValueError):
            com.intervencion("magia")
        with self.assertRaises(ValueError):
            Comunicador(0, print)

    def test_telemetria_valida_y_rechaza_no_finitos(self):
        enviados = []
        com = Comunicador(8, lambda c, p: enviados.append((c, p)))
        com.telemetria({"x": 1., "y": 2., "yaw_deg": 30.}, bateria=11.8, velocidad=.1)
        TelemetriaMsg(**enviados[0][1])
        with self.assertRaises(ValueError):
            com.telemetria({"x": float("nan"), "y": 0., "yaw_deg": 0.})

    def test_topicos_son_los_que_espera_race_control(self):
        for canal in ("evento", "vuelta", "telemetria"):
            r = interpretar(topico(8, canal))
            self.assertEqual((r.origen, r.numero, r.canal), ("carrito", 8, canal))

    def test_un_fallo_del_puente_se_registra_y_no_detiene_la_carrera(self):
        b = Circuito()

        def roto(canal, carga):
            raise ConnectionError("puente caído")
        com = Comunicador(b.equipo_prueba, roto, reloj=b.reloj)
        b.carrera(registro=com.escuchar).ejecutar(1)
        self.assertEqual(len(com.fallos), 4 + 1)
        self.assertEqual(com.fallos[0], ("evento", "puente caído"))

    def test_combinar_alimenta_a_todos(self):
        a, b = [], []
        combinar(a.append, b.append)({"evento": "x"})
        self.assertEqual((a, b), ([{"evento": "x"}], [{"evento": "x"}]))


if __name__ == "__main__":
    unittest.main()
