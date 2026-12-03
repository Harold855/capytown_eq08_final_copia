import tempfile
import unittest
from pathlib import Path
from jetcobot.calibrar_pinza import analizar, plantilla


def datos():
    return [dict(estado=e,repeticion=i,consigna=c,velocidad=20,lectura=l,duracion_s=.6,observacion_confirmada='si') for e,c,l in [('abierta',100,100),('vacia',10,10),('con_pieza',10,30)] for i in range(1,6)]

class CalibracionTest(unittest.TestCase):
    def test_propuesta(self):
        self.assertEqual(analizar(datos(),1)['propuesta_pinza'],dict(abierta=100,vacia=10,con_pieza=30,tolerancia=1))
    def test_solapamiento(self):
        self.assertIsNone(analizar(datos(),10)['propuesta_pinza'])
    def test_no_confirmada(self):
        d=datos(); d[0]['observacion_confirmada']='no'
        with self.assertRaises(ValueError): analizar(d,1)
    def test_consiga_distinta_referencia(self):
        d=datos()
        for r in d:
            if r['estado']=='vacia': r['lectura']=12
        self.assertIsNone(analizar(d,1)['propuesta_pinza'])
    def test_faltantes(self):
        with self.assertRaises(ValueError): analizar(datos()[1:],1)
    def test_plantilla_no_sobrescribe(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'datos.csv'; plantilla(p)
            self.assertEqual(len(p.read_text().splitlines()),16)
            with self.assertRaises(FileExistsError): plantilla(p)
