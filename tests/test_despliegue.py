"""app_equipo es lo único que Race Control copia a la estación: no puede depender de lo demás del repositorio."""
import ast
from pathlib import Path
import sys
import unittest

RAIZ = Path(__file__).resolve().parents[1]
PERMITIDOS = set(sys.stdlib_module_names)


class DespliegueTest(unittest.TestCase):
    def test_app_equipo_solo_importa_biblioteca_estandar_o_si_mismo(self):
        ajenos = []
        for archivo in sorted((RAIZ / "app_equipo").glob("*.py")):
            for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
                if isinstance(nodo, ast.Import):
                    modulos = [a.name.split(".")[0] for a in nodo.names]
                elif isinstance(nodo, ast.ImportFrom):
                    modulos = [] if nodo.level else [(nodo.module or "").split(".")[0]]
                else:
                    continue
                ajenos += [f"{archivo.name}: {m}" for m in modulos if m not in PERMITIDOS and m != "app_equipo"]
        self.assertEqual(ajenos, [], "app_equipo importa código que no se despliega con él")

    def test_las_importaciones_relativas_no_salen_del_paquete(self):
        for archivo in (RAIZ / "app_equipo").glob("*.py"):
            for nodo in ast.walk(ast.parse(archivo.read_text(encoding="utf-8"))):
                if isinstance(nodo, ast.ImportFrom) and nodo.level:
                    self.assertEqual(nodo.level, 1, archivo.name)


if __name__ == "__main__":
    unittest.main()
