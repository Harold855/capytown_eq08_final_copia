"""Salvaguardas comunes de las herramientas que mueven el brazo: puerto exclusivo, confirmación y parada garantizada."""
from contextlib import contextmanager  # contextmanager: permite usar `protegido` con `with`
import os  # os: realpath/readlink para comparar descriptores abiertos
from pathlib import Path

# Texto que se muestra siempre: stop() no certifica la parada.
AVISO_PARADA = ("La orden de parada del firmware no certifica por sí sola que el brazo se detuvo y no detiene la pinza: "
                "mantener el paro físico a mano.")


# Busca en /proc/*/fd qué procesos tienen abierto el puerto serie.
def ocupantes_puerto(ruta, proc="/proc"):
    """([(pid, comando)], no_comprobados): procesos distintos del actual con `ruta` abierta, mirando /proc/*/fd.

    `no_comprobados` cuenta los procesos cuyos descriptores no se pudieron leer (otro usuario): sin permisos la
    ausencia de ocupantes no está garantizada. En sistemas sin /proc devuelve ([], None)."""
    base = Path(proc)
    if not base.is_dir():
        return [], None
    # destino: ruta real del puerto; propios: este proceso (se ignora); no_leidos: procesos de otro usuario sin acceso.
    destino, propios, no_leidos, ocupantes = os.path.realpath(ruta), {os.getpid()}, 0, []
    for p in base.iterdir():
        if not p.name.isdigit() or int(p.name) in propios:
            continue
        try:
            fds = list((p / "fd").iterdir())
        except OSError:
            no_leidos += 1
            continue
        for fd in fds:
            try:
                if os.path.realpath(os.readlink(fd)) == destino:
                    try:
                        comando = (p / "comm").read_text().strip()
                    except OSError:
                        comando = "?"
                    ocupantes.append((int(p.name), comando))
                    break
            except OSError:
                continue
    return ocupantes, no_leidos


# Falla si otro proceso usa el puerto; avisa si no pudo inspeccionar a todos (usar sudo fuser).
def exigir_puerto_libre(ruta, proc="/proc", avisar=print):
    """ValueError si otro proceso tiene abierto el puerto. No cierra ni toca procesos ajenos."""
    ocupantes, no_leidos = ocupantes_puerto(ruta, proc)
    if ocupantes:
        quien = ", ".join(f"{c} (PID {p})" for p, c in ocupantes)
        raise ValueError(f"{ruta} está en uso por {quien}: coordinar con su responsable; esta herramienta no cierra procesos ajenos")
    if no_leidos:
        avisar(f"ATENCIÓN: {no_leidos} procesos no se pudieron inspeccionar; el puerto libre no está garantizado (sudo fuser -v {ruta})")


# Exige escribir SI (zona libre y paro a mano); `pedir` se inyecta en las pruebas.
def confirmar_zona(mensaje, pedir=input):
    print(AVISO_PARADA)
    if pedir(f"{mensaje} [SI/no]: ").strip() != "SI":
        raise RuntimeError("Operación cancelada")


# Garantiza detener() ante error/Ctrl+C y siempre cerrar la conexión.
@contextmanager
def protegido(brazo, parar=True):
    """Garantiza que la conexión se cierre y, si `parar`, que ante cualquier salida anormal (incluida Ctrl-C) se ordene detener."""
    try:
        yield brazo
    except BaseException:
        if parar:
            try:
                brazo.detener()
            except Exception:
                pass
        raise
    finally:
        brazo.desconectar()
