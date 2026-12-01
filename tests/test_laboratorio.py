"""El armado del lanzador conecta registro, comunicaciones, evidencia y grabadores sin ROS real."""
import csv
import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from banco.tanda import Circuito
from roscar.adaptador_ros.laboratorio import armar

CARRO = {"equipo": 8, "topico_equipo": "/mux/equipo",
         "sintonizacion": {"velocidad_m_s": .1, "giro_rad_s": .5, "periodo_s": .05, "ceros_parada": 3},
         "limites": {"lineal_max_m_s": .3, "angular_max_rad_s": 1.},
         "escalas": {"cd": 1., "ca": 1., "alpha": .3, "paso_max": .05},
         "acople": {"ganancia": .8, "edad_tag_s": .5, "captura_m": .25, "captura_deg": 35, "giro_acople_max_deg": 120},
         "presupuesto": {"pit_s": 10.},
         "docks_mapa": {"1": [0, 0, 0], "2": [1, 0, 0], "3": [1, 1, 90], "4": [0, 1, 180]}}
EVIDENCIA = {"bag_topicos": ["/odom"], "bag_opcionales": [], "video": {"fps": 15}, "sensores_hz": 10}


class FalsoIo:
    """Lo mínimo de RosDelCurso que usa el armado."""
    def __init__(self, nodo, equipo, conexion, vision, conectar, puente=True):
        self._puente = SimpleNamespace(publicar_carrito=Mock()) if puente else SimpleNamespace()
        self.publicados, self.mensajes, self.video = [], None, None
        self._evidencia = SimpleNamespace(escuchar=lambda e: self.publicados.append(("evidencia", e["evento"])))
        self.estado = lambda: SimpleNamespace(habilitado=lambda: True)
        self.twist = Mock()

    def publicar_carrito(self, canal, carga):
        self.publicados.append((canal, carga))


class LaboratorioTest(unittest.TestCase):
    def args(self, d, **kw):
        return SimpleNamespace(registro=Path(d) / "tanda", sin_video=True, sin_bag=True, **kw)

    def test_los_eventos_de_la_carrera_llegan_a_todos_los_destinos(self):
        with TemporaryDirectory() as d:
            a = armar(self.args(d), CARRO, {}, {"entrada_mux": "/mux/equipo"}, EVIDENCIA, None, None, ros=FalsoIo)
            Circuito().carrera(registro=a.registro).ejecutar(1)
            with open(Path(d) / "tanda" / "pits.csv", encoding="utf-8") as f:
                pits = list(csv.DictReader(f))
        canales = [c for c, _ in a.io.publicados]
        self.assertEqual(len(pits), 4)
        self.assertEqual(canales.count("vuelta"), 1)
        self.assertEqual(canales.count("evento"), 4)
        self.assertGreater(canales.count("evidencia"), 0)
        self.assertIs(a.io.mensajes.__self__, a.tanda)

    def test_video_y_bag_son_opcionales_y_se_crean_si_se_piden(self):
        with TemporaryDirectory() as d:
            a = armar(self.args(d), CARRO, {}, {"entrada_mux": "/mux/equipo"}, EVIDENCIA, None, None, ros=FalsoIo)
            self.assertIsNone(a.video)
            self.assertIsNone(a.bag)
        with TemporaryDirectory() as d:
            args = SimpleNamespace(registro=Path(d) / "t2", sin_video=False, sin_bag=False)
            a = armar(args, CARRO, {}, {"entrada_mux": "/mux/equipo"}, EVIDENCIA, None, None, ros=FalsoIo)
            self.assertEqual(a.video.fps, 15)
            self.assertEqual(a.bag.topicos, ["/odom"])
            self.assertTrue((Path(d) / "t2" / "videos").is_dir())

    def test_un_puente_sin_publicar_carrito_se_rechaza(self):
        with TemporaryDirectory() as d, self.assertRaisesRegex(ValueError, "publicar_carrito"):
            armar(self.args(d), CARRO, {}, {"entrada_mux": "/mux/equipo"}, EVIDENCIA, None, None,
                  ros=lambda *a: FalsoIo(*a, puente=False))


class TableroTest(unittest.TestCase):
    """Comprobación estática: el tablero tiene sus seis bloques y lee los archivos que escribe el registro."""
    def test_seis_bloques_y_archivos_que_existen(self):
        html = (Path(__file__).resolve().parents[1] / "roscar" / "tablero.html").read_text(encoding="utf-8")
        for bloque in ("control", "cronometraje", "estaciones", "carrito", "banderas", "intervenciones"):
            self.assertIn(f'data-bloque="{bloque}"', html)
        self.assertEqual(html.count("data-bloque="), 6)
        for archivo in ("estado.json", "vueltas.csv", "intervenciones.csv"):
            self.assertIn(f"'{archivo}'", html)
        self.assertIn("setTimeout(actualizar, 500)", html)  # ≥ 2 Hz
        from roscar.registro import RegistroTanda
        with TemporaryDirectory() as d:
            r = RegistroTanda(Path(d) / "t", "banco")
            for archivo in ("estado.json", "vueltas.csv", "intervenciones.csv", "index.html"):
                self.assertTrue((r.destino / archivo).is_file())


if __name__ == "__main__":
    unittest.main()
