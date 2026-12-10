#!/usr/bin/env python3
"""Estación del brazo con el rol por parámetro (E1 a E4): recibe y entrega cubos con poses enseñadas, por MQTT."""
import argparse
import json
import math
import os
import sys
import threading
import time
from pathlib import Path

if __package__ in (None, ""):  # se puede correr como script suelto
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from brazo import Abortado, BrazoReal, BrazoSimulado, NoLlego
    from mqtt_min import ClienteMQTT
    import poses as pz
else:
    from .brazo import Abortado, BrazoReal, BrazoSimulado, NoLlego
    from .mqtt_min import ClienteMQTT
    from . import poses as pz

RAIZ = "granprix"
TOL_POS_M = 0.04  # reglamento: acople válido con 4 cm
TOL_ANG_DEG = 6.0  # y 6°
INICIO_MAX_DEG = 25.0  # al arrancar, el brazo debe estar a menos de esto de su pose de espera


def _ahora():
    return round(time.time(), 3)


class Estacion:
    """Núcleo sin red. `procesar(msg, emitir)` valida la solicitud, hace los pick & place del rol y devuelve el resultado."""

    def __init__(self, n, datos, brazo, estado_dir, estricto=True, dormir=time.sleep, reloj=time.monotonic):
        self.n, self.datos, self.brazo = n, datos, brazo
        self.rol = pz.ROLES[n]
        self.estricto, self.dormir, self.reloj = estricto, dormir, reloj
        self.ruta_estado = Path(estado_dir) / f"estacion_{n}.json"
        self.estado_dir = Path(estado_dir)
        self.cerrojo = threading.Lock()
        self.estado = "ESPERANDO"  # LIBRE/ESPERANDO/CAMBIANDO/LISTA
        self.roja = False
        self.turno_equipo = None
        self.vuelta, self.hecho, self.revision = 1, [], False
        self._cargar_estado()

    # ---------------------------------------------------------------- estado en disco
    def _cargar_estado(self):
        try:
            d = json.loads(self.ruta_estado.read_text(encoding="utf-8"))
            self.vuelta, self.hecho, self.revision = int(d["vuelta"]), list(d["hecho"]), bool(d["revision"])
        except (OSError, ValueError, KeyError):
            pass

    def guardar_estado(self):
        """Escritura atómica: tras un reinicio no se repite una ranura ya usada."""
        self.estado_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.ruta_estado.with_suffix(".tmp")
        tmp.write_text(json.dumps({"vuelta": self.vuelta, "hecho": self.hecho, "revision": self.revision}), encoding="utf-8")
        os.replace(tmp, self.ruta_estado)

    def reiniciar(self, vuelta=1):
        self.vuelta, self.hecho, self.revision = vuelta, [], False
        self.guardar_estado()

    def reconciliar(self):
        """El operador confirma que cuna, pinza y bandejas están en orden."""
        self.revision = False
        self.guardar_estado()

    # ---------------------------------------------------------------- bandera y turno
    def bandera(self, roja):
        if roja and not self.roja:
            self.brazo.abortar.set()
            self.brazo.parar()
        if not roja:
            self.brazo.abortar.clear()
        self.roja = roja

    # ---------------------------------------------------------------- validación
    def validar(self, msg):
        """Motivo del rechazo, o None si la solicitud es aceptable."""
        try:
            p = msg["pose"]
            dx, dy, dth = float(p["dx"]), float(p["dy"]), float(p["dth"])
        except (KeyError, TypeError, ValueError):
            return "solicitud mal formada"
        if not all(map(math.isfinite, (dx, dy, dth))):
            return "pose no numérica"
        if msg.get("dock") not in (None, self.n):
            return "dock no coincide con la estación"
        if self.roja:
            return "bandera roja"
        if self.revision:
            return "requiere revisión: cuna, pinza y bandejas"
        if self.turno_equipo is not None and msg.get("equipo") != self.turno_equipo:
            return "turno de otro equipo"
        if math.hypot(dx, dy) > TOL_POS_M or abs(dth) > TOL_ANG_DEG:
            return "pose fuera de tolerancia"
        trae, espera = msg.get("pieza_trae"), self.rol["recibe"]
        if self.estricto and trae != espera:
            return f"pieza inesperada: trae {trae}, esta estación recibe {espera}"
        return None

    # ---------------------------------------------------------------- una solicitud
    def procesar(self, msg, emitir=lambda estado, resultado: None, hacer_espera=True):
        """Devuelve el resultado {ok, pieza_dejo, t_cambio, motivo}. `emitir(estado, resultado)` avisa cada cambio."""
        motivo = self.validar(msg)
        base = {"v": 1, "equipo": msg.get("equipo") if isinstance(msg, dict) else None}
        if motivo is None and not self.cerrojo.acquire(blocking=False):
            motivo = "estación ocupada"
        if motivo is not None:
            return {**base, "ts": _ahora(), "ok": False, "motivo": motivo}
        t0 = self.reloj()
        try:
            self.estado = "CAMBIANDO"
            emitir("CAMBIANDO", None)
            if hasattr(self.brazo, "sincronizar_cuna"):
                self.brazo.sincronizar_cuna(msg.get("pieza_trae"))
            try:
                ok, motivo = self._ciclo()
            except (Abortado, NoLlego) as e:
                self.brazo.parar()
                self.revision = True
                self.guardar_estado()
                ok, motivo = False, f"{type(e).__name__}: {e}. Requiere revisión"
            except Exception as e:  # noqa: BLE001 - un fallo del brazo no tumba la estación
                self.brazo.parar()
                self.revision = True
                self.guardar_estado()
                ok, motivo = False, f"{type(e).__name__}: {e}. Requiere revisión"
            res = {**base, "ts": _ahora(), "ok": ok, "pieza_dejo": self.rol["entrega"] if ok else None,
                   "t_cambio": round(self.reloj() - t0, 2)}
            if motivo:
                res["motivo"] = motivo
            self.estado = "LISTA"
            emitir("LISTA", res)  # el carro puede salir: el brazo vuelve a la espera después
            if hacer_espera and not self.revision:
                try:
                    self.volver_a_espera()
                except (Abortado, NoLlego, OSError):
                    self.revision = True
                    self.guardar_estado()
            self.estado = "ESPERANDO"
            emitir("ESPERANDO", None)
            return res
        finally:
            self.cerrojo.release()

    # ---------------------------------------------------------------- movimientos
    def _vel(self, fino=False):
        return self.datos["vel_fino"] if fino else self.datos["vel"]

    def volver_a_espera(self):
        d, b = self.datos, self.brazo
        b.pinza(d["pinza"]["abrir"], d.get("vel_pinza", 50), esperar=False)
        b.ir(d.get("espera") or d["reposo"], self._vel())

    def _agarro(self):
        p = self.datos["pinza"]
        v = self.brazo.pinza_valor()
        return v is not None and v >= p["vacia"] + p["tol"]

    def _transferir(self, origen, destino, nom_o, nom_d):
        """Recoge en `origen` y deja en `destino`. Falso y motivo si la pinza cierra vacía."""
        d, b = self.datos, self.brazo
        vp = d.get("vel_pinza", 50)
        b.pinza(d["pinza"]["abrir"], vp, esperar=False)
        if d.get("transito"):
            b.ir(d["transito"], self._vel())
        b.ir(origen["sobre"], self._vel())
        b.ir(origen["pose"], self._vel(True))
        b.pinza(d["pinza"]["cerrar"], vp)
        if not self._agarro():
            b.pinza(d["pinza"]["abrir"], vp, esperar=False)
            b.ir(origen["sobre"], self._vel(True))
            return False, f"pinza sin cubo en {nom_o}"
        b.ir(origen["sobre"], self._vel(True))
        if d.get("transito"):
            b.ir(d["transito"], self._vel())
        b.ir(destino["sobre"], self._vel())
        b.ir(destino["pose"], self._vel(True))
        t = d.get("t_suelta")
        b.pinza(d["pinza"]["abrir"], vp, esperar=t is None)
        if t:
            self.dormir(t)
        b.ir(destino["sobre"], self._vel(True))
        return True, ""

    def _ciclo(self):
        k = self.vuelta
        if k > pz.RANURAS:
            return False, "ranuras agotadas"
        d = self.datos
        pasos = []
        if self.rol["recibe"]:
            pasos.append(("recibir", d["cuna"], d["recepcion"][k - 1], "cuna", f"recepcion{k}"))
        if self.rol["entrega"]:
            pasos.append(("entregar", d["almacen"][k - 1], d["cuna"], f"almacen{k}", "cuna"))
        for nombre, o, de, no, nd in pasos:
            if nombre in self.hecho:
                continue
            ok, motivo = self._transferir(o, de, no, nd)
            if not ok:
                return False, motivo
            self.hecho.append(nombre)
            self.guardar_estado()
        self.vuelta, self.hecho = k + 1, []
        self.guardar_estado()
        return True, ""

    # ---------------------------------------------------------------- arranque seguro
    def preparar(self, forzar=False):
        """Comprueba que el brazo está cerca de su pose de espera y va a ella despacio."""
        ref = self.datos.get("espera") or self.datos["reposo"]
        a = self.brazo.angulos()
        if a is None:
            raise RuntimeError("no se pudo leer el brazo")
        lejos = max(abs(x - y) for x, y in zip(a, ref))
        if lejos > INICIO_MAX_DEG and not forzar:
            raise RuntimeError(f"el brazo está a {lejos:.0f}° de su pose de espera: llévalo a mano cerca o usa --forzar-inicio")
        self.brazo.pinza(self.datos["pinza"]["abrir"], self.datos.get("vel_pinza", 50), esperar=False)
        self.brazo.ir(ref, min(self._vel(), 15))


