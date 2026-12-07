"""Consola web de laboratorio (solo 127.0.0.1 + token): estado, PARO, articulaciones, pinza, poses y J12 paso a paso, con exportación CSV."""
import argparse
import csv  # exportación del registro a CSV
import io  # io.StringIO: arma el CSV en memoria
import json
import math
import secrets  # token aleatorio y comparación en tiempo constante
from collections import deque  # deque: registro de la sesión con tamaño máximo
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # servidor HTTP de la biblioteca estándar (sin dependencias)
from pathlib import Path
from threading import Event, Lock  # Event: señal de PARO; Lock: un solo comando a la vez sobre el puerto serie
from time import monotonic, sleep
from urllib.parse import parse_qs, urlparse  # lee la ruta y el token de la URL

from jetcobot import control_articular as ca  # mover una articulación y comprobaciones previas
from jetcobot import ensayo_pinza as ep  # medir la pinza (lectura y tiempo mecánico)
from jetcobot import pick_place_tablero as ppt  # dry-run y guion de J12
from jetcobot.brazo import BrazoPyMyCobot, abrir_brazo
from jetcobot.ensenar_poses import escribir as escribir_json  # guardado atómico del JSON de poses

# Armado caduca a los 120 s; velocidad máx. 10; paso máx. 10°.
ARMADO_S, TOPE_VELOCIDAD, TOPE_PASO = 120., 10, 10.
# página que sirve la consola
HTML = Path(__file__).with_name("consola.html")
# Columnas del CSV exportado (registro_N.csv).
COLUMNAS_CSV = ("hora_reloj_jetson", "tipo", "orden", "articulacion", "delta_deg", "velocidad", "pedido_deg", "final_deg", "error_deg",
                "consigna", "lectura", "t_mecanico_s", "pose", "paso", "texto")


# Antepone ' a textos que empiezan con = + - @ para que Excel no los trate como fórmula.
def _celda(valor):
    """Evita que una hoja de cálculo interprete el texto como fórmula."""
    if valor is None:
        return ""
    if isinstance(valor, str) and valor[:1] in ("=", "+", "-", "@"):
        return "'" + valor
    return valor


# Error de validación: se muestra al operador y no mueve nada.
class ErrorConsola(Exception):
    """Orden rechazada antes de enviar nada al brazo: el mensaje se muestra al operador."""


# Se lanza si el operador pulsa PARO a mitad de un movimiento.
class Parada(RuntimeError):
    """El operador pulsó PARO durante un movimiento."""


# Envoltorio del brazo: tras PARO, la siguiente lectura lanza Parada y quien mueve ordena stop().
class BrazoInterrumpible:
    """Envuelve el brazo: si se pidió PARO, la siguiente lectura lanza Parada (y quien mueve ordena stop())."""
    def __init__(self, brazo, parar):
        self._b, self._parar = brazo, parar

    def __getattr__(self, nombre):
        return getattr(self._b, nombre)

    def _vigilar(self):
        if self._parar.is_set():
            raise Parada("Paro solicitado por el operador")

    def leer_angulos(self):
        self._vigilar()
        return self._b.leer_angulos()

    def leer_pinza(self):
        self._vigilar()
        return self._b.leer_pinza()

    def leer_coords(self):
        self._vigilar()
        return self._b.leer_coords()


# Mueve las 6 articulaciones a la vez (send_angles) y espera a que queden quietas; ante fallo ordena stop().
def mover_angulos(brazo, objetivo, velocidad, plazo=20., reloj=monotonic, esperar=sleep, periodo=0., estables=3,
                  tol_estable=.1):
    """send_angles y muestreo hasta quedar quieto. Devuelve los ángulos finales; ante cualquier fallo ordena stop()."""
    q0 = ca.leer_seis(brazo.leer_angulos())
    if max(abs(a - b) for a, b in zip(q0, objetivo)) < .3:
        return q0
    t0 = reloj()
    brazo.mc.send_angles([round(float(v), 2) for v in objetivo], int(velocidad))
    inicio, racha = False, []
    try:
        while reloj() - t0 < plazo:
            q = ca.leer_seis(brazo.leer_angulos())
            mov = brazo.mc.is_moving()
            if mov not in (0, 1):
                raise RuntimeError("Estado de movimiento inválido")
            if not inicio and (mov == 1 or max(abs(a - b) for a, b in zip(q, q0)) > tol_estable):
                inicio = True
            if mov == 0 and inicio:
                racha = racha + [q] if racha and max(abs(a - b) for a, b in zip(q, racha[0])) <= tol_estable else [q]
            else:
                racha = []
            if len(racha) >= estables:
                return q
            esperar(periodo)
    except BaseException:
        brazo.detener()
        raise
    brazo.detener()
    raise RuntimeError("El brazo no quedó quieto dentro del plazo")


