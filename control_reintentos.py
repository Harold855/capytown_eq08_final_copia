"""control_articular con hasta 3 intentos por LECTURA. Las ordenes no se repiten."""
from time import sleep
from jetcobot import control_articular as ca

LECTURAS = {"get_angles", "get_coords", "is_moving", "get_gripper_value", "is_gripper_moving", "is_all_servo_enable"}


class Reintentos:
    def __init__(self, mc):
        self._mc = mc

    def __getattr__(self, nombre):
        funcion = getattr(self._mc, nombre)
        if nombre not in LECTURAS:
            return funcion

        def leer():
            for intento in range(3):
                valor = funcion()
                if valor is not None and valor != -1 and valor != []:
                    break
                print(f"  (lectura vacia en {nombre}, intento {intento + 1})")
                sleep(0.05)
            return valor
        return leer


def abrir(datos):
    brazo = ca.abrir_brazo(datos)
    brazo.mc = Reintentos(brazo.mc)
    return brazo


if __name__ == "__main__":
    try:
        raise SystemExit(ca.main(abrir=abrir))
    except (RuntimeError, OSError, ValueError, KeyboardInterrupt) as e:
        raise SystemExit("Ensayo interrumpido: " + str(e))
