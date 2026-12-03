"""Panel web local del JetCobot (EQ01): lectura en vivo, articulaciones, pinza y paro.

  python -m jetcobot.panel --simulado                 # sin brazo, para probar el panel
  python -m jetcobot.panel --zona-segura              # brazo real por jetcobot.json

Diseño propio con la biblioteca estándar; sin dependencias externas. Escucha solo en 127.0.0.1 salvo --host.
Todas las llamadas exigen el token de esta ejecución (se imprime en la URL). Mover exige "armar" (confirmación
explícita, caduca a los 120 s y tras cualquier error); PARAR funciona siempre. Límites: pasos de 1–10°, velocidad
hasta TOPE_VELOCIDAD, poses guardadas ("Ir" con salto máximo TOPE_IR por articulación), margen a los límites articulares, un movimiento a la vez. No suelta torque ni mueve por
coordenadas: eso exige un procedimiento aprobado y el área de trabajo medida.
"""
import argparse
import json
import math
import re
import secrets
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Lock, Thread
from time import monotonic, sleep
from urllib.parse import parse_qs, urlparse

from jetcobot.brazo import BrazoPyMyCobot, abrir_brazo

ARMADO_S, TOPE_VELOCIDAD, TOPE_PASO, MARGEN, TOPE_IR = 120., 10, 10., 5., 45.
NOMBRE = re.compile(r"[\w .-]{1,32}")
HTML = Path(__file__).with_name("panel.html")


class ErrorPanel(Exception):
    """Orden rechazada: el mensaje se muestra al operador."""


