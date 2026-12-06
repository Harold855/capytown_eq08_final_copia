"""Corre las pruebas del núcleo del carrito (pytest, sin ROS) dentro de la suite unittest del repositorio."""
import subprocess
import sys
import unittest
from pathlib import Path

PAQUETE = Path(__file__).resolve().parents[1] / "carrito" / "granprix_carrito"


def disponible():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        import pytest  # noqa: F401
        import yaml  # noqa: F401
    except ImportError as e:
        return f"Instalar {e.name} para probar el núcleo del carrito"
    return None


class NucleoDelCarritoTest(unittest.TestCase):
    @unittest.skipIf(disponible(), disponible() or "")
    def test_pytest_del_nucleo(self):
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test"], cwd=PAQUETE,
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-1000:])

    def test_el_nucleo_no_importa_ros_ni_mqtt(self):
        """Regla del manual: nucleo/ no depende de ROS ni de MQTT (por eso corre en una laptop y en la simulación)."""
        prohibidos = ("rclpy", "paho", "geometry_msgs", "nav_msgs", "sensor_msgs", "std_msgs")
        for archivo in (PAQUETE / "granprix_carrito" / "nucleo").glob("*.py"):
            for n, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), 1):
                if linea.lstrip().startswith(("import ", "from ")):
                    self.assertFalse(any(p in linea.split("#")[0] for p in prohibidos), f"{archivo.name}:{n}: {linea}")


if __name__ == "__main__":
    unittest.main()
