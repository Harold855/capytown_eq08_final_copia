"""Adquisición experimental de pinza - GranPrix EQ01."""

import argparse
import csv
import json
import math
import os
import time
from pathlib import Path

from jetcobot.brazo import abrir_brazo
from jetcobot.calibrar_pinza import CAMPOS, ESTADOS


def leer_valor(brazo):
    valor = brazo.leer_pinza()

    if valor is None or not math.isfinite(valor):
        raise RuntimeError("Lectura de pinza invalida")

    if not 0 <= valor <= 100:
        raise RuntimeError("Lectura fuera de rango")

    return valor


def comprobar_reposo(brazo):
    if brazo.mc.is_moving() != 0:
        raise RuntimeError("Estado del brazo no seguro")

    if brazo.mc.is_gripper_moving() != 0:
        raise RuntimeError("Pinza en movimiento o estado desconocido")


def confirmar(mensaje):
    if input(mensaje + " [SI/no]: ").strip() != "SI":
        raise RuntimeError("Ensayo cancelado")


def medir(brazo, consigna, velocidad, plazo):
    comprobar_reposo(brazo)

    inicial = leer_valor(brazo)
    print("Lectura inicial:", inicial)

    confirmar("Zona despejada y accionamiento autorizado")
    comprobar_reposo(brazo)

    inicio = time.monotonic()
    brazo.enviar_pinza(consigna, velocidad)

    anterior = None
    estables = 0
    time.sleep(0.5)

    while time.monotonic() - inicio < plazo:
        valor = leer_valor(brazo)
        movimiento = brazo.mc.is_gripper_moving()

        if movimiento not in (0, 1):
            raise RuntimeError("Estado de pinza desconocido")

        if brazo.mc.is_moving() != 0:
            raise RuntimeError("Movimiento articular inesperado")

        print("Lectura:", valor, "Movimiento:", movimiento)

        if movimiento == 0 and anterior is not None:
            if abs(valor - anterior) <= 1:
                estables += 1
            else:
                estables = 0
        else:
            estables = 0

        anterior = valor

        if estables >= 2:
            if abs(valor - inicial) < 2:
                raise RuntimeError("Cambio de lectura no confirmado")

            return valor, time.monotonic() - inicio

        time.sleep(0.2)

    raise RuntimeError("Estabilizacion no confirmada")


def main():
    p = argparse.ArgumentParser(description=__doc__)

    p.add_argument("--estado", choices=ESTADOS, required=True)
    p.add_argument("--rep", type=int, choices=range(1, 6))
    p.add_argument("--consigna", type=int, required=True)
    p.add_argument("--velocidad", type=int, default=10)
    p.add_argument("--guardar", action="store_true")
    p.add_argument("--zona-segura", action="store_true")

    args = p.parse_args()

    if not args.zona_segura:
        p.error("Se requiere --zona-segura")

    if not 0 <= args.consigna <= 100:
        p.error("Consigna fuera de rango")

    if not 1 <= args.velocidad <= 10:
        p.error("Velocidad experimental limitada a 10")

    ruta = Path("experimentos/jetcobot/J09_J11_pinza.csv")

    if args.guardar:
        if args.rep is None:
            p.error("Indicar --rep para guardar")

        with ruta.open(newline="", encoding="utf-8") as f:
            filas = list(csv.DictReader(f))

        candidatas = [
            r for r in filas
            if r["estado"] == args.estado
            and int(r["repeticion"]) == args.rep
        ]

        if len(candidatas) != 1:
            p.error("Registro experimental no encontrado")

        fila = candidatas[0]

        if any(fila.get(k) for k in CAMPOS[2:]):
            p.error("El registro ya contiene datos")

    datos = json.loads(
        Path("configuracion/jetcobot.json").read_text()
    )

    print("Estado:", args.estado)
    print("Consigna:", args.consigna)
    print("Velocidad:", args.velocidad)

    brazo = abrir_brazo(datos)

    try:
        valor, duracion = medir(
            brazo,
            args.consigna,
            args.velocidad,
            plazo=5.0
        )

        print("Lectura final:", valor)
        print("Tiempo observado:", round(duracion, 3))

    finally:
        brazo.mc.close()

    confirmar("Estado fisico esperado confirmado visualmente")

    if args.guardar:
        fila.update({
            "consigna": args.consigna,
            "velocidad": args.velocidad,
            "lectura": valor,
            "duracion_s": round(duracion, 3),
            "observacion_confirmada": "si"
        })

        temporal = ruta.with_suffix(".csv.tmp")

        with temporal.open(
            "x", newline="", encoding="utf-8"
        ) as f:
            w = csv.DictWriter(f, fieldnames=CAMPOS)
            w.writeheader()
            w.writerows(filas)

        os.replace(temporal, ruta)
        print("Medicion guardada:", ruta)

    else:
        print("Ensayo exploratorio: no guardado")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, KeyboardInterrupt) as e:
        raise SystemExit("Ensayo interrumpido: " + str(e))