# Estado y órdenes de la consola; la usa el servidor HTTP (manejador).
class Consola:
    # tolerancia_llegada: ° aceptados en J12 (sale de J06); salto_max: ° máx. entre poses de J12.
    def __init__(self, brazo, config, poses, ruta_poses, tolerancia_llegada=None, simulado=False, reloj=monotonic,
                 esperar=sleep, ruta_registro=None, salto_max=ppt.SALTO_MAX_DEG):
        self.parar_evento = Event()  # se activa con PARO
        self.brazo = BrazoInterrumpible(brazo, self.parar_evento)
        self.config, self.poses, self.ruta_poses = config, poses, ruta_poses
        self.limites = config["limites_articulares_deg"]
        self.tolerancia, self.simulado, self.reloj, self.esperar = tolerancia_llegada, simulado, reloj, esperar
        self.ruta_registro, self.registro = ruta_registro, deque(maxlen=5000)
        self._lock, self._armado_hasta, self.ocupado = Lock(), 0., None
        self.ultimo, self.paso_j12, self.esperando_agarre, self.ultima_pinza = {}, 0, False, None
        self.salto_max, self._ultima_lectura = salto_max, -1e9

    # ---------------------------------------------------------------- estado y registro
    # Añade una línea al registro y al archivo .jsonl; `datos` alimenta las columnas del CSV.
    def anotar(self, texto, tipo="info", **datos):
        """Una línea del registro. `datos` (orden, articulacion, pedido_deg, final_deg, ...) alimenta las columnas del CSV."""
        fila = {"hora": datetime.now().strftime("%H:%M:%S"), "tipo": tipo, "texto": texto, **datos}
        self.registro.append(fila)
        if self.ruta_registro:
            with open(self.ruta_registro, "a", encoding="utf-8") as f:
                f.write(json.dumps(fila, ensure_ascii=False) + "\n")

    # ¿Sigue vigente el armado (120 s)?
    def armado(self):
        return self.reloj() < self._armado_hasta

    # Lee el brazo (como mucho cada 0,35 s y sin bloquear una orden) y arma el JSON que pinta la página.
    def estado(self):
        if self.reloj() - self._ultima_lectura >= .35 and self._lock.acquire(blocking=False):
            try:
                self._ultima_lectura = self.reloj()
                b = self.brazo._b
                self.ultimo = {"angulos": b.leer_angulos(), "coords": b.leer_coords(), "pinza": b.leer_pinza(),
                               "moviendo": b.en_movimiento(), "pinza_moviendo": b.pinza_en_movimiento()}
            except Exception as e:            # una lectura fallida no tumba la página
                self.ultimo = {**self.ultimo, "error_lectura": str(e)}
            finally:
                self._lock.release()
        errores, pendientes, pasos, _ = ppt.revisar(self.poses, self.limites, self.salto_max)
        pinza = self.config.get("pinza", {})
        return {**self.ultimo, "simulado": self.simulado, "armado": self.armado(),
                "armado_restante_s": round(max(0., self._armado_hasta - self.reloj()), 1), "ocupado": self.ocupado,
                "limites": self.limites, "tope_paso": TOPE_PASO, "tope_velocidad": TOPE_VELOCIDAD,
                "poses": {n: self.poses["poses"].get(n) for n in ppt.ORDEN},
                "j12": {"salto_max": self.salto_max, "errores": errores, "pendientes": pendientes, "pasos": pasos, "siguiente": self.paso_j12,
                        "esperando_agarre": self.esperando_agarre, "tolerancia_llegada": self.tolerancia,
                        "agarre_automatico": pinza.get("con_pieza") is not None and pinza.get("tolerancia") is not None},
                "ultima_pinza": self.ultima_pinza, "registro": list(self.registro)}

    # ---------------------------------------------------------------- exportar
    # Genera registro_N.csv con N libre (1, 2, 3...) y lo guarda junto al registro.
    def exportar_csv(self):
        """(nombre, texto): el registro de la sesión como CSV `registro_N.csv`; se guarda también junto al registro, sin sobrescribir."""
        carpeta = Path(self.ruta_registro).parent if self.ruta_registro else None
        n = 1
        while carpeta is not None and (carpeta / f"registro_{n}.csv").exists():
            n += 1
        if carpeta is None:
            n = self._exportaciones = getattr(self, "_exportaciones", 0) + 1
        salida = io.StringIO()
        w = csv.DictWriter(salida, fieldnames=("n",) + COLUMNAS_CSV, extrasaction="ignore")
        w.writeheader()
        for i, fila in enumerate(self.registro, 1):
            w.writerow({"n": i, "hora_reloj_jetson": fila.get("hora"), **{k: _celda(fila.get(k)) for k in COLUMNAS_CSV[1:]}})
        texto = salida.getvalue()
        if carpeta is not None:
            with open(carpeta / f"registro_{n}.csv", "x", encoding="utf-8-sig", newline="") as f:
                f.write(texto)
        self.anotar(f"Registro exportado a registro_{n}.csv ({len(self.registro)} líneas)")
        return f"registro_{n}.csv", texto

    # ---------------------------------------------------------------- armado y paro
    # Exige la confirmación marcada y abre una ventana de 120 s para mover.
    def armar(self, confirmo):
        """`confirmo`: True (casilla marcada en la página) o el texto «SI»."""
        if confirmo is not True and confirmo != "SI":
            raise ErrorConsola("Marcar la confirmación: zona libre, brazo vigilado y paro físico a mano")
        self.parar_evento.clear()
        self._armado_hasta = self.reloj() + ARMADO_S
        self.anotar("Armado (120 s)", orden="armar")

    # Cierra la ventana de armado.
    def desarmar(self, motivo="Desarmado"):
        if self._armado_hasta:
            self.anotar(motivo)
        self._armado_hasta = 0.

    # PARO: activa el evento, desarma y envía stop() (no certifica la parada).
    def parar(self):
        self.parar_evento.set()
        self.desarmar("PARO")
        if self._lock.acquire(timeout=.5):      # si hay un movimiento en curso, lo corta su propio bucle
            try:
                self.brazo._b.detener()
            finally:
                self._lock.release()
        self.anotar("PARO: stop() enviado (no certifica la parada ni detiene la pinza)", "paro", orden="paro")

    # ---------------------------------------------------------------- ejecución protegida
    # Ejecuta una orden con candados: armado, un comando a la vez, renueva el armado y desarma ante error.
    def _ejecutar(self, nombre, fn, exige_armado=True):
        if exige_armado and not self.armado():
            raise ErrorConsola("Consola sin armar")
        if self.ocupado:
            raise ErrorConsola(f"Ocupado: {self.ocupado}")
        if not self._lock.acquire(timeout=1.):        # la lectura periódica de estado puede tener el puerto unos 150 ms
            raise ErrorConsola(f"Ocupado: {self.ocupado or 'el puerto serie'}")
        self.ocupado = nombre
        try:
            self.parar_evento.clear()
            r = fn()
            if exige_armado:
                self._armado_hasta = self.reloj() + ARMADO_S      # el uso renueva el armado
            return r
        except ErrorConsola:
            raise
        except Exception as e:
            self.desarmar("Desarmado por error")
            self.anotar(f"{nombre}: {e}", "error")
            raise ErrorConsola(str(e)) from e
        finally:
            self.ocupado = None
            self._lock.release()

    # Servos activos y brazo/pinza quietos.
    def _en_reposo(self):
        b = self.brazo
        if b.mc.is_all_servo_enable() != 1:
            raise RuntimeError("Servos no habilitados")
        if b.mc.is_moving() != 0 or b.mc.is_gripper_moving() != 0:
            raise RuntimeError("Brazo o pinza en movimiento")

    @staticmethod
    # Velocidad entera de 1 a 10.
    def _velocidad(v):
        if type(v) is not int or not 1 <= v <= TOPE_VELOCIDAD:
            raise ErrorConsola(f"Velocidad entera de 1 a {TOPE_VELOCIDAD}")
        return v

    # ---------------------------------------------------------------- órdenes
    # Mueve una articulación `delta` grados (<= 10) y registra pedido, final y error.
    def articulacion(self, joint, delta, velocidad):
        if type(joint) is not int or not 1 <= joint <= 6 or type(delta) not in (int, float) or not math.isfinite(delta) \
                or not 0 < abs(delta) <= TOPE_PASO:
            raise ErrorConsola(f"Articulación 1–6 y paso de 0 a {TOPE_PASO:g}°")
        v = self._velocidad(velocidad)

        def hacer():
            ca.comprobar_inicio(self.brazo)
            q = ca.leer_seis(self.brazo.leer_angulos())
            objetivo = list(q)
            objetivo[joint - 1] = round(q[joint - 1] + delta, 2)
            ca.comprobar_limites(objetivo, self.limites)
            r = ca.mover(self.brazo, joint, objetivo[joint - 1], v, q, reloj=self.reloj, esperar=self.esperar)
            final = r["angulos"][joint - 1]
            self.anotar(f"J{joint} {delta:+g}° → {final:.2f}° (pedido {objetivo[joint - 1]:.2f}°, v{v})", orden="articulacion",
                        articulacion=joint, delta_deg=delta, velocidad=v, pedido_deg=objetivo[joint - 1], final_deg=round(final, 2),
                        error_deg=round(final - objetivo[joint - 1], 2))
            return {"final": final}
        return self._ejecutar(f"J{joint} {delta:+g}°", hacer)

    # Orden de pinza 0-100 con medición.
    def pinza(self, consigna, velocidad):
        if type(consigna) is not int or not 0 <= consigna <= 100:
            raise ErrorConsola("Consigna de pinza entera de 0 a 100")
        v = self._velocidad(velocidad)
        return self._ejecutar(f"Pinza {consigna}", lambda: self._pinza(consigna, v))

    # No reenvía si ya está a menos de 5 unidades de la consigna (la pinza abierta lee 97).
    def _pinza(self, consigna, v):
        actual = ep.leer_valor(self.brazo)
        if abs(actual - consigna) < 5:           # la pinza abierta lee 97–99 para la orden 100: no hay cambio que medir
            self.anotar(f"Pinza ya en {actual:g} (consigna {consigna}): no se envía", orden="pinza", consigna=consigna,
                        velocidad=v, lectura=actual, t_mecanico_s=0.)
            return {"lectura_final": actual, "t_reposo_s": 0.}
        r = ep.medir(self.brazo, consigna, v, reloj=self.reloj, esperar=self.esperar)
        self.ultima_pinza = {"consigna": consigna, "velocidad": v, "lectura_final": r["lectura_final"],
                             "t_reposo_s": round(r["t_reposo_s"], 3)}
        self.anotar(f"Pinza {consigna} (v{v}): lectura {r['lectura_final']:g}, tiempo mecánico {r['t_reposo_s']:.2f} s", orden="pinza",
                    consigna=consigna, velocidad=v, lectura=r["lectura_final"], t_mecanico_s=round(r["t_reposo_s"], 3))
        return self.ultima_pinza

    # Guarda los ángulos y coordenadas LEÍDOS como P0..P5 (el brazo debe estar quieto).
    def guardar_pose(self, nombre):
        if nombre not in ppt.ORDEN:
            raise ErrorConsola("Pose desconocida: " + ", ".join(ppt.ORDEN))

        def hacer():
            self._en_reposo()
            q = ca.leer_seis(self.brazo.leer_angulos())
            coords = ca.leer_seis(self.brazo.leer_coords())
            ca.comprobar_limites(q, self.limites)
            self.poses["poses"][nombre] = {"angulos_deg": q, "coords": coords}
            escribir_json(self.ruta_poses, self.poses)
            self.paso_j12, self.esperando_agarre = 0, False         # cambiar una pose reinicia la secuencia
            self.anotar(f"Pose {nombre} guardada: {q}", orden="guardar_pose", pose=nombre)
        return self._ejecutar(f"Guardar {nombre}", hacer, exige_armado=False)

    # Vuelve al paso 1 de J12 sin mover el brazo.
    def reiniciar_j12(self):
        self.paso_j12, self.esperando_agarre = 0, False
        self.anotar("Secuencia J12 reiniciada (no mueve el brazo)")

    # Confirmación visual del agarre cuando J11 aún no está en jetcobot.json.
    def confirmar_agarre(self, ok):
        if not self.esperando_agarre:
            raise ErrorConsola("No hay agarre pendiente de confirmar")
        self.esperando_agarre = False
        if ok is True:
            self.paso_j12 += 1
            self.anotar("Agarre confirmado visualmente por el operador")
        else:
            self.paso_j12 = 0
            self.desarmar("Agarre rechazado: secuencia abortada")

    # Ejecuta UN paso del guion J12 (solo con dry-run limpio y tolerancia de llegada).
    def paso_siguiente(self, velocidad):
        v = self._velocidad(velocidad)
        if self.tolerancia is None:
            raise ErrorConsola("Arrancar la consola con --tolerancia-llegada (sale de J06)")
        errores, pendientes, pasos, _ = ppt.revisar(self.poses, self.limites, self.salto_max)
        faltan = [p for p in pendientes if p.endswith("angulos_deg")]
        if errores or faltan:
            raise ErrorConsola("El dry-run de J12 no está limpio: " + "; ".join(errores + faltan))
        if self.esperando_agarre:
            raise ErrorConsola("Confirmar o rechazar el agarre antes de seguir")
        if self.paso_j12 >= len(ppt.GUION):
            raise ErrorConsola("Secuencia terminada: reiniciar para repetir")
        paso = ppt.GUION[self.paso_j12]
        pinza_cfg = self.config.get("pinza", {})

        def hacer():
            n = self.paso_j12 + 1
            if paso[0] == "mover":
                objetivo = self.poses["poses"][paso[1]]["angulos_deg"]
                self._en_reposo()
                q = ca.leer_seis(self.brazo.leer_angulos())
                salto = max(abs(a - b) for a, b in zip(q, objetivo))
                if salto > self.salto_max:
                    raise RuntimeError(f"Salto de {salto:.0f}° hasta {paso[1]} (tope {self.salto_max:g}°): acercar a mano primero")
                final = mover_angulos(self.brazo, objetivo, v, reloj=self.reloj, esperar=self.esperar)
                error = max(abs(a - b) for a, b in zip(final, objetivo))
                if error > self.tolerancia:
                    raise RuntimeError(f"{paso[1]}: llegó con {error:.2f}° de error (tolerancia {self.tolerancia:g}°)")
                self.anotar(f"J12 paso {n}: {paso[1]} (error {error:.2f}°)", orden="j12", paso=n, pose=paso[1], error_deg=round(error, 2))
            elif paso[0] == "pinza":
                consigna = pinza_cfg.get("orden_abrir" if paso[1] == "abrir" else "orden_cerrar")
                consigna = consigna if consigna is not None else (100 if paso[1] == "abrir" else 20)   # órdenes de J09/J10
                self._en_reposo()
                self._pinza(consigna, v)
                self.anotar(f"J12 paso {n}: pinza {paso[1]}", orden="j12", paso=n)
            else:                                     # verificar retención
                lectura = ep.leer_valor(self.brazo)
                ref, tol = pinza_cfg.get("con_pieza"), pinza_cfg.get("tolerancia")
                if ref is not None and tol is not None:
                    if abs(lectura - ref) > tol:
                        raise RuntimeError(f"Agarre no confirmado: lectura {lectura:g}, esperada {ref:g} ± {tol:g}")
                    self.anotar(f"J12 paso {n}: agarre confirmado (lectura {lectura:g})", orden="j12", paso=n, lectura=lectura)
                else:
                    self.esperando_agarre = True
                    self.anotar(f"J12 paso {n}: lectura {lectura:g}; sin J11 en jetcobot.json → confirmar a la vista")
                    return {"esperando_agarre": True}
            self.paso_j12 += 1
            return {"siguiente": self.paso_j12}
        return self._ejecutar(f"J12 paso {self.paso_j12 + 1}", hacer)


