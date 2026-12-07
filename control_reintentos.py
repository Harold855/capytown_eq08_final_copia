"""Ejecuta control_articular repitiendo solo las LECTURAS vacías del firmware (las órdenes nunca se repiten)."""
from time import sleep  # pausa entre reintentos
from jetcobot import control_articular as ca  # la herramienta que se envuelve

# Métodos de solo lectura que se pueden repetir.
LECTURAS = {"get_angles", "get_coords", "is_moving", "get_gripper_value", "is_gripper_moving", "is_all_servo_enable"}


# Envuelve el objeto pymycobot: las lecturas vacías (None, -1, []) se reintentan hasta 3 veces.
class Reintentos:
    def __init__(self, mc):
        self._mc = mc

    # Lo que no es lectura pasa tal cual.
    def __getattr__(self, nombre):
        funcion = getattr(self._mc, nombre)
        if nombre not in LECTURAS:
            return funcion

        # Hasta 3 intentos con 50 ms de pausa.
        def leer():
            for intento in range(3):
                valor = funcion()
                if valor is not None and valor != -1 and valor != []:
                    break
                print(f"  (lectura vacia en {nombre}, intento {intento + 1})")
                sleep(0.05)
            return valor
        return leer


# Abre el brazo normal y sustituye `mc` por el envoltorio.
def abrir(datos):
    brazo = ca.abrir_brazo(datos)
    brazo.mc = Reintentos(brazo.mc)
    return brazo


if __name__ == "__main__":
    try:
        raise SystemExit(ca.main(abrir=abrir))
    except (RuntimeError, OSError, ValueError, KeyboardInterrupt) as e:
        raise SystemExit("Ensayo interrumpido: " + str(e))
