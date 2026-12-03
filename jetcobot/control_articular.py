"""Caracterizacion articular experimental - GranPrix EQ01."""

import argparse
import json
import math
import time
from pathlib import Path

from jetcobot.brazo import abrir_brazo


def leer_seis(valores):
    if valores is None or len(valores) != 6:
        raise RuntimeError("Lectura incompleta")

    if not all(math.isfinite(v) for v in valores):
        raise RuntimeError("Lectura no valida")

    return valores


def main():
    p = argparse.ArgumentParser(description=__doc__)

    p.add_argument("--joint", type=int,
                   choices=range(1, 7), required=True)

    p.add_argument("--delta", type=float, required=True)
    p.add_argument("--velocidad", type=int, default=5)
    p.add_argument("--zona-segura", action="store_true")
    p.add_argument("--salida", type=Path, required=True)

    args = p.parse_args()

    if not args.zona_segura:
        p.error("Se requiere --zona-segura")

    if not math.isfinite(args.delta) or not 1 <= abs(args.delta) <= 2:
        p.error("Desplazamiento experimental limitado a 1-2 grados")

    if not 1 <= args.velocidad <= 10:
        p.error("Velocidad experimental limitada a 10")

    if args.salida.exists():
        p.error("El registro ya existe")

    datos = json.loads(
        Path("configuracion/jetcobot.json").read_text()
    )

    limites = datos["limites_articulares_deg"]
    brazo = abrir_brazo(datos)
    orden_enviada = False

    try:
        if brazo.mc.is_all_servo_enable() != 1:
            raise RuntimeError("Servos no habilitados")

        if brazo.mc.is_moving() != 0:
            raise RuntimeError("Brazo no esta en reposo")

        if brazo.mc.is_gripper_moving() != 0:
            raise RuntimeError("Pinza no esta en reposo")

        pinza = brazo.leer_pinza()

        if pinza is None or not 95 <= pinza <= 100:
            raise RuntimeError("Pinza abierta no confirmada")

        q0 = leer_seis(brazo.leer_angulos())
        c0 = leer_seis(brazo.leer_coords())

        objetivo = q0.copy()
        i = args.joint - 1
        objetivo[i] = round(q0[i] + args.delta, 2)

        for j, valor in enumerate(objetivo):
            inferior, superior = limites[j]

            if not inferior + 5 <= valor <= superior - 5:
                raise RuntimeError("Margen articular insuficiente")

        print("Articulaciones iniciales:", q0)
        print("Coordenadas iniciales:", c0)
        print("Articulacion seleccionada:", args.joint)
        print("Objetivo:", objetivo)
        print("Velocidad:", args.velocidad)

        if input("Trayectoria despejada y autorizada [SI/no]: ").strip() != "SI":
            raise RuntimeError("Ensayo cancelado")

        if brazo.mc.is_moving() != 0:
            raise RuntimeError("Brazo en movimiento")

        if brazo.mc.is_all_servo_enable() != 1:
            raise RuntimeError("Servos no habilitados")

        actual = leer_seis(brazo.leer_angulos())

        if max(abs(a-b) for a,b in zip(actual,q0)) > 0.5:
            raise RuntimeError("La posicion inicial cambio")

        inicio = time.monotonic()
        orden_enviada = True

        brazo.mc.send_angle(
            args.joint, objetivo[i], args.velocidad
        )

        estables = 0
        muestras = []
        llegada_en_plazo = False
        time.sleep(0.3)

        while time.monotonic() - inicio < 5:

            q = leer_seis(brazo.leer_angulos())
            mov = brazo.mc.is_moving()

            if mov not in (0, 1):
                raise RuntimeError("Estado de movimiento invalido")

            error = abs(q[i] - objetivo[i])

            otros = max(
                abs(q[j] - q0[j])
                for j in range(6) if j != i
            )

            print("Angulos:", q,
                  "Error:", round(error, 3),
                  "Movimiento:", mov)

            muestras.append({
                "tiempo_s": time.monotonic() - inicio,
                "angulos": q,
                "movimiento": mov
            })

            if otros > 1:
                raise RuntimeError("Movimiento inesperado en otros joints")

            if mov == 0 and error <= 0.5:
                estables += 1
            else:
                estables = 0

            if estables >= 2:
                llegada_en_plazo = True
                break

            time.sleep(0.2)

        else:
            print("Llegada fuera de tolerancia o plazo")

            parcial = {
                "ensayo": "J05",
                "joint": args.joint,
                "velocidad": args.velocidad,
                "delta_solicitado_deg": args.delta,
                "tolerancia_deg": 0.5,
                "llegada_confirmada": False,
                "motivo": "Plazo agotado",
                "angulos_iniciales": q0,
                "angulos_objetivo": objetivo,
                "coords_iniciales": c0,
                "ultima_muestra_antes_de_parar": (
                    muestras[-1] if muestras else None
                ),
                "muestras": muestras,
                "coords_finales": None,
                "confirmacion_visual": None
            }

            try:
                brazo.detener()
                orden_enviada = False
            finally:
                args.salida.parent.mkdir(
                    parents=True, exist_ok=True
                )

                with args.salida.open(
                    "x", encoding="utf-8"
                ) as f:
                    json.dump(
                        parcial, f,
                        indent=2,
                        ensure_ascii=False
                    )

                print("Registro parcial:", args.salida)

            raise RuntimeError(
                "Fuera de tolerancia; muestras guardadas"
            )

        duracion = time.monotonic() - inicio
        qf = leer_seis(brazo.leer_angulos())
        cf = leer_seis(brazo.leer_coords())

        if brazo.mc.is_moving() != 0:
            raise RuntimeError("Reposo final no confirmado")

        llegada_confirmada = (
            llegada_en_plazo
            and abs(qf[i] - objetivo[i]) <= 0.5
            and max(abs(qf[j] - q0[j])
                    for j in range(6) if j != i) <= 1
        )

        orden_enviada = False

        print("Articulaciones finales:", qf)
        print("Coordenadas finales:", cf)
        print("Tiempo observado:", round(duracion, 3))

        resultado = {
            "ensayo": "J05",
            "llegada_confirmada": llegada_confirmada,
            "tolerancia_deg": 0.5,
            "joint": args.joint,
            "delta_solicitado_deg": args.delta,
            "velocidad": args.velocidad,
            "angulos_iniciales": q0,
            "angulos_objetivo": objetivo,
            "angulos_finales": qf,
            "coords_iniciales": c0,
            "coords_finales": cf,
            "delta_real_deg": qf[i] - q0[i],
            "error_final_deg": abs(qf[i] - objetivo[i]),
            "duracion_observada_s": duracion,
            "muestras": muestras
        }

    finally:
        try:
            if orden_enviada:
                brazo.detener()
        finally:
            brazo.mc.close()

    resultado["confirmacion_visual"] = (
        input("Movimiento esperado confirmado visualmente [SI/no]: ")
        .strip() == "SI"
    )

    args.salida.parent.mkdir(parents=True, exist_ok=True)

    with args.salida.open("x", encoding="utf-8") as f:
        json.dump(resultado, f, indent=2, ensure_ascii=False)

    print("Registro:", args.salida)
    print("Llegada confirmada:", llegada_confirmada)
    if not llegada_confirmada:
        raise RuntimeError("Fuera de tolerancia; datos guardados")

    if not resultado["confirmacion_visual"]:
        raise RuntimeError("Movimiento no confirmado visualmente")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyboardInterrupt) as e:
        raise SystemExit("Ensayo interrumpido: " + str(e))
