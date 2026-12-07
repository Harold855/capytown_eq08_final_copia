#!/usr/bin/env python3
"""Hace de carro: publica una solicitud de la estación por MQTT y espera el resultado. Solo biblioteca estándar.

    python3 enviar_solicitud.py --broker 127.0.0.1 --estacion 1 [--dx 0.01 --dy 0.0 --dth 0]
"""
import argparse
import json
import socket
import struct
import time


def _s(x):
    b = x.encode() if isinstance(x, str) else x
    return struct.pack("!H", len(b)) + b


def _pkt(cab, cuerpo):
    n, largo = len(cuerpo), bytearray()
    while True:
        d, n = n % 128, n // 128
        largo.append(d | (0x80 if n else 0))
        if not n:
            break
    return bytes([cab]) + bytes(largo) + cuerpo


def _leer(sock, n):
    b = b""
    while len(b) < n:
        c = sock.recv(n - len(b))
        if not c:
            raise ConnectionError("cerrado")
        b += c
    return b


def _paquete(sock):
    cab = _leer(sock, 1)[0]
    mult, largo = 1, 0
    while True:
        d = _leer(sock, 1)[0]
        largo += (d & 127) * mult
        mult *= 128
        if not d & 128:
            break
    return cab, (_leer(sock, largo) if largo else b"")


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--broker", default="127.0.0.1")
    p.add_argument("--puerto", type=int, default=1883)
    p.add_argument("--estacion", type=int, default=1)
    p.add_argument("--equipo", type=int, default=4)
    p.add_argument("--dx", type=float, default=0.0)
    p.add_argument("--dy", type=float, default=0.0)
    p.add_argument("--dth", type=float, default=0.0)
    p.add_argument("--pieza", default=None)
    p.add_argument("--espera-s", type=float, default=60.0)
    a = p.parse_args()
    base = f"granprix/estacion/{a.estacion}"
    s = socket.create_connection((a.broker, a.puerto), timeout=5)
    s.sendall(_pkt(0x10, _s("MQTT") + bytes([4, 2]) + struct.pack("!H", 30) + _s("carro_prueba")))
    _paquete(s)  # CONNACK
    s.sendall(_pkt(0x82, struct.pack("!H", 1) + _s(f"{base}/resultado") + b"\x01"))
    s.sendall(_pkt(0x82, struct.pack("!H", 2) + _s(f"{base}/estado") + b"\x01"))
    t0, esperado = time.time(), None
    # espera a ver la estación en ESPERANDO (el estado va retenido)
    s.settimeout(1.0)
    estado = None
    while time.time() - t0 < 10 and estado != "ESPERANDO":
        try:
            cab, cuerpo = _paquete(s)
        except socket.timeout:
            continue
        if cab >> 4 == 3:
            n = struct.unpack_from("!H", cuerpo, 0)[0]
            if cuerpo[2:2 + n].decode().endswith("/estado"):
                estado = json.loads(cuerpo[2 + n + (2 if (cab >> 1) & 3 else 0):].decode()).get("estado")
                print("estado de la estación:", estado)
    if estado != "ESPERANDO":
        print("La estación no está en ESPERANDO; no envío la solicitud.")
        return 1
    msg = {"v": 1, "ts": round(time.time(), 3), "equipo": a.equipo, "dock": a.estacion,
           "pose": {"dx": a.dx, "dy": a.dy, "dth": a.dth}, "pieza_trae": a.pieza}
    s.sendall(_pkt(0x30, _s(f"{base}/solicitud") + json.dumps(msg).encode()))
    print("solicitud enviada:", msg["pose"])
    t1 = time.time()
    while time.time() - t1 < a.espera_s:
        try:
            cab, cuerpo = _paquete(s)
        except socket.timeout:
            continue
        if cab >> 4 == 3:
            n = struct.unpack_from("!H", cuerpo, 0)[0]
            topico = cuerpo[2:2 + n].decode()
            carga = cuerpo[2 + n + (2 if (cab >> 1) & 3 else 0):].decode()
            if topico.endswith("/resultado"):
                print("resultado tras %.1f s:" % (time.time() - t1), carga)
                return 0 if json.loads(carga).get("ok") else 2
    print("sin resultado en", a.espera_s, "s")
    return 3


if __name__ == "__main__":
    raise SystemExit(main())
