"""Cliente MQTT 3.1.1 mínimo (solo biblioteca estándar) para la estación del brazo."""
import json
import socket
import struct
import threading
import time


def _s(x):
    """Cadena MQTT: 2 bytes de largo y el texto."""
    b = x.encode() if isinstance(x, str) else x
    return struct.pack("!H", len(b)) + b


def _pkt(cab, cuerpo):
    """Paquete con cabecera y largo restante en formato MQTT."""
    n, largo = len(cuerpo), bytearray()
    while True:
        d, n = n % 128, n // 128
        largo.append(d | (0x80 if n else 0))
        if not n:
            break
    return bytes([cab]) + bytes(largo) + cuerpo


class ClienteMQTT:
    """Conecta, se suscribe, publica JSON y reconecta solo si se cae el broker."""

    def __init__(self, host, puerto, id_cliente, al_mensaje, voluntad=None, usuario=None, clave=None):
        self.host, self.puerto, self.id = host, puerto, id_cliente
        self.cb, self.voluntad, self.usuario, self.clave = al_mensaje, voluntad, usuario, clave
        self.sock = None
        self.subs = []
        self.lock = threading.Lock()
        self.pid = 0
        self.vivo = True
        self.conectado = threading.Event()

    def suscribir(self, filtro):
        self.subs.append(filtro)

    def _enviar(self, datos):
        with self.lock:
            if self.sock is None:
                raise OSError("sin conexión")
            self.sock.sendall(datos)

    def _leer(self, n):
        b = b""
        while len(b) < n:
            c = self.sock.recv(n - len(b))
            if not c:
                raise ConnectionError("cerrado")
            b += c
        return b

    def _conectar(self):
        self.sock = socket.create_connection((self.host, self.puerto), timeout=5)
        self.sock.settimeout(None)
        banderas, cuerpo = 0x02, b""
        if self.voluntad:
            topico, carga = self.voluntad
            banderas |= 0x04 | 0x20 | (1 << 3)  # voluntad, retenida, QoS 1
            cuerpo += _s(topico) + _s(json.dumps(carga))
        if self.usuario:
            banderas |= 0x80
            cuerpo += _s(self.usuario)
            if self.clave:
                banderas |= 0x40
                cuerpo += _s(self.clave)
        self.sock.sendall(_pkt(0x10, _s("MQTT") + bytes([4, banderas]) + struct.pack("!H", 30) + _s(self.id) + cuerpo))
        cab = self._leer(1)[0]
        d = self._leer(self._leer(1)[0])
        if cab >> 4 != 2 or d[1] != 0:
            raise ConnectionError("el broker rechazó la conexión")
        for f in self.subs:
            self.pid += 1
            self._enviar(_pkt(0x82, struct.pack("!H", self.pid) + _s(f) + b"\x01"))
        self.conectado.set()

    def publicar(self, topico, msg, qos=0, retener=False):
        """Publica un diccionario como JSON. Devuelve False si no hay conexión."""
        cuerpo = _s(topico)
        if qos:
            self.pid = self.pid % 65535 + 1
            cuerpo += struct.pack("!H", self.pid)
        try:
            self._enviar(_pkt(0x30 | (qos << 1) | int(retener), cuerpo + json.dumps(msg).encode()))
            return True
        except OSError:
            return False

    def correr(self):
        """Bucle de lectura. Bloquea; se lanza en un hilo."""
        ultimo_ping = time.time()
        while self.vivo:
            try:
                self._conectar()
                self.sock.settimeout(1.0)
                while self.vivo:
                    try:
                        cab = self._leer(1)[0]
                    except socket.timeout:
                        if time.time() - ultimo_ping > 15:
                            self._enviar(_pkt(0xC0, b""))
                            ultimo_ping = time.time()
                        continue
                    mult, largo = 1, 0
                    while True:
                        d = self._leer(1)[0]
                        largo += (d & 127) * mult
                        mult *= 128
                        if not d & 128:
                            break
                    cuerpo = self._leer(largo) if largo else b""
                    if cab >> 4 == 3:  # PUBLISH
                        qos = (cab >> 1) & 3
                        n = struct.unpack_from("!H", cuerpo, 0)[0]
                        topico = cuerpo[2:2 + n].decode()
                        i = 2 + n
                        if qos:
                            self._enviar(_pkt(0x40, cuerpo[i:i + 2]))  # PUBACK
                            i += 2
                        try:
                            self.cb(topico, json.loads(cuerpo[i:].decode()))
                        except (ValueError, UnicodeDecodeError):
                            pass
            except (OSError, ConnectionError):
                self.conectado.clear()
                with self.lock:
                    if self.sock is not None:
                        try:
                            self.sock.close()
                        except OSError:
                            pass
                    self.sock = None
                if self.vivo:
                    time.sleep(2)

    def cerrar(self):
        self.vivo = False
        try:
            self._enviar(_pkt(0xE0, b""))
        except OSError:
            pass