# Brazo simulado con los métodos de pymycobot, para --simulado y las pruebas.
class McSimulado:
    """Brazo simulado con nombres de pymycobot (para --simulado y las pruebas): 3·v °/s, pinza 40 unidades/s."""
    def __init__(self, reloj=monotonic, latencia=.01):
        self.reloj, self.lat = reloj, latencia
        self.q, self.pinza, self.paradas = [0., 0., 0., 0., 0., -45.], 99., 0
        self._mov, self._pin, self.cerrado, self.cubo = None, None, False, False

    def _t(self):
        if hasattr(self.reloj, "paso"):
            self.reloj.paso(self.lat)
        elif self.lat:
            sleep(self.lat)
        t = self.reloj()
        if self._mov:
            desde, hasta, t0, d = self._mov
            f = min(1., (t - t0) / d) if d else 1.
            self.q = [a + (b - a) * f for a, b in zip(desde, hasta)]
            if f >= 1:
                self._mov = None
        if self._pin:
            desde, hasta, t0, d = self._pin
            f = min(1., (t - t0) / d) if d else 1.
            self.pinza = desde + (hasta - desde) * f
            if f >= 1:
                self._pin = None
        return t

    def _ir(self, hasta, v):
        t = self._t()
        d = max(abs(a - b) for a, b in zip(self.q, hasta)) / (3. * v)
        self._mov = (list(self.q), [h - math.copysign(min(.3, abs(h - a)), h - a) for a, h in zip(self.q, hasta)], t, d)

    def send_angles(self, angulos, v):
        self._ir(list(angulos), v)

    def send_angle(self, j, a, v):
        hasta = list(self.q)
        hasta[j - 1] = a
        self._ir(hasta, v)

    def get_angles(self):
        self._t()
        return [round(v, 2) for v in self.q]

    def get_coords(self):
        self._t()
        return [round(200 * math.cos(math.radians(self.q[0])), 1), round(200 * math.sin(math.radians(self.q[0])), 1),
                round(300 + self.q[1], 1), -180., 0., round(self.q[5], 2)]

    def is_moving(self):
        self._t()
        return int(self._mov is not None)

    def stop(self):
        self._t()
        self._mov, self.paradas = None, self.paradas + 1

    def get_gripper_value(self):
        self._t()
        return round(self.pinza)

    def set_gripper_value(self, valor, v):
        t = self._t()
        hasta = max(valor, 48.) if self.cubo else valor       # con cubo de 30 mm se queda abierta
        self._pin = (self.pinza, hasta, t, abs(hasta - self.pinza) / 40.)

    def is_gripper_moving(self):
        self._t()
        return int(self._pin is not None)

    def is_all_servo_enable(self):
        return 1

    def close(self):
        self.cerrado = True


