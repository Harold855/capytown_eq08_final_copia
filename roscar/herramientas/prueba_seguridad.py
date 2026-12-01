"""Prueba física de parada: caducidad de la entrada del mux, pérdida del enlace o bandera roja."""
import argparse
import csv
from datetime import datetime
import json
from pathlib import Path
from threading import Event, Thread
from time import monotonic, sleep

from roscar.nucleo.movimiento import Limites

CAMPOS = ("hora", "prueba", "velocidad_m_s", "latencia_s", "limite_s", "resultado", "notas")
LIMITE_S = {"caducidad": 1.0, "manual": 1.5, "enlace": 1.5}  # el vigilante del curso corta a 1,5 s


def latencia_parada(muestras, t_evento, umbral_lineal, umbral_angular, sostener_s=.2):
    """Segundos desde el evento hasta quedar en reposo (y seguir así `sostener_s`); None si no ocurre."""
    desde = None
    for t, v, w in muestras:
        if t < t_evento:
            continue
        if abs(v) <= umbral_lineal and abs(w) <= umbral_angular:
            desde = t if desde is None else desde
            if t - desde >= sostener_s:
                return desde - t_evento
        else:
            desde = None
    return None


def correr(publicar, muestras, prueba, velocidad, umbrales, *, duracion_s=1.5, max_s=6., espera_evento_s=60.,
           evento=lambda: None, reloj=monotonic, esperar=sleep, periodo_s=.05):
    """Mueve el robot hacia delante, provoca o espera el evento y mide la latencia de parada.

    caducidad: deja de publicar tras `duracion_s` sin mandar cero. manual/enlace: sigue publicando
    hasta que `evento()` devuelva el instante del corte. Siempre termina con tres ceros.
    """
    inicio, t_evento, ultimo = reloj(), None, None
    try:
        while True:
            ahora = reloj()
            if prueba == "caducidad":
                if ahora - inicio < duracion_s:
                    publicar("", velocidad, 0.)
                    ultimo = ahora
                elif t_evento is None:
                    t_evento = ultimo
            else:
                publicar("", velocidad, 0.)
                t_evento = evento()
                if t_evento is None and ahora - inicio > espera_evento_s:
                    raise TimeoutError("No llegó el evento a tiempo")
            if t_evento is not None:
                lat = latencia_parada(muestras(), t_evento, *umbrales)
                if lat is not None or ahora - t_evento > max_s:
                    return t_evento, lat
            esperar(periodo_s)
    finally:
        for _ in range(3):
            publicar("", 0., 0.)
            esperar(periodo_s)


def registrar(ruta, fila):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not ruta.exists()
    with ruta.open("a", encoding="utf-8", newline="") as archivo:
        w = csv.DictWriter(archivo, fieldnames=CAMPOS)
        if nuevo:
            w.writeheader()
        w.writerow(fila)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("prueba", choices=tuple(LIMITE_S))
    p.add_argument("--velocidad", type=float, default=.1, help="m/s, nunca por encima de los límites")
    p.add_argument("--duracion-s", type=float, default=1.5, help="caducidad: tiempo publicando antes de callar")
    p.add_argument("--limite-s", type=float, help="latencia máxima aceptada (por defecto según la prueba)")
    p.add_argument("--topico-enlace", default="/granprix/enlace")
    p.add_argument("--zona-segura", action="store_true", help="confirma que la zona está libre y hay paro físico a mano")
    p.add_argument("--roscar", type=Path, default=Path("configuracion/roscar1.json"))
    p.add_argument("--conexion", type=Path, default=Path("configuracion/ros.json"))
    p.add_argument("--salida", type=Path, default=Path("experimentos/seguridad.csv"))
    a = p.parse_args(argv)
    carro, c = (json.loads(f.read_text(encoding="utf-8")) for f in (a.roscar, a.conexion))
    try:
        limites = Limites(**carro["limites"])
        if not 0 < a.velocidad <= limites.lineal_max_m_s:
            raise ValueError("La velocidad de la prueba excede los límites")
    except (TypeError, ValueError) as error:
        p.error(f"{error}. Completar limites en roscar1.json")
    if not c["entrada_mux"]:
        p.error("Completar entrada_mux en ros.json")
    if not a.zona_segura and input("Zona libre, parada física a mano y un único controlador. Escribe ZONA LIBRE: ").strip() != "ZONA LIBRE":
        p.error("Prueba cancelada")

    from ._nodo import Conexion
    ros = Conexion("prueba_seguridad_roscar1", c["entrada_mux"], c["odom"])
    marca, hecho = [None], Event()
    notas = ""
    if a.prueba == "enlace":
        from std_msgs.msg import Bool

        def enlace(m):
            if not m.data and marca[0] is None:
                marca[0] = monotonic()
        ros.suscribir(Bool, a.topico_enlace, enlace)
    elif a.prueba == "manual":
        def esperar_enter():
            input("Pulsa Enter justo al ejecutar la acción (cortar el broker, bandera roja...)\n")
            marca[0] = monotonic()
        Thread(target=esperar_enter, daemon=True).start()
    umbrales = (c["lineal_quieto_m_s"], c["angular_quieto_rad_s"])
    try:
        ros.pose()
        t, lat = correr(ros.publicar, lambda: list(ros.muestras), a.prueba, a.velocidad, umbrales,
                        duracion_s=a.duracion_s, evento=lambda: marca[0])
    except TimeoutError as error:
        t, lat, notas = None, None, str(error)
    finally:
        ros.cerrar()
    limite = a.limite_s or LIMITE_S[a.prueba]
    ok = lat is not None and lat <= limite
    registrar(a.salida, dict(hora=datetime.now().isoformat(timespec="seconds"), prueba=a.prueba,
                             velocidad_m_s=a.velocidad, latencia_s="" if lat is None else round(lat, 3),
                             limite_s=limite, resultado="ok" if ok else "FALLA", notas=notas))
    print(f"{a.prueba}: " + ("el robot no se detuvo" if lat is None and not notas else notas or f"parada en {lat:.2f} s")
          + f" (límite {limite:g} s) -> {'ok' if ok else 'FALLA'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
