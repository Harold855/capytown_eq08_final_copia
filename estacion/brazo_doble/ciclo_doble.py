#!/usr/bin/env python3
"""Segundo pick & place del brazo (del cubo en la cuna al depósito), sobre pick_place_simple.py.

Va en la MISMA carpeta que pick_place_simple.py y pick_place_poses.json. Acepta todos sus comandos
y añade dos poses nuevas, `sobre_salida` y `salida` (el depósito, al lado del brazo), y el comando `doble`:

    python3 ciclo_doble.py ensenar sobre_salida salida     # enseñar el depósito
    python3 ciclo_doble.py ir salida --vel 10              # comprobar la pose
    python3 ciclo_doble.py doble --n 1 --vel 20            # cuna -> depósito y luego origen -> cuna (sin MQTT)
"""
import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pick_place_simple as pp  # noqa: E402

# Poses nuevas: encima del depósito y en contacto con la mesa. Se enseñan como las demás.
NUEVAS = ["sobre_salida", "salida"]


def faltan_nuevas(datos):
    return [n for n in NUEVAS if n not in datos["poses"]]


def _ir(b, datos, nombre, vel):
    """Va a una pose guardada si existe (las opcionales pueden no estar)."""
    p = datos["poses"].get(nombre)
    if p:
        return b.ir(p["angulos"], vel)
    return True


def volver_al_origen(b, datos, vel):
    """Regresa a la espera sobre el cubo de origen por los puntos altos ya enseñados."""
    for n in ("transito", "alto_origen", "sobre_origen"):
        _ir(b, datos, n, vel)


def cuna_a_deposito(b, datos, vel, vel_fino, t_suelta=0.5, cuna_vacia="saltar", imprimir=print):
    """Recoge el cubo de la cuna y lo deja en el depósito. Devuelve (ok, motivo, hubo_cubo).

    Con la cuna vacía: 'saltar' sigue sin error (así llega el carro a E1 tras E4), 'error' devuelve motivo."""
    falta = faltan_nuevas(datos)
    if falta:
        return False, "faltan poses por enseñar: " + ", ".join(falta), False
    c = datos["pinza"]
    b.pinza(c["abrir"], esperar=False)
    for n in ("alto_origen", "transito", "sobre_destino"):
        _ir(b, datos, n, vel)
    _ir(b, datos, "pre_deposito", vel_fino)  # si existe: baja y sube recto, sin inclinar la pinza
    _ir(b, datos, "deposito", vel_fino)  # la pose donde se soltó el cubo: ahora se recoge desde ella
    b.pinza(c["cerrar"])
    if pp.agarro(b, datos) is False:
        b.pinza(c["abrir"], esperar=False)
        _ir(b, datos, "pre_deposito", vel_fino)
        _ir(b, datos, "sobre_destino", vel_fino)
        volver_al_origen(b, datos, vel)
        if cuna_vacia == "error":
            return False, "pinza sin cubo en la cuna", False
        imprimir("  la cuna está vacía: salto el cubo hacia el depósito")
        return True, "", False
    _ir(b, datos, "pre_deposito", vel_fino)
    _ir(b, datos, "sobre_destino", vel_fino)
    _ir(b, datos, "sobre_salida", vel)
    _ir(b, datos, "salida", vel_fino)
    if t_suelta is None:
        b.pinza(c["abrir"])
    else:
        b.pinza(c["abrir"], esperar=False)
        time.sleep(t_suelta)
    _ir(b, datos, "sobre_salida", vel_fino)
    volver_al_origen(b, datos, vel)
    return True, "", True


def ir_a_reposo(b, datos, vel):
    """Vuelve a home por los puntos altos (desde sobre el origen o desde la cuna)."""
    for n in ("alto_origen", "transito"):
        _ir(b, datos, n, vel)
    b.ir(datos["poses"]["reposo"]["angulos"], min(vel, 15))


def origen_a_cuna_y_a_deposito(b, datos, ns, vel, vel_fino, t_suelta=0.5):
    """Modo demostración: cubo del origen a la cuna, home, cubo de la cuna al depósito y home.

    La cuna debe empezar vacía (si no, el cubo nuevo caería sobre el que ya está). Devuelve (ok, motivo)."""
    ns.sin_reposo = False                      # el primer ciclo termina en home
    r = pp.ciclo_una_vez(b, datos, ns)
    if not r or not r["ok"]:
        return False, "origen → cuna falló"
    ok, motivo, _ = cuna_a_deposito(b, datos, vel, vel_fino, t_suelta, "error")
    if not ok:
        return False, motivo
    ir_a_reposo(b, datos, vel)
    return True, ""


