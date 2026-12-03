import os
import tempfile
from pathlib import Path
import unittest
from unittest.mock import Mock

from jetcobot import seguridad as sg


def proc_falso(procesos, ilegible=()):
    """Árbol /proc de juguete: {pid: (comm, [rutas abiertas])}."""
    raiz = Path(tempfile.mkdtemp())
    for pid, (comm, abiertos) in procesos.items():
        d = raiz / str(pid)
        (d / "fd").mkdir(parents=True)
        (d / "comm").write_text(comm + "\n")
        for i, ruta in enumerate(abiertos):
            os.symlink(ruta, d / "fd" / str(i))
    for pid in ilegible:
        (raiz / str(pid)).mkdir()                # sin carpeta fd: no se puede inspeccionar
    return raiz


class PuertoTest(unittest.TestCase):
    def setUp(self):
        self.puerto = Path(tempfile.mkdtemp()) / "ttyUSB0"
        self.puerto.write_text("")

    def test_detecta_otro_proceso_con_el_puerto_abierto(self):
        raiz = proc_falso({4242: ("python", [str(self.puerto)]), 7: ("bash", ["/dev/null"])})
        ocupantes, no_leidos = sg.ocupantes_puerto(self.puerto, raiz)
        self.assertEqual((ocupantes, no_leidos), ([(4242, "python")], 0))
        with self.assertRaisesRegex(ValueError, "python \\(PID 4242\\).*no cierra procesos ajenos"):
            sg.exigir_puerto_libre(self.puerto, raiz)

    def test_puerto_libre_y_procesos_ilegibles_avisan_sin_bloquear(self):
        mensajes = []
        sg.exigir_puerto_libre(self.puerto, proc_falso({7: ("bash", [])}, ilegible=(99,)), mensajes.append)
        self.assertEqual(len(mensajes), 1)
        self.assertIn("no está garantizado", mensajes[0])
        sg.exigir_puerto_libre(self.puerto, proc_falso({7: ("bash", [])}), mensajes.append)
        self.assertEqual(len(mensajes), 1)

    def test_sin_proc_no_bloquea(self):
        self.assertEqual(sg.ocupantes_puerto(self.puerto, "/no/existe"), ([], None))

    def test_el_propio_proceso_no_cuenta(self):
        raiz = proc_falso({os.getpid(): ("yo", [str(self.puerto)])})
        self.assertEqual(sg.ocupantes_puerto(self.puerto, raiz), ([], 0))


class ProtegidoTest(unittest.TestCase):
    def test_siempre_desconecta_y_solo_para_si_falla(self):
        b = Mock()
        with sg.protegido(b):
            pass
        b.detener.assert_not_called()
        b.desconectar.assert_called_once()
        for error in (RuntimeError("x"), KeyboardInterrupt()):
            b = Mock()
            with self.assertRaises(type(error)), sg.protegido(b):
                raise error
            b.detener.assert_called_once()
            b.desconectar.assert_called_once()

    def test_si_detener_falla_igual_desconecta_y_propaga_el_error_original(self):
        b = Mock()
        b.detener.side_effect = OSError("puerto")
        with self.assertRaisesRegex(RuntimeError, "original"), sg.protegido(b):
            raise RuntimeError("original")
        b.desconectar.assert_called_once()

    def test_solo_lectura_no_ordena_parar(self):
        b = Mock()
        with self.assertRaises(ValueError), sg.protegido(b, parar=False):
            raise ValueError
        b.detener.assert_not_called()
        b.desconectar.assert_called_once()

    def test_confirmacion_exige_SI_exacto(self):
        sg.confirmar_zona("ok", lambda _: "SI")
        for r in ("si", "", "no", "SI "[:1]):
            with self.assertRaises(RuntimeError):
                sg.confirmar_zona("ok", lambda _, r=r: r)


class HerramientasTest(unittest.TestCase):
    """Cada herramienta que mueve el brazo se detiene si el operador no confirma."""
    def test_diagnostico_mover_sin_confirmar_no_mueve(self):
        import io, json
        from contextlib import redirect_stdout
        from unittest.mock import patch
        from jetcobot import diagnostico as dg
        from jetcobot.brazo import BrazoPyMyCobot
        from tests.brazo_simulado import BrazoSimulado, McFalso
        from tests.test_diagnostico_jetcobot import CONFIG
        from banco.tanda import Reloj
        sim = BrazoSimulado(Reloj())
        with tempfile.TemporaryDirectory() as d, patch.object(dg, "abrir_brazo", lambda *a: BrazoPyMyCobot(McFalso(sim))):
            conf = Path(d) / "j.json"
            conf.write_text(json.dumps(CONFIG))
            with redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                dg.main(["--config", str(conf), "-n", "3", "--mover", "--zona-segura", "--salida", str(Path(d) / "s.json")],
                                 pedir=lambda _: "no")
        self.assertEqual(sim.comandos, [])


if __name__ == "__main__":
    unittest.main()