# Crea el manejador HTTP: GET / y /api/estado y /api/exportar; POST /api/<orden>.
def manejador(consola, token, puerto_web):
    # solo se acepta el Host local (contra DNS rebinding)
    hosts = {f"127.0.0.1:{puerto_web}", f"localhost:{puerto_web}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def _responder(self, codigo, cuerpo, tipo="application/json", cabeceras=()):
            datos = cuerpo.encode() if isinstance(cuerpo, str) else cuerpo
            self.send_response(codigo)
            self.send_header("Content-Type", tipo + "; charset=utf-8")
            for k, v in cabeceras:
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(datos)

        # Comprueba Host y token (cabecera X-Token; en la URL solo para la página).
        def _permitido(self, url, solo_cabecera):
            if self.headers.get("Host") not in hosts:          # contra DNS rebinding
                return False
            dado = self.headers.get("X-Token") or ("" if solo_cabecera else parse_qs(url.query).get("t", [""])[0])
            return secrets.compare_digest(dado, token)

        # Página, estado y exportación CSV.
        def do_GET(self):
            url = urlparse(self.path)
            if not self._permitido(url, solo_cabecera=url.path != "/"):
                return self._responder(403, '{"error": "token o host"}')
            if url.path == "/":
                return self._responder(200, HTML.read_text(encoding="utf-8"), "text/html")
            if url.path == "/api/estado":
                return self._responder(200, json.dumps(consola.estado(), ensure_ascii=False))
            if url.path == "/api/exportar":
                nombre, texto = consola.exportar_csv()
                return self._responder(200, "\ufeff" + texto, "text/csv", (("Content-Disposition", f'attachment; filename="{nombre}"'),
                                                                          ("X-Nombre", nombre)))
            self._responder(404, '{"error": "no existe"}')

        # Órdenes (armar, parar, articulación, pinza, poses, J12).
        def do_POST(self):
            url = urlparse(self.path)
            if not self._permitido(url, solo_cabecera=True):
                return self._responder(403, '{"error": "token o host"}')
            try:
                n = int(self.headers.get("Content-Length", 0))
                datos = json.loads(self.rfile.read(n) or b"{}") if 0 <= n <= 4096 else None
                if not isinstance(datos, dict):
                    raise ErrorConsola("Cuerpo inválido")
                g = datos.get
                acciones = {"/api/parar": consola.parar, "/api/armar": lambda: consola.armar(True if g("confirmo") is True else g("texto")),
                            "/api/desarmar": consola.desarmar,
                            "/api/articulacion": lambda: consola.articulacion(g("joint"), g("delta"), g("velocidad")),
                            "/api/pinza": lambda: consola.pinza(g("consigna"), g("velocidad")),
                            "/api/guardar_pose": lambda: consola.guardar_pose(g("nombre")),
                            "/api/j12/paso": lambda: consola.paso_siguiente(g("velocidad")),
                            "/api/j12/reiniciar": consola.reiniciar_j12,
                            "/api/j12/agarre": lambda: consola.confirmar_agarre(g("ok"))}
                if url.path not in acciones:
                    return self._responder(404, '{"error": "no existe"}')
                self._responder(200, json.dumps({"ok": True, **(acciones[url.path]() or {})}, ensure_ascii=False))
            except (ErrorConsola, ValueError) as e:
                self._responder(400, json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False))
    return H