class Panel:
    def __init__(self, brazo, datos, simulado, reloj=monotonic, ruta_poses=None):
        self.brazo, self.datos, self.simulado, self.reloj = brazo, datos, simulado, reloj
        self.ruta_poses, self.registro = ruta_poses, deque(maxlen=200)
        self.poses = {}
        if ruta_poses and Path(ruta_poses).is_file():
            self.poses = json.loads(Path(ruta_poses).read_text(encoding="utf-8"))
        self.limites = datos["limites_articulares_deg"]
        self.pinza_cfg = datos.get("pinza", {})
        self._armado_hasta, self._envio, self._lock = 0., -1e9, Lock()

    def armado(self):
        return self.reloj() < self._armado_hasta

    def estado(self):
        with self._lock:
            b = self.brazo
            return {"simulado": self.simulado, "armado": self.armado(), "armado_restante_s": max(0., self._armado_hasta - self.reloj()),
                    "angulos": b.leer_angulos(), "coords": b.leer_coords(), "pinza": b.leer_pinza(),
                    "moviendo": b.en_movimiento(), "pinza_moviendo": b.pinza_en_movimiento(), "limites": self.limites,
                    "tope_velocidad": TOPE_VELOCIDAD, "tope_paso": TOPE_PASO, "tope_ir": TOPE_IR,
                    "poses": self.poses, "registro": list(self.registro),
                    "pinza_lista": all(self.pinza_cfg.get(k) is not None for k in ("orden_abrir", "orden_cerrar", "velocidad"))}

    def anotar(self, texto):
        self.registro.append((datetime.now().strftime("%H:%M:%S"), texto))

    def armar(self, confirmo):
        if confirmo is not True:
            raise ErrorPanel("Confirmar que la trayectoria está despejada y autorizada")
        self._armado_hasta = self.reloj() + ARMADO_S
        self.anotar("Armado")

    def desarmar(self):
        self._armado_hasta = 0.

    def parar(self):
        self.desarmar()
        self.brazo.detener()
        self.anotar("PARO")

    def _exigir_listo(self):
        if not self.armado():
            raise ErrorPanel("Panel sin armar")
        if self.reloj() - self._envio < .5 or self.brazo.en_movimiento() is not False or self.brazo.pinza_en_movimiento() is not False:
            raise ErrorPanel("El brazo o la pinza siguen en movimiento (o no hay lectura)")

    def _fallo(self, mensaje):
        self.desarmar()
        self.anotar(f"Error: {mensaje}")
        raise ErrorPanel(mensaje)

    def mover_articulacion(self, joint, delta, velocidad):
        if (type(joint) is not int or not 1 <= joint <= 6 or type(delta) not in (int, float) or type(velocidad) is not int
                or not math.isfinite(delta) or not 1 <= abs(delta) <= TOPE_PASO or not 1 <= velocidad <= TOPE_VELOCIDAD):
            raise ErrorPanel(f"Articulación 1–6, paso 1–{TOPE_PASO:g}° y velocidad 1–{TOPE_VELOCIDAD}")
        with self._lock:
            self._exigir_listo()
            q = self.brazo.leer_angulos()
            if q is None:
                self._fallo("Sin lectura de ángulos")
            objetivo = q[joint - 1] + delta
            inferior, superior = self.limites[joint - 1]
            if not inferior + MARGEN <= objetivo <= superior - MARGEN:
                raise ErrorPanel(f"J{joint} quedaría en {objetivo:.1f}°, fuera del margen de {MARGEN:g}° a sus límites")
            self.brazo.mc.send_angle(joint, round(objetivo, 2), velocidad)
            self._envio = self.reloj()
            self.anotar(f"J{joint} {delta:+g}° → {objetivo:.1f}° (v{velocidad})")
        return {"objetivo": objetivo}

    def guardar_pose(self, nombre):
        if not isinstance(nombre, str) or not NOMBRE.fullmatch(nombre):
            raise ErrorPanel("Nombre de pose: 1–32 letras, números, espacio, punto o guion")
        with self._lock:
            q = self.brazo.leer_angulos()
            if q is None or not all(math.isfinite(v) for v in q):
                raise ErrorPanel("Sin lectura de ángulos")
            self.poses[nombre] = [round(v, 2) for v in q]
            if self.ruta_poses:
                ruta = Path(self.ruta_poses)
                ruta.parent.mkdir(parents=True, exist_ok=True)
                tmp = ruta.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.poses, indent=2, ensure_ascii=False), encoding="utf-8")
                tmp.replace(ruta)
            self.anotar(f"Pose guardada: {nombre}")

    def ir_pose(self, nombre, velocidad):
        if nombre not in self.poses or type(velocidad) is not int or not 1 <= velocidad <= TOPE_VELOCIDAD:
            raise ErrorPanel(f"Pose desconocida o velocidad fuera de 1–{TOPE_VELOCIDAD}")
        objetivo = self.poses[nombre]
        with self._lock:
            self._exigir_listo()
            q = self.brazo.leer_angulos()
            if q is None:
                self._fallo("Sin lectura de ángulos")
            for j, (v, a, (inf, sup)) in enumerate(zip(objetivo, q, self.limites), 1):
                if not inf + MARGEN <= v <= sup - MARGEN:
                    raise ErrorPanel(f"La pose deja J{j} en {v:.1f}°, fuera del margen de {MARGEN:g}° a sus límites")
                if abs(v - a) > TOPE_IR:
                    raise ErrorPanel(f"J{j} tendría que moverse {abs(v - a):.0f}° (tope {TOPE_IR:g}°): guardar una pose intermedia")
            self.brazo.mc.send_angles(list(objetivo), velocidad)
            self._envio = self.reloj()
            self.anotar(f"Ir a «{nombre}» (v{velocidad})")

    def pinza(self, accion):
        if accion not in ("abrir", "cerrar"):
            raise ErrorPanel("Acción de pinza inválida")
        c = self.pinza_cfg
        valor, velocidad = c.get("orden_abrir" if accion == "abrir" else "orden_cerrar"), c.get("velocidad")
        if valor is None or velocidad is None:
            raise ErrorPanel("Completar pinza.orden_abrir, pinza.orden_cerrar y pinza.velocidad en jetcobot.json")
        with self._lock:
            self._exigir_listo()
            self.brazo.enviar_pinza(valor, velocidad)
            self._envio = self.reloj()
            self.anotar(f"Pinza: {accion}")


