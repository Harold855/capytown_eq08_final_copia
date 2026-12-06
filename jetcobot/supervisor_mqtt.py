"""Corredor MQTT del supervisor de estación PROVISIONAL (laboratorio): conecta `SupervisorEstacion` con un broker.

  # sin brazo (puerto de banco), contra el broker local de la pista del carrito:
  python -m jetcobot.supervisor_mqtt --estacion 2 --broker 127.0.0.1 --simulado

  # con el brazo real (PuertoConfirmado, mesas medidas, zona libre y paro a mano):
  python -m jetcobot.supervisor_mqtt --estacion 1 --broker 127.0.0.1 --brazo-directo --zona-segura --mesas configuracion/mesas.json

El supervisor oficial es del curso; este solo existe para probar el carrito con nuestra estrategia. Usuario del broker
`estacionN`, contraseña en la variable de entorno GRANPRIX_MQTT_CLAVE (nunca en la línea de comandos). Último testamento:
estado OFFLINE. No importa `paho` hasta conectar; no suelta el torque; Ctrl+C detiene y cierra el puerto.
Con el brazo real exige jetcobot.json completo y la mesa de la estación revisada (como `ensayo_intercambio --brazo-directo`)."""
import argparse
import json
import os
from contextlib import ExitStack
from pathlib import Path
from threading import Event
from time import monotonic

from app_equipo.adaptador import PuertoConfirmado
from app_equipo.estrategia import EstrategiaDeCambio
from app_equipo.geometria import cargar_mesa
from banco.tanda import BrazoBanco, Reloj, mesa_ficticia
from .brazo import abrir_brazo, cargar_config
from .editor_mesas import revisar_estacion
from .seguridad import confirmar_zona, protegido
from .supervisor_estacion import ConfigSupervisor, SupervisorEstacion


def cliente_paho(identificador, usuario, clave, ultima_voluntad):
    import paho.mqtt.client as mqtt
    try:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=identificador)
    except AttributeError:                    # paho 1.x
        c = mqtt.Client(client_id=identificador)
    if usuario:
        c.username_pw_set(usuario, clave or None)
    topico, mensaje = ultima_voluntad
    c.will_set(topico, json.dumps(mensaje), qos=1, retain=True)
    return c


def correr(sup, cliente, broker, puerto, parar=None, reloj=monotonic, esperar=None, iteraciones=None):
    """Conecta, procesa mensajes y llama a `sup.paso` a ~10 Hz hasta que `parar` se active (o se agoten las iteraciones)."""
    parar = parar or Event()
    esperar = esperar or parar.wait

    def al_conectar(c, *args):
        for t in sup.suscripciones():
            c.subscribe(t, qos=1)
        sup.enlace(reloj(), True)

    def al_desconectar(c, *args):
        sup.enlace(reloj(), False)

    def al_mensaje(c, datos, m):
        try:
            sup.recibir(reloj(), m.topic, json.loads(m.payload.decode("utf-8")))
        except (ValueError, UnicodeDecodeError):
            pass                                # mensaje inválido: se descarta y no detiene nada

    cliente.on_connect, cliente.on_disconnect, cliente.on_message = al_conectar, al_desconectar, al_mensaje
    cliente.connect_async(broker, puerto, keepalive=1)
    cliente.loop_start()
    n = 0
    try:
        while not parar.is_set() and (iteraciones is None or n < iteraciones):
            for topico, msg, qos, retenido in sup.paso(reloj()):
                cliente.publish(topico, json.dumps(msg), qos=qos, retain=retenido)
            n += 1
            esperar(.1)
    finally:
        topico, msg = sup.ultima_voluntad()
        cliente.publish(topico, json.dumps({**msg, "ts": round(reloj(), 3)}), qos=1, retain=True)
        cliente.loop_stop()
        cliente.disconnect()


def main(argv=None, crear_cliente=cliente_paho, abrir=abrir_brazo, pedir=input, **opciones):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--estacion", type=int, choices=range(1, 5), required=True)
    p.add_argument("--broker", default="127.0.0.1")
    p.add_argument("--puerto-broker", type=int, default=1883)
    p.add_argument("--usuario", help="por omisión, estacionN")
    p.add_argument("--equipo", type=int, default=4, help="equipo aceptado si Race Control aún no publica turno (laboratorio)")
    p.add_argument("--simulado", action="store_true", help="puerto de banco, sin brazo")
    p.add_argument("--brazo-directo", action="store_true", help="brazo real con PuertoConfirmado")
    p.add_argument("--zona-segura", action="store_true")
    p.add_argument("--mesas", type=Path, default=Path("configuracion/mesas.json"))
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--ranura", type=int, choices=range(1, 6), default=1, help="ranura en la que se retoma (5 = agotadas)")
    p.add_argument("--plazo-s", type=float, default=8., help="plazo de la estrategia para el brazo")
    p.add_argument("--t-max-cambio-s", type=float, default=10., help="la maniobra se corta al superarlo")
    a = p.parse_args(argv)
    if a.simulado == a.brazo_directo:
        p.error("Elegir --simulado o --brazo-directo")
    if a.brazo_directo and not a.zona_segura:
        p.error("--brazo-directo mueve el brazo: exige --zona-segura")
    if not 0 < a.plazo_s <= a.t_max_cambio_s:
        p.error("El plazo de la estrategia debe ser positivo y no superar el tiempo máximo del cambio")
    parar = Event()
    try:
        with ExitStack() as pila:
            if a.brazo_directo:
                datos = json.loads(a.mesas.read_text(encoding="utf-8"))
                cfg, cdatos = cargar_config(a.config)
                pendientes, errores, _ = revisar_estacion(datos, a.estacion, cfg)
                if pendientes or errores:
                    raise ValueError("Mesa incompleta o incoherente: " + ", ".join(pendientes + errores))
                brazo = pila.enter_context(protegido(abrir(cdatos)))
                confirmar_zona("Zona libre, carro en el dock, paro a mano y movimiento autorizado", pedir)
                puerto, reloj_estrategia, detener = PuertoConfirmado(brazo, cfg), monotonic, brazo.detener
                mesa = cargar_mesa(datos[f"E{a.estacion}"], a.estacion)
            else:                                     # banco: el brazo simulado avanza su propio reloj virtual
                reloj_estrategia = Reloj()
                puerto, mesa, detener = BrazoBanco(reloj_estrategia, .2), mesa_ficticia(), (lambda: None)
            estrategia = EstrategiaDeCambio(a.estacion, mesa, puerto, a.ranura - 1, a.plazo_s, reloj_estrategia)
            sup = SupervisorEstacion(ConfigSupervisor(a.estacion, equipo_por_defecto=a.equipo, t_max_cambio_s=a.t_max_cambio_s),
                                     estrategia, detener)
            usuario = a.usuario or f"estacion{a.estacion}"
            cliente = crear_cliente(f"estacion{a.estacion}-equipo{a.equipo}", usuario, os.environ.get("GRANPRIX_MQTT_CLAVE"),
                                    sup.ultima_voluntad())
            print(f"Supervisor E{a.estacion} {'REAL' if a.brazo_directo else 'SIMULADO'} → {a.broker}:{a.puerto_broker} "
                  f"como {usuario}. Ctrl+C para salir.")
            try:
                correr(sup, cliente, a.broker, a.puerto_broker, parar, **opciones)
            except KeyboardInterrupt:
                parar.set()
                sup.estrategia.interrumpir()
                detener()
    except (ValueError, RuntimeError, ImportError, KeyError, OSError) as error:
        p.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
