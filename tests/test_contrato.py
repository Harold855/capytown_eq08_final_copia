import sys
import unittest
from dataclasses import asdict
from pathlib import Path
from banco.tanda import Circuito
from app_equipo.geometria import PoseDock

# Usa los modelos que acompañan al ZIP docente.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor/granprix/pc-race"))
try:
    from contrato.modelos import SolicitudMsg, ResultadoMsg
except ImportError as error:  # sin pydantic, o Python < 3.11 (StrEnum): el contrato oficial no se puede importar
    if error.name not in ("pydantic", "enum"):
        raise
    SolicitudMsg = None


@unittest.skipIf(SolicitudMsg is None, "Instalar pydantic 2 para probar el contrato del curso")
class ContratoTest(unittest.TestCase):
    def test_estrategia_acepta_pose_del_docente_y_devuelve_resultado_serializable(self):
        b = Circuito()
        pieza = None
        for n in range(1,5):
            s = SolicitudMsg(equipo=b.equipo_prueba, ts=100., dock=n,
                             pose=asdict(PoseDock(.01,-.003,2)), pieza_trae=pieza)
            r = b.estaciones[n].cambiar(s.pose, s.pieza_trae)
            m = ResultadoMsg(equipo=s.equipo, ts=101., ok=r.ok,
                             pieza_dejo=r.pieza_dejo, t_cambio=r.t_cambio)
            leido = ResultadoMsg.model_validate_json(m.model_dump_json())
            self.assertTrue(leido.ok)
            self.assertGreater(leido.t_cambio, 0.)
            self.assertEqual(leido.pieza_dejo, ("A","B","C",None)[n-1])
            pieza = leido.pieza_dejo