class Camara:
    """Vídeo en vivo de una fuente de OpenCV (índice, archivo o URL). Solo muestra: no detecta ni decide nada."""
    def __init__(self, fuente, abrir=None, intervalo_s=.1):
        self.fuente = int(fuente) if str(fuente).isdigit() else fuente
        self.abrir, self.intervalo = abrir or self._abrir_cv2, intervalo_s
        self.jpeg, self.error, self.parar, self._t = None, None, Event(), 0.
        self.hilo = Thread(target=self._bucle, daemon=True)

    def _abrir_cv2(self, fuente):
        import cv2
        cap = cv2.VideoCapture(fuente)

        class Envoltura:
            def read(_):
                ok, img = cap.read()
                if not ok:
                    return None
                ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 70])
                return buf.tobytes() if ok else None

            def close(_):
                cap.release()
        return Envoltura() if cap.isOpened() else None

    def iniciar(self):
        self.hilo.start()
        return self

    def _bucle(self):
        while not self.parar.is_set():
            try:
                cap = self.abrir(self.fuente)
            except ImportError:
                self.error = "Instalar opencv (requirements-vision.txt)"
                return
            if cap is None:
                self.error = "No se pudo abrir la cámara"
                self.parar.wait(2.)
                continue
            while not self.parar.is_set():
                try:
                    jpeg = cap.read()
                except Exception as e:
                    jpeg, self.error = None, f"Lectura fallida: {e}"
                if jpeg is None:
                    self.jpeg, self.error = None, self.error or "Sin imagen"
                    break
                self.jpeg, self.error, self._t = jpeg, None, monotonic()
                self.parar.wait(self.intervalo)
            cap.close()
            self.parar.wait(1.)

    def estado(self):
        return {"activa": self.jpeg is not None and monotonic() - self._t < 3., "error": self.error}

    def detener(self):
        self.parar.set()


class McSimulado:
    """Lo mínimo de pymycobot para probar el panel sin brazo: 20 °/s por articulación y pinza instantánea."""
    def __init__(self, reloj=monotonic):
        self.reloj, self._t, self._dest, self._origen, self._g = reloj, 0., [0.] * 6, [0.] * 6, 100.

    def _ahora(self):
        d = max(abs(a - b) for a, b in zip(self._dest, self._origen))
        f = (self.reloj() - self._t) * 20 / d if d else 1.
        return list(self._dest) if f >= 1 else [o + (a - o) * f for o, a in zip(self._origen, self._dest)]

    def get_angles(self):
        return self._ahora()

    def get_coords(self):
        return [round(v, 1) for v in (*(100 + 5 * a for a in self._ahora()[:3]), 0, 0, 0)]

    def is_moving(self):
        return int(self._ahora() != self._dest)

    def send_angle(self, j, a, v):
        self._origen, self._t = self._ahora(), self.reloj()
        self._dest = list(self._origen)
        self._dest[j - 1] = a

    def send_angles(self, angulos, v):
        self._origen, self._t, self._dest = self._ahora(), self.reloj(), list(angulos)

    def stop(self):
        self._dest = self._origen = self._ahora()

    def get_gripper_value(self):
        return self._g

    def set_gripper_value(self, v, s):
        self._g = v

    def is_gripper_moving(self):
        return 0