# CLI: --simulado o --zona-segura; escucha en 127.0.0.1 y muestra la URL con token.
def main(argv=None, abrir=abrir_brazo, servir=True):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--simulado", action="store_true", help="sin brazo")
    p.add_argument("--zona-segura", action="store_true", help="exigido con brazo real: zona libre y paro físico a mano")
    p.add_argument("--tolerancia-llegada", type=float, help="error articular aceptado en J12 (°), medido en J06")
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--poses", type=Path, default=Path("plantillas/j12_poses.json"), help="plantilla o poses previas")
    p.add_argument("--salida-poses", type=Path, help="JSON de poses de esta sesión (por omisión, uno nuevo en --carpeta)")
    p.add_argument("--salto-max", type=float, default=ppt.SALTO_MAX_DEG, help="salto articular máximo entre poses de J12 (°), hasta 90")
    p.add_argument("--carpeta", type=Path, default=Path("experimentos/consola"), help="registro y poses de la sesión")
    p.add_argument("--web-puerto", type=int, default=8090)
    a = p.parse_args(argv)
    if not a.simulado and not a.zona_segura:
        p.error("Con brazo real se requiere --zona-segura; --simulado para probar sin brazo")
    if not (math.isfinite(a.salto_max) and 0 < a.salto_max <= 90):
        p.error("Salto máximo entre 0 y 90°")
    if a.tolerancia_llegada is not None and not (math.isfinite(a.tolerancia_llegada) and 0 < a.tolerancia_llegada <= 5):
        p.error("Tolerancia de llegada entre 0 y 5°")
    sello = datetime.now().strftime("%Y%m%d_%H%M%S")
    carpeta = a.carpeta
    salida = a.salida_poses or carpeta / f"poses_j12_{sello}.json"
    if salida.exists() and salida.resolve() != a.poses.resolve():
        p.error("Las poses de salida ya existen: elegir otro --salida-poses")
    config = json.loads(a.config.read_text(encoding="utf-8"))
    poses = json.loads(a.poses.read_text(encoding="utf-8"))
    if not isinstance(poses.get("poses"), dict):
        p.error("El archivo de poses no tiene la clave `poses`")
    for n in ppt.ORDEN:
        poses["poses"].setdefault(n, {"angulos_deg": None, "coords": None})
    try:
        brazo = BrazoPyMyCobot(McSimulado()) if a.simulado else abrir(config)
    except (ValueError, ImportError, OSError) as e:
        p.error(str(e))
    salida.parent.mkdir(parents=True, exist_ok=True)
    carpeta.mkdir(parents=True, exist_ok=True)
    consola = Consola(brazo, config, poses, salida, a.tolerancia_llegada, a.simulado,
                      ruta_registro=carpeta / f"registro_{sello}.jsonl", salto_max=a.salto_max)
    consola.anotar(f"Consola {'SIMULADA' if a.simulado else 'REAL'}; poses en {salida}")
    token = secrets.token_urlsafe(16)
    servidor = ThreadingHTTPServer(("127.0.0.1", a.web_puerto), manejador(consola, token, a.web_puerto))
    print(f"Consola {'SIMULADA' if a.simulado else 'REAL'}: http://127.0.0.1:{a.web_puerto}/?t={token}")
    print(f"Desde la laptop: ssh -L {a.web_puerto}:127.0.0.1:{a.web_puerto} jetson@<IP> y abrir esa URL. Ctrl+C para salir.")
    if not servir:
        return servidor, consola, token
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
        try:
            if consola.ocupado:
                brazo.detener()
        finally:
            brazo.desconectar()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
