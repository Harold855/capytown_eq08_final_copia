#!/usr/bin/env python3
"""Enseña las poses de una estación al JSON: lee los ángulos del brazo en cada pose y los guarda. Por omisión no suelta el torque."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import poses as pz
else:
    from . import poses as pz

# Orden de enseñanza: de lo general a lo particular. (ruta dentro del JSON, texto para el operador, opcional)
def orden(datos, estacion):
    rol = pz.ROLES[estacion]
    o = [(("reposo",), "REPOSO: brazo plegado, lejos del carro y de las bandejas", False),
         (("transito",), "TRÁNSITO: punto alto y libre entre las bandejas y la cuna", True),
         (("cuna", "sobre"), "CUNA, SOBRE: encima de la cuna, unos 4 a 5 cm sobre el cubo", False),
         (("cuna", "pose"), "CUNA, CONTACTO: pinza alrededor del cubo en la cuna (carro en la cruz)", False)]
    for clave, titulo in (("almacen", "ALMACÉN"), ("recepcion", "RECEPCIÓN")):
        if (clave == "almacen" and rol["entrega"]) or (clave == "recepcion" and rol["recibe"]):
            for i in range(pz.RANURAS):
                o.append(((clave, i, "sobre"), f"{titulo} {i + 1}, SOBRE: encima de la ranura {i + 1}", False))
                o.append(((clave, i, "pose"), f"{titulo} {i + 1}, CONTACTO: pinza alrededor del cubo en la ranura {i + 1}", False))
    return o


def obtener(d, ruta):
    for k in ruta:
        try:
            d = d[k]
        except (KeyError, IndexError, TypeError):
            return None
    return d


def poner(d, ruta, valor):
    for k in ruta[:-1]:
        d = d[k]
    d[ruta[-1]] = valor


def guardar(ruta, datos):
    """Escritura atómica con copia .bak."""
    ruta = Path(ruta)
    if ruta.exists():
        ruta.with_suffix(ruta.suffix + ".bak").write_text(ruta.read_text(encoding="utf-8"), encoding="utf-8")
    tmp = ruta.with_suffix(".tmp")
    tmp.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, ruta)


def ensenar(datos, estacion, ruta_json, brazo, pedir=input, imprimir=print, soltar=False, solo=None, todas=False):
    """Recorre las poses que faltan (o `solo`, o todas si `todas`). `brazo` tiene angulos(); con soltar, liberar() y bloquear()."""
    for ruta, texto, opcional in orden(datos, estacion):
        nombre = ".".join(str(k) for k in ruta)
        if solo and nombre != solo:
            continue
        if obtener(datos, ruta) is not None and not (todas or solo):
            continue
        while True:
            r = pedir(f"\n[{nombre}] {texto}\n  Enter = leer el brazo ahora"
                      f"{', s = saltar (opcional)' if opcional else ''}, q = terminar: ").strip().lower()
            if r == "q":
                return
            if r == "s" and opcional:
                break
            try:
                if soltar:
                    pedir("  Sostenga el brazo con las dos manos y pulse Enter para soltar el torque… ")
                    brazo.liberar()
                    try:
                        pedir("  Llévelo a mano a la pose y pulse Enter para leerla… ")
                    finally:
                        a = brazo.angulos()  # se lee antes de bloquear
                        brazo.bloquear()
                else:
                    a = brazo.angulos()
            except Exception as e:  # noqa: BLE001
                imprimir(f"  no se pudo: {e}")
                continue
            if not pz.angulos_validos(a):
                imprimir(f"  lectura inválida o a menos de {pz.MARGEN_DEG}° de un límite: {a}. Repita la pose")
                continue
            poner(datos, ruta, [round(x, 2) for x in a])
            guardar(ruta_json, datos)
            imprimir(f"  guardada {nombre}: {datos_str(a)}")
            break
    faltan = pz.faltantes(datos, estacion)
    imprimir("\nfaltan: " + (", ".join(faltan) or "ninguna"))


def datos_str(a):
    return "[" + ", ".join(f"{x:.1f}" for x in a) + "]"


def calibrar_pinza(datos, ruta_json, brazo, pedir=input, imprimir=print):
    """Mide la lectura de la pinza vacía y con cubo, y fija el umbral de agarre en el JSON."""
    p, vp = datos["pinza"], datos.get("vel_pinza", 50)
    brazo.pinza(p["abrir"], vp)
    imprimir(f"abierta lee {brazo.pinza_valor()}")
    pedir("Pinza vacía. Enter para cerrarla… ")
    brazo.pinza(p["cerrar"], vp)
    vacia = brazo.pinza_valor()
    brazo.pinza(p["abrir"], vp)
    pedir("Ponga el CUBO entre los dedos. Enter para cerrar sobre él… ")
    brazo.pinza(p["cerrar"], vp)
    con = brazo.pinza_valor()
    brazo.pinza(p["abrir"], vp, esperar=False)
    imprimir(f"vacía {vacia}  con cubo {con}")
    if vacia is None or con is None or con - vacia < 4:
        imprimir("La lectura con cubo casi no cambia: pruebe otra orden de cierre. No se guarda nada.")
        return False
    p["vacia"], p["con_pieza"], p["tol"] = vacia, con, round((con - vacia) / 2, 2)
    guardar(ruta_json, datos)
    imprimir(f"guardado: vacía {vacia}, con cubo {con}, tolerancia {p['tol']}")
    return True


class BrazoEnsenanza:
    """Lectura de ángulos y pinza con pymycobot. Soltar el torque es opcional y siempre se recupera."""

    def __init__(self, puerto, baudios):
        import pymycobot
        self.mc = pymycobot.MyCobot(puerto, baudios)

    def angulos(self):
        for _ in range(5):
            v = self.mc.get_angles()
            if isinstance(v, (list, tuple)) and len(v) == 6:
                return [float(x) for x in v]
            time.sleep(0.05)
        return None

    def pinza(self, valor, vel, esperar=True, plazo=4.0):
        self.mc.set_gripper_value(int(valor), int(vel))
        if esperar:
            t0 = time.monotonic()
            time.sleep(0.2)
            while time.monotonic() - t0 < plazo and self.mc.is_gripper_moving():
                time.sleep(0.05)

    def pinza_valor(self):
        v = self.mc.get_gripper_value()
        return None if v in (None, -1) else float(v)

    def liberar(self):
        self.mc.release_all_servos()

    def bloquear(self):
        f = getattr(self.mc, "focus_all_servos", None)
        if callable(f):
            f()
        else:  # sin focus_all_servos: reenviar la pose actual reactiva los servos
            a = self.angulos()
            if a:
                self.mc.send_angles(a, 10)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--estacion", type=int, choices=(1, 2, 3, 4), required=True)
    ap.add_argument("--poses", type=Path, help="JSON de poses (por omisión poses/poses_E<N>.json)")
    ap.add_argument("--puerto-serie", default=os.environ.get("JETCOBOT_PUERTO", "/dev/ttyUSB0"))
    ap.add_argument("--baudios", type=int, default=1_000_000)
    ap.add_argument("--soltar-torque", action="store_true",
                    help="guiar el brazo a mano (puede caer). Solo con el brazo sujeto y autorización")
    ap.add_argument("--pose", help="enseñar solo esta, por ejemplo almacen2.sobre")
    ap.add_argument("--todas", action="store_true", help="volver a enseñar también las que ya existen")
    ap.add_argument("--calibrar-pinza", action="store_true")
    a = ap.parse_args(argv)
    ruta = a.poses or Path(__file__).resolve().parent / "poses" / f"poses_E{a.estacion}.json"
    datos = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else pz.plantilla(a.estacion)
    if not ruta.exists():
        guardar(ruta, datos)
    brazo = BrazoEnsenanza(a.puerto_serie, a.baudios)
    if a.calibrar_pinza:
        return 0 if calibrar_pinza(datos, ruta, brazo) else 1
    if a.soltar_torque:
        print("ATENCIÓN: al soltar el torque el brazo puede caer. Sosténgalo antes de cada Enter.")
    ensenar(datos, a.estacion, ruta, brazo, soltar=a.soltar_torque, solo=a.pose, todas=a.todas)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