def manejador(panel, token, camara=None):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _responder(self, codigo, cuerpo, tipo="application/json"):
            datos = cuerpo.encode() if isinstance(cuerpo, str) else cuerpo
            self.send_response(codigo)
            self.send_header("Content-Type", tipo + "; charset=utf-8")
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(datos)

        def _autorizado(self, url):
            dado = self.headers.get("X-Token") or parse_qs(url.query).get("t", [""])[0]
            return secrets.compare_digest(dado, token)

        def _video(self):
            if camara is None:
                return self._responder(404, '{"error": "sin cámara"}')
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            ultimo = None
            try:
                while not camara.parar.is_set():
                    jpeg = camara.jpeg
                    if jpeg is not None and jpeg is not ultimo:
                        ultimo = jpeg
                        self.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpeg) + jpeg + b"\r\n")
                    sleep(.05)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self):
            url = urlparse(self.path)
            if not self._autorizado(url):
                return self._responder(403, '{"error": "token"}')
            if url.path == "/":
                return self._responder(200, HTML.read_text(encoding="utf-8"), "text/html")
            if url.path == "/camara.mjpg":
                return self._video()
            if url.path == "/api/estado":
                try:
                    return self._responder(200, json.dumps({**panel.estado(), "camara": camara.estado() if camara else None}))
                except Exception as e:      # lectura fallida: el panel debe seguir vivo
                    return self._responder(500, json.dumps({"error": f"Lectura fallida: {e}"}))
            self._responder(404, '{"error": "no existe"}')

        def do_POST(self):
            url = urlparse(self.path)
            if not self._autorizado(url):
                return self._responder(403, '{"error": "token"}')
            try:
                n = int(self.headers.get("Content-Length", 0))
                datos = json.loads(self.rfile.read(n) or b"{}") if 0 <= n <= 4096 else None
                if not isinstance(datos, dict):
                    raise ErrorPanel("Cuerpo inválido")
                acciones = {"/api/armar": lambda: panel.armar(datos.get("confirmo")),
                            "/api/desarmar": panel.desarmar, "/api/parar": panel.parar,
                            "/api/articulacion": lambda: panel.mover_articulacion(datos.get("joint"), datos.get("delta"), datos.get("velocidad")),
                            "/api/pinza": lambda: panel.pinza(datos.get("accion")),
                            "/api/guardar_pose": lambda: panel.guardar_pose(datos.get("nombre")),
                            "/api/ir_pose": lambda: panel.ir_pose(datos.get("nombre"), datos.get("velocidad"))}
                if url.path not in acciones:
                    return self._responder(404, '{"error": "no existe"}')
                self._responder(200, json.dumps({"ok": True, **(acciones[url.path]() or {})}))
            except (ErrorPanel, ValueError) as e:
                self._responder(400, json.dumps({"ok": False, "error": str(e)}))
            except Exception as e:
                panel.desarmar()
                self._responder(500, json.dumps({"ok": False, "error": f"Fallo del brazo: {e}"}))
    return H


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--puerto", help="puerto serie (por defecto, el de jetcobot.json)")
    p.add_argument("--baudios", type=int)
    p.add_argument("--simulado", action="store_true", help="sin brazo")
    p.add_argument("--zona-segura", action="store_true", help="exigido con brazo real: zona libre y paro a mano")
    p.add_argument("--poses", type=Path, default=Path("experimentos/poses_panel.json"))
    p.add_argument("--camara", help="fuente de vídeo opcional: índice (0), archivo o URL de la cámara que se quiera ver; solo muestra")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--web-puerto", type=int, default=8081)
    a = p.parse_args(argv)
    if not a.simulado and not a.zona_segura:
        p.error("Con brazo real se requiere --zona-segura (zona libre, paro a mano); --simulado para probar sin brazo")
    datos = json.loads(a.config.read_text(encoding="utf-8"))
    try:
        brazo = BrazoPyMyCobot(McSimulado()) if a.simulado else abrir_brazo(datos, a.puerto, a.baudios)
    except (ValueError, ImportError, OSError) as e:
        p.error(str(e))
    panel, token = Panel(brazo, datos, a.simulado, ruta_poses=a.poses), secrets.token_urlsafe(16)
    camara = Camara(a.camara).iniciar() if a.camara else None
    servidor = ThreadingHTTPServer((a.host, a.web_puerto), manejador(panel, token, camara))
    print(f"Panel {'SIMULADO' if a.simulado else 'REAL'}: http://{a.host}:{a.web_puerto}/?t={token}")
    if a.host not in ("127.0.0.1", "localhost"):
        print("ATENCIÓN: escucha fuera de este equipo; el token es la única barrera y viaja sin cifrar")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if camara:
            camara.detener()
        servidor.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