class Servicio:
    """Une la estación con MQTT: estado cada 2 s, solicitudes, bandera y turno."""

    def __init__(self, est, host, puerto, equipo, usuario=None, clave=None, t_estado=2.0, t_lista=2.0):
        self.est, self.equipo, self.t_estado, self.t_lista = est, equipo, t_estado, t_lista
        self.base = f"{RAIZ}/estacion/{est.n}"
        voluntad = (f"{self.base}/estado", {"v": 1, "ts": 0, "estado": "OFFLINE"})
        self.mqtt = ClienteMQTT(host, puerto, f"brazo_e{est.n}", self.al_mensaje, voluntad, usuario, clave)
        for t in (f"{self.base}/solicitud", f"{self.base}/turno", f"{RAIZ}/carrera/bandera", f"{RAIZ}/carrera/estado"):
            self.mqtt.suscribir(t)
        self.parar = threading.Event()

    def publicar_estado(self, estado=None):
        self.mqtt.publicar(f"{self.base}/estado", {"v": 1, "ts": _ahora(), "estado": estado or self.est.estado}, qos=1, retener=True)

    def _emitir(self, estado, resultado):
        if resultado is not None:
            self.mqtt.publicar(f"{self.base}/resultado", resultado, qos=1)
        if estado == "LISTA":
            self.publicar_estado("LISTA")
        elif estado == "ESPERANDO":
            self.dormir_lista()
            self.publicar_estado("ESPERANDO")
        else:
            self.publicar_estado(estado)

    def dormir_lista(self):
        time.sleep(self.t_lista)

    def al_mensaje(self, topico, msg):
        if not isinstance(msg, dict):
            return
        if topico == f"{RAIZ}/carrera/bandera":
            self.est.bandera(msg.get("bandera") == "roja")
        elif topico == f"{RAIZ}/carrera/estado":
            if msg.get("fase") == "roja":
                self.est.bandera(True)
        elif topico == f"{self.base}/turno":
            self.est.turno_equipo = msg.get("equipo")
        elif topico == f"{self.base}/solicitud":
            threading.Thread(target=self._atender, args=(msg,), daemon=True).start()

    def _atender(self, msg):
        res = self.est.procesar(msg, self._emitir)
        if "t_cambio" not in res:  # un rechazo no pasó por emitir: se responde aquí
            self.mqtt.publicar(f"{self.base}/resultado", res, qos=1)

    def correr(self):
        threading.Thread(target=self.mqtt.correr, daemon=True).start()
        self.mqtt.conectado.wait(10)
        self.publicar_estado("ESPERANDO")
        try:
            while not self.parar.is_set():
                time.sleep(self.t_estado)
                if self.mqtt.conectado.is_set() and not self.est.cerrojo.locked():
                    self.publicar_estado()
        except KeyboardInterrupt:
            pass
        finally:
            self.publicar_estado("OFFLINE")
            self.mqtt.cerrar()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--estacion", type=int, choices=(1, 2, 3, 4), required=True)
    ap.add_argument("--broker", default=os.environ.get("GRANPRIX_BROKER", "127.0.0.1"))
    ap.add_argument("--puerto-broker", type=int, default=1883)
    ap.add_argument("--equipo", type=int, default=int(os.environ.get("GRANPRIX_EQUIPO", 4)))
    ap.add_argument("--poses", type=Path, help="JSON de poses (por omisión poses/poses_E<N>.json junto a este archivo)")
    ap.add_argument("--estado-dir", type=Path, default=Path.home() / ".granprix")
    ap.add_argument("--sin-brazo", action="store_true", help="brazo simulado con cubos, no mueve nada")
    ap.add_argument("--t-mov-sim", type=float, default=0.3, help="segundos por movimiento del brazo simulado")
    ap.add_argument("--puerto-serie", default=os.environ.get("JETCOBOT_PUERTO", "/dev/ttyUSB0"))
    ap.add_argument("--baudios", type=int, default=1_000_000)
    ap.add_argument("--si", action="store_true", help="no pedir la confirmación de zona libre")
    ap.add_argument("--forzar-inicio", action="store_true", help="arrancar aunque el brazo esté lejos de su pose de espera")
    ap.add_argument("--reiniciar", action="store_true", help="vuelve a la ranura 1 (almacenes recargados)")
    ap.add_argument("--ranura", type=int, choices=(1, 2, 3, 4), help="empezar en esta ranura")
    ap.add_argument("--reconciliado", action="store_true", help="el operador revisó cuna, pinza y bandejas")
    ap.add_argument("--no-estricto", action="store_true", help="no exigir que pieza_trae coincida con el rol")
    ap.add_argument("--solo-verificar", action="store_true", help="comprueba las poses y sale (0 si están completas)")
    a = ap.parse_args(argv)

    ruta = a.poses or Path(__file__).resolve().parent / "poses" / f"poses_E{a.estacion}.json"
    try:
        datos = pz.cargar(ruta, a.estacion)
    except (OSError, ValueError) as e:
        sys.exit(f"[E{a.estacion}] {e}")
    if a.solo_verificar:
        print(f"[E{a.estacion}] poses completas en {ruta}")
        return 0
    abortar = threading.Event()
    if a.sin_brazo:
        brazo = BrazoSimulado(datos, t_mov=a.t_mov_sim, abortar=abortar)
        for lugar in list(brazo.mundo):  # almacén lleno de lo que entrega el rol
            if lugar.startswith("almacen"):
                brazo.mundo[lugar] = pz.ROLES[a.estacion]["entrega"]
    else:
        brazo = BrazoReal(a.puerto_serie, a.baudios, abortar)
        if not a.si:
            input("Zona libre, cubos en su sitio, paro a mano. Enter para llevar el brazo a la espera… ")
    est = Estacion(a.estacion, datos, brazo, a.estado_dir, estricto=not a.no_estricto)
    if a.reiniciar:
        est.reiniciar()
    if a.ranura:
        est.reiniciar(a.ranura)
    if a.reconciliado:
        est.reconciliar()
    est.preparar(forzar=a.forzar_inicio or a.sin_brazo)
    svc = Servicio(est, a.broker, a.puerto_broker, a.equipo, os.environ.get("GRANPRIX_MQTT_USUARIO"), os.environ.get("GRANPRIX_MQTT_CLAVE"))
    print(f"[E{a.estacion}] lista en la ranura {est.vuelta}, esperando al carro (Ctrl+C para salir)", flush=True)
    svc.correr()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