def demo(argv):
    ap = argparse.ArgumentParser(description="doble: cuna -> depósito y luego origen -> cuna")
    ap.add_argument("doble")
    ap.add_argument("--puerto")
    ap.add_argument("--n", type=int, default=1)
    ap.add_argument("--vel", type=int, default=20)
    ap.add_argument("--vel-fino", type=int, default=10)
    ap.add_argument("--vel-pinza", type=int, default=50)
    ap.add_argument("--abrir", type=int, default=None, help="apertura de la pinza al acercarse, 0-100")
    ap.add_argument("--t-suelta", type=float, default=0.5)
    ap.add_argument("--cuna-vacia", choices=("saltar", "error"), default="saltar")
    ap.add_argument("--solo-cuna-a-deposito", action="store_true")
    ap.add_argument("--origen-primero", action="store_true",
                    help="demostración: origen → cuna, home, cuna → depósito, home (la cuna debe empezar vacía)")
    ap.add_argument("--si", action="store_true", help="no pedir confirmaciones")
    a = ap.parse_args(argv)
    datos = pp.cargar()
    if a.abrir is not None:
        datos["pinza"]["abrir"] = a.abrir
    falta = [n for n in pp.POSES if n not in datos["poses"]] + faltan_nuevas(datos)
    if falta:
        sys.exit("faltan poses por enseñar: " + ", ".join(falta))
    if not a.si:
        if a.origen_primero:
            input("Zona libre, paro a mano, cuna VACÍA, cubo en el origen y depósito libre. Enter para empezar… ")
        else:
            input("Zona libre, paro a mano, cubo en la cuna (o vacía) y cubo en el origen. Enter para empezar… ")
    b = pp.Brazo(pp.conectar(a.puerto), a.vel, a.vel_pinza)
    b.ir(datos["poses"]["reposo"]["angulos"], min(a.vel, 15))
    if not a.origen_primero:
        volver_al_origen(b, datos, a.vel)
    ns = argparse.Namespace(j6_fijo=False, t_suelta=a.t_suelta, lineal=False, sin_reposo=True,
                            vel=a.vel, vel_fino=a.vel_fino)
    try:
        for i in range(a.n):
            if a.origen_primero:
                t0 = time.monotonic()
                ok, motivo = origen_a_cuna_y_a_deposito(b, datos, ns, a.vel, a.vel_fino, a.t_suelta)
                print(f"\nCiclo {i + 1}: origen → cuna → depósito {'OK' if ok else 'FALLÓ'} "
                      f"en {time.monotonic() - t0:.1f} s {motivo}")
                if not ok:
                    break
                if i + 1 < a.n and not a.si:
                    input("Retire el cubo del depósito, ponga otro en el origen y pulse Enter… ")
                continue
            t0 = time.monotonic()
            ok, motivo, hubo = cuna_a_deposito(b, datos, a.vel, a.vel_fino, a.t_suelta, a.cuna_vacia)
            print(f"\nCiclo {i + 1}: cuna → depósito {'OK' if ok else 'FALLÓ'}"
                  f"{'' if hubo or not ok else ' (cuna vacía)'} en {time.monotonic() - t0:.1f} s {motivo}")
            if not ok:
                break
            if not a.solo_cuna_a_deposito:
                t1 = time.monotonic()
                r = pp.ciclo_una_vez(b, datos, ns)
                print(f"           origen → cuna {'OK' if r['ok'] else 'FALLÓ'} en {time.monotonic() - t1:.1f} s")
                if not r["ok"]:
                    break
            if i + 1 < a.n and not a.si:
                input("Reponga el cubo en el origen y el de la cuna, y pulse Enter… ")
    except KeyboardInterrupt:
        b.mc.stop()
        print("\ndetenido")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    for n in NUEVAS:
        if n not in pp.OPCIONALES:
            pp.OPCIONALES.append(n)  # así `ensenar` acepta los nombres nuevos
    if "doble" in argv:
        return demo(argv)
    return pp.main(argv)


if __name__ == "__main__":
    main()
