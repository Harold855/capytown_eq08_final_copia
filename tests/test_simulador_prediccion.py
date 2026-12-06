"""El port reproduce las corridas de la pestaña Simulador (valores leídos de capturas de la página del docente)."""
import unittest

from roscar.herramientas import simulador_prediccion as sim


def corrida(modo, **kw):
    p = sim.Parametros(**kw)
    return p, sim.simular(p, modo, p.laps, p.seed)


class VectoresDeLaPaginaTest(unittest.TestCase):
    def comprobar(self, recs, t, correctas, err_cm, err_deg):
        self.assertEqual(round(recs[-1]["t1"]), t)
        self.assertEqual(sum(r["ok"] for r in recs), correctas)
        self.assertEqual(round(recs[-1]["err_cm"], 1), err_cm)
        self.assertEqual(round(recs[-1]["err_deg"], 1), err_deg)

    def test_con_reset_y_recalibracion_semilla_28(self):
        _, recs = corrida("recal", sd=0, sa=-.3, sdd=.2, sth=.2, tag=.5, alpha=.35, tol=4, tswap=6, laps=4, seed=28)
        self.comprobar(recs, 467, 16, 1.5, .1)

    def test_sin_pit_semilla_2(self):
        _, recs = corrida("open", sd=.2, sa=-.2, sdd=.2, sth=.3, tag=.5, alpha=.35, tol=4, tswap=6, laps=3, seed=2)
        self.comprobar(recs, 350, 12, 1.5, .7)

    def test_recalibracion_10_vueltas_semilla_23(self):
        _, recs = corrida("recal", sd=1.1, sa=-1, sdd=.4, sth=.1, tag=.3, alpha=.35, tol=4, tswap=5.5, laps=10, seed=23)
        self.comprobar(recs, 1141, 40, 2.4, .6)

    def test_tabla_de_40_corridas_ultima_vuelta(self):
        p = sim.Parametros(sd=.2, sa=-.2, sdd=.2, sth=.3, tag=.5, alpha=.35, tol=4, tswap=6, laps=3, seed=2)
        t = sim.comparar(p)
        self.assertEqual([round(t[k]["ultima_vuelta_cm"], 1) for k in ("sin_pit", "reset", "recal")], [7.5, 1.9, 2.0])


class PropiedadesTest(unittest.TestCase):
    def test_misma_semilla_misma_corrida(self):
        a = corrida("recal", seed=5)[1]
        b = corrida("recal", seed=5)[1]
        self.assertEqual([r["err_cm"] for r in a], [r["err_cm"] for r in b])
        self.assertNotEqual([r["err_cm"] for r in a], [r["err_cm"] for r in corrida("recal", seed=6)[1]])

    def test_sin_pit_no_tiene_reintentos_y_acumula_error(self):
        _, recs = corrida("open", sd=3, sa=-3, laps=6, seed=3)
        self.assertFalse(any(r["reintento"] for r in recs))
        self.assertGreater(recs[-1]["err_cm"], recs[0]["err_cm"])

    def test_un_reintento_suma_cuatro_segundos_a_la_parada(self):
        _, recs = corrida("reset", sd=6, sa=-6, tol=1, laps=3, seed=4)
        con = [r for r in recs if r["reintento"]]
        self.assertTrue(con)
        self.assertTrue(all(abs(r["pit_s"] - (6 + sim.RETRY_T)) < 1e-9 for r in con))

    def test_el_tiempo_por_vuelta_solo_depende_de_la_suma_de_intercambios(self):
        a = corrida("recal", tswap=6, seed=9)[1][-1]["t1"]
        b = corrida("recal", tswap=3, seed=9)[1][-1]["t1"]
        self.assertAlmostEqual(a - b, 3 * 16, places=6)       # 16 paradas × 3 s, mismos errores
        self.assertEqual(len(sim.tiempos_por_vuelta(corrida("recal", seed=9)[1], 4)), 4)

    def test_cli(self):
        import contextlib
        import io
        with contextlib.redirect_stdout(io.StringIO()) as f:
            self.assertEqual(sim.main(["--semilla", "28", "--sd", "0", "--sa=-0,3", "--estrategia", "recal"]), 0)
        self.assertIn("recal", f.getvalue())
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            sim.main(["--semilla", "0"])


if __name__ == "__main__":
    unittest.main()
