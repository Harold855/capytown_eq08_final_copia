"""Revisión de configuraciones antes del laboratorio."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from roscar.herramientas import verificar

ROOT = Path(__file__).resolve().parents[1] / "configuracion"


def con_carpeta(cambios=None):
    """Copia las configuraciones y aplica cambios {archivo: funcion(dict)}."""
    carpeta = TemporaryDirectory()
    for nombre in verificar.ARCHIVOS.values():
        datos = json.loads((ROOT / nombre).read_text(encoding="utf-8"))
        if cambios and nombre in cambios:
            cambios[nombre](datos)
        (Path(carpeta.name) / nombre).write_text(json.dumps(datos), encoding="utf-8")
    return carpeta


def completar_roscar(d):
    d.update(equipo=1, topico_equipo="/mux/equipo")
    d["sintonizacion"].update(velocidad_m_s=.1, giro_rad_s=.5)
    d["limites"].update(lineal_max_m_s=.3, angular_max_rad_s=1.)
    d["escalas"].update(cd=1., ca=1., alpha=.3, paso_max=.05)
    d["acople"].update(ganancia=.8, edad_tag_s=.5, captura_m=.25, captura_deg=35, giro_acople_max_deg=120)
    d["docks_mapa"] = {"1": [0, 0, 0], "2": [1, 0, 0], "3": [1, 1, 90], "4": [0, 1, 180]}


class VerificarTest(unittest.TestCase):
    def test_lo_entregado_esta_pendiente_pero_no_invalido(self):
        with con_carpeta() as carpeta:
            resultado = verificar.revisar(carpeta)
        for falta, mal in resultado.values():
            self.assertEqual(mal, [])
        self.assertIn("escalas.cd", resultado["roscar1.json"][0])
        self.assertIn("entrada_mux", resultado["ros.json"][0])

    def test_bloqueos_incluye_pendientes_e_invalidos(self):
        datos = {k: json.loads((ROOT / f).read_text(encoding="utf-8")) for k, f in verificar.ARCHIVOS.items()}
        bloqueos = verificar.bloqueos(datos["roscar"], datos["ros"], datos["vision"])
        self.assertIn("falta roscar1.escalas.cd", bloqueos)
        self.assertIn("falta ros.entrada_mux", bloqueos)
        self.assertFalse(any("mesas" in b for b in bloqueos))

    def test_sin_parcial_los_null_fallan(self):
        with con_carpeta() as carpeta:
            self.assertEqual(verificar.main(["--carpeta", carpeta, "--parcial"]), 0)
            self.assertEqual(verificar.main(["--carpeta", carpeta]), 1)

    def test_roscar_completo_es_valido(self):
        with con_carpeta({"roscar1.json": completar_roscar}) as carpeta:
            falta, mal = verificar.revisar(carpeta)["roscar1.json"]
        self.assertEqual((falta, mal), ([], []))

    def test_detecta_valores_incoherentes(self):
        def mal(d):
            completar_roscar(d)
            d["topico_equipo"] = "/cmd_vel"
            d["acople"]["captura_m"] = .01
            d["docks_mapa"]["2"] = [0, 0, 0]
        with con_carpeta({"roscar1.json": mal}) as carpeta:
            _, errores = verificar.revisar(carpeta)["roscar1.json"]
        texto = " ".join(errores)
        self.assertIn("twist_mux", texto)
        self.assertIn("acople", texto)
        self.assertIn("docks coinciden", texto)

    def test_sintonizacion_no_puede_superar_los_limites(self):
        def mal(d):
            completar_roscar(d)
            d["sintonizacion"]["velocidad_m_s"] = .5
        with con_carpeta({"roscar1.json": mal}) as carpeta:
            _, errores = verificar.revisar(carpeta)["roscar1.json"]
        self.assertTrue(any("límites" in e for e in errores))

    def test_topes_por_fase_son_opcionales_pero_no_pueden_sumar_mas_que_el_pit(self):
        with con_carpeta({"roscar1.json": completar_roscar}) as carpeta:
            self.assertEqual(verificar.revisar(carpeta)["roscar1.json"], ([], []))

        def mal(d):
            completar_roscar(d)
            d["presupuesto"]["presupuesto_fases_s"].update(acoplar=6., intercambiar=6.)
        with con_carpeta({"roscar1.json": mal}) as carpeta:
            _, errores = verificar.revisar(carpeta)["roscar1.json"]
        self.assertTrue(any("presupuesto" in e for e in errores))

    def test_mux_debe_coincidir_con_el_topico_del_equipo(self):
        def ros(d):
            d["entrada_mux"] = "/otro/mux"
        with con_carpeta({"roscar1.json": completar_roscar, "ros.json": ros}) as carpeta:
            _, errores = verificar.revisar(carpeta)["ros.json"]
        self.assertTrue(any("difiere" in e for e in errores))

    def test_reset_y_marcos_de_ros_json(self):
        def ros(d):
            d.update(reset="otro", marcos={"mapa": "map", "odom": "map", "base": "base_link"})
        with con_carpeta({"ros.json": ros}) as carpeta:
            _, errores = verificar.revisar(carpeta)["ros.json"]
        texto = " ".join(errores)
        self.assertIn("reset debe ser", texto)
        self.assertIn("tres nombres distintos", texto)

    def test_evidencia_exige_el_minimo_del_reto(self):
        def evidencia(d):
            d["video"].update(fps=10, min_ancho=320)
            d["sensores_hz"] = 20
            d["bag_topicos"] = ["odom"]
        with con_carpeta({"evidencia.json": evidencia}) as carpeta:
            _, errores = verificar.revisar(carpeta)["evidencia.json"]
        self.assertEqual(len(errores), 3)

    def test_jetcobot_json_se_valida_cuando_esta_completo(self):
        def completo(d):
            d.update(velocidad=30, tolerancia_pos_mm=2., tolerancia_ang_deg=2., area_m=[[-.3, .3], [-.3, .3], [-.2, .25]],
                     inclinacion_deg=[-180., 0.])
            d["pinza"].update(abierta=100., vacia=0., con_pieza=30., tolerancia=5.)

        def mal(d):
            completo(d)
            d["pinza"]["con_pieza"] = 2.    # indistinguible de vacía
        with con_carpeta({"jetcobot.json": completo}) as carpeta:
            self.assertEqual(verificar.revisar(carpeta)["jetcobot.json"], ([], []))
        with con_carpeta({"jetcobot.json": mal}) as carpeta:
            _, errores = verificar.revisar(carpeta)["jetcobot.json"]
        self.assertTrue(any("indistinguibles" in e for e in errores))
        with con_carpeta() as carpeta:   # lo entregado: pendiente pero sin errores
            falta, errores = verificar.revisar(carpeta)["jetcobot.json"]
        self.assertEqual(errores, [])
        self.assertNotIn("puerto_serie", falta)
        self.assertIn("pinza.con_pieza", falta)

    def test_moveit_json_pendiente_y_validado_al_completarlo(self):
        with con_carpeta() as carpeta:
            falta, errores = verificar.revisar(carpeta)["moveit.json"]
        self.assertEqual(errores, [])
        for pendiente in ("envolvente_adjunta", "objetos_requeridos", "velocidad_articular_rad_s"):  # tcp ya se midió (03/12)
            self.assertIn(pendiente, falta)
        self.assertNotIn("grupo", falta)         # grupo, base y articulaciones vienen del modelo del fabricante

        def listo(d):
            d.update(tcp="t", envolvente_adjunta="e", objetos_requeridos=["mesa"], velocidad_articular_rad_s=0.3)

        def mal(d):
            listo(d)
            d["escala_velocidad"] = 2.
        with con_carpeta({"moveit.json": listo}) as carpeta:
            self.assertEqual(verificar.revisar(carpeta)["moveit.json"], ([], []))
        with con_carpeta({"moveit.json": mal}) as carpeta:
            self.assertTrue(verificar.revisar(carpeta)["moveit.json"][1])

    def test_tags_repetidos_se_rechazan(self):
        def vision(d):
            d["estaciones"]["E1"]["id_tag"] = d["estaciones"]["E2"]["id_tag"] = 3
        with con_carpeta({"vision.json": vision}) as carpeta:
            _, errores = verificar.revisar(carpeta)["vision.json"]
        self.assertIn("un mismo id_tag", " ".join(errores))


if __name__ == "__main__":
    unittest.main()
