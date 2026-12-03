import tempfile
import unittest
from pathlib import Path

from jetcobot import validar_registros as vr

RAIZ = Path(__file__).resolve().parents[1]


def escribir(tipo, *filas):
    d = tempfile.mkdtemp()
    ruta = Path(d) / f"{tipo}.csv"
    ruta.write_text((vr.PLANTILLAS / f"{tipo}.csv").read_text() + "".join(f + "\n" for f in filas), encoding="utf-8")
    return ruta


class ValidarTest(unittest.TestCase):
    def test_plantillas_vacias_son_validas(self):
        for tipo in vr.NUMERICOS:
            self.assertEqual(vr.revisar(tipo, vr.PLANTILLAS / f"{tipo}.csv"), [])

    def test_geometria_exige_numeros_finitos_o_pendiente_con_motivo(self):
        ok = "1,A,cuna,base,120.5,pendiente:sin cinta,60,0,0,0,cinta,2,2026-12-03,no"
        self.assertEqual(vr.revisar("geometria", escribir("geometria", ok)), [])
        for malo in ("1,A,cuna,base,,0,60,0,0,0,cinta,2,f,no", "1,A,cuna,base,nan,0,60,0,0,0,cinta,2,f,no",
                     "1,A,cuna,base,pendiente:,0,60,0,0,0,cinta,2,f,no", "1,A,cuna,base,abc,0,60,0,0,0,cinta,2,f,no"):
            self.assertTrue(vr.revisar("geometria", escribir("geometria", malo)), malo)

    def test_ensayo_id_repetido_y_resultado_invalido(self):
        f = "J1,1,v1,a,b,b,100,99,10,1.2,ok,,"
        self.assertEqual(vr.revisar("ensayo", escribir("ensayo", f.replace(",,", ",pendiente:sin video,pendiente:sin video"))), [])
        mal = vr.revisar("ensayo", escribir("ensayo", f, f.replace("ok", "genial")))
        textos = " ".join(t for _, t in mal)
        self.assertIn("id repetido", textos)
        self.assertIn("resultado debe ser", textos)

    def test_pit_largo_solo_avisa(self):
        fila = "1,E1,0.01,0,1,0.02,0.01,0,s,s,1,2,3,1,11.2,ok"
        p = vr.revisar("pit", escribir("pit", fila))
        self.assertEqual(len(p), 1)
        self.assertTrue(p[0][1].startswith("AVISO"))
        self.assertEqual(vr.main(["pit", str(escribir("pit", fila))]), 0)

    def test_columnas_distintas_se_rechazan(self):
        ruta = Path(tempfile.mkdtemp()) / "x.csv"
        ruta.write_text("a,b\n1,2\n")
        self.assertEqual(vr.revisar("pit", ruta)[0][0], 0)


if __name__ == "__main__":
    unittest.main()
