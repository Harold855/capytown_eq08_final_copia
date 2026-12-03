"""Diagnóstico del JetCobot de solo lectura (más una prueba de movimiento opcional con cronómetro)."""
import argparse
from datetime import datetime
import json
from pathlib import Path
from statistics import median, pstdev
from time import monotonic, sleep

from app_equipo.cronometro import Cronometro
from app_equipo.geometria import Punto, formatear
from .brazo import API, API_OPCIONAL, abrir_brazo, cargar_config
from .seguridad import confirmar_zona, protegido

MARGEN_LIMITE_DEG = 5.


def pose6(coords_mm_deg):
    """[x, y, z, rx, ry, rz] del brazo (mm y grados) como Punto (m y grados)."""
    x, y, z, rx, ry, rz = coords_mm_deg
    return Punto(x / 1000, y / 1000, z / 1000, rz, rx, ry)


def latencia(leer, n, reloj=monotonic):
    """Repite una lectura y cronometra cada una. Devuelve tiempos y cuántas fallaron (None)."""
    tiempos, valores = [], []
    for _ in range(n):
        t = reloj()
        v = leer()
        tiempos.append(reloj() - t)
        if v is not None:
            valores.append(v)
    ordenado = sorted(tiempos)
    return {"n": n, "fallos": n - len(valores), "mediana_s": median(tiempos), "p95_s": ordenado[min(n - 1, int(.95 * n))],
            "max_s": ordenado[-1]}, valores


def dispersion(lecturas):
    """Desviación de cada componente con el brazo quieto: ruido de la lectura."""
    return [pstdev(c) for c in zip(*lecturas)] if len(lecturas) > 1 else None


def cerca_de_limites(angulos, limites, margen=MARGEN_LIMITE_DEG):
    return [i + 1 for i, (a, (lo, hi)) in enumerate(zip(angulos, limites)) if a - lo < margen or hi - a < margen]


def leer_limites(mc):
    """Límites articulares del firmware, si expone get_joint_min/max_angle."""
    try:
        return [(float(mc.get_joint_min_angle(i)), float(mc.get_joint_max_angle(i))) for i in range(1, 7)]
    except Exception:
        return None


def diagnosticar(brazo, n=20, esperar=sleep, reloj=monotonic):
    """Lee sin mover. Devuelve el informe y la lista de fallos críticos."""
    cro = Cronometro(reloj)
    cro.iniciar()
    informe, criticos = {"hora": datetime.now().isoformat(timespec="seconds")}, []
    informe["api_faltante"] = brazo.faltan()
    informe["api_opcional_faltante"] = brazo.faltan(opcional=True)
    if informe["api_faltante"]:
        criticos.append("Faltan métodos de pymycobot: " + ", ".join(informe["api_faltante"]))
    cro.vuelta("api")
    for nombre, leer in (("coords", brazo.leer_coords), ("angulos", brazo.leer_angulos)):
        stats, valores = latencia(leer, n, reloj)
        informe[nombre] = {**stats, "ultima": valores[-1] if valores else None, "ruido": dispersion(valores)}
        if not valores:
            criticos.append(f"No se pudo leer {nombre}: ¿puerto, baudios o brazo apagado?")
        elif stats["fallos"]:
            criticos.append(f"{stats['fallos']} de {n} lecturas de {nombre} fallaron")
        cro.vuelta(f"leer_{nombre}")
    c = informe["coords"]["ultima"]
    informe["pose"] = None if c is None else {"[x, y, z, rx, ry, rz]": c, "texto": formatear(pose6(c))}
    informe["en_movimiento"] = brazo.en_movimiento()
    informe["pinza"] = {"valor": brazo.leer_pinza(), "en_movimiento": brazo.pinza_en_movimiento()}
    if informe["pinza"]["valor"] is None:
        criticos.append("No se pudo leer la pinza")
    limites = leer_limites(brazo.mc) if hasattr(brazo, "mc") else None
    informe["limites_articulares_deg"] = limites
    a = informe["angulos"]["ultima"]
    informe["cerca_de_limites"] = cerca_de_limites(a, limites) if a and limites else None
    if informe["cerca_de_limites"]:
        criticos.append(f"Articulaciones {informe['cerca_de_limites']} a menos de {MARGEN_LIMITE_DEG:g}° de su límite")
    cro.vuelta("pinza_y_limites")
    informe["cronometro"] = cro.tabla()
    return informe, criticos


def probar_movimiento(puerto, brazo, cro, dz_mm=10., pinza=False):
    """Sube dz_mm, vuelve, y (opcional) abre y cierra la pinza, cronometrando cada operación y su error residual."""
    c0 = brazo.leer_coords()
    p0 = pose6(c0)
    filas = []

    def paso(nombre, operacion):
        with cro.medir(nombre):
            try:
                ok = operacion()
                error = None
            except Exception as e:
                ok, error = False, str(e)
        filas.append({"operacion": nombre, "ok": ok, "duracion_s": cro.vueltas[-1]["duracion_s"], "error": error})
        return ok is True
    arriba = Punto(p0.x, p0.y, p0.z + dz_mm / 1000, p0.yaw, p0.rx, p0.ry)
    operaciones = [(f"mover +{dz_mm:g} mm en z", lambda: puerto.mover(arriba)),
                   ("volver", lambda: puerto.mover(p0))]
    if pinza:
        operaciones += [("abrir pinza", puerto.abrir), ("cerrar pinza (vacía)", puerto.cerrar_sin_pieza)]
    for nombre, operacion in operaciones:
        if not paso(nombre, operacion):
            return filas, None
    c1 = brazo.leer_coords()
    residual = max(abs(a - b) for a, b in zip(c0[:3], c1[:3])) if c1 else None
    return filas, residual


def main(argv=None, pedir=input):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--config", type=Path, default=Path("configuracion/jetcobot.json"))
    p.add_argument("--puerto")
    p.add_argument("--baudios", type=int)
    p.add_argument("-n", type=int, default=20, help="lecturas para medir latencia y ruido")
    p.add_argument("--mover", action="store_true", help="además prueba un movimiento corto con cronómetro (requiere --zona-segura)")
    p.add_argument("--pinza", action="store_true", help="con --mover, abre y cierra la pinza (cierra sin pieza)")
    p.add_argument("--zona-segura", action="store_true", help="confirma zona libre y brazo sujeto a mano")
    p.add_argument("--salida", type=Path, default=Path("experimentos/diagnostico_jetcobot.json"))
    a = p.parse_args(argv)
    if a.mover and not a.zona_segura:
        p.error("--mover exige --zona-segura")
    datos = json.loads(a.config.read_text(encoding="utf-8"))
    try:
        brazo = abrir_brazo(datos, a.puerto, a.baudios)
    except (ValueError, ImportError) as error:
        p.error(str(error))
    with protegido(brazo, parar=a.mover):
        informe, criticos = diagnosticar(brazo, a.n)
        if a.mover and not criticos:
            from app_equipo.adaptador import PuertoConfirmado
            try:
                cfg, _ = cargar_config(a.config)
                confirmar_zona("Zona libre, brazo sujeto a mano y movimiento autorizado", pedir)
            except (ValueError, RuntimeError) as error:
                p.error(str(error))
            cro = Cronometro()
            cro.iniciar()
            filas, residual = probar_movimiento(PuertoConfirmado(brazo, cfg), brazo, cro, pinza=a.pinza)
            informe["movimiento"] = {"operaciones": filas, "residual_mm": residual}
            criticos += [f"{f['operacion']}: {f['error'] or 'sin confirmar'}" for f in filas if not f["ok"]]
    a.salida.parent.mkdir(parents=True, exist_ok=True)
    a.salida.write_text(json.dumps({**informe, "fallos": criticos}, indent=2, ensure_ascii=False), encoding="utf-8")
    imprimir(informe, criticos)
    return 1 if criticos else 0


def imprimir(informe, criticos):
    print("API faltante:", ", ".join(informe["api_faltante"]) or "ninguna")
    if informe["api_opcional_faltante"]:
        print("  opcional, no disponible:", ", ".join(informe["api_opcional_faltante"]))
    for nombre in ("coords", "angulos"):
        i = informe[nombre]
        print(f"lectura de {nombre}: mediana {i['mediana_s'] * 1000:.1f} ms, p95 {i['p95_s'] * 1000:.1f} ms, "
              f"{i['fallos']}/{i['n']} fallos" + ("" if not i["ruido"] else f", ruido máx {max(i['ruido']):.3f}"))
    if informe["pose"]:
        print("pose [x, y, z, rx, ry, rz]:", informe["pose"]["texto"])
    print("ángulos:", informe["angulos"]["ultima"], " límites:", informe["limites_articulares_deg"] or "no disponibles")
    print("pinza:", informe["pinza"], "· en movimiento:", informe["en_movimiento"])
    for f in informe.get("movimiento", {}).get("operaciones", []):
        print(f"  {f['operacion']:22s} {f['duracion_s']:6.2f} s  {'ok' if f['ok'] else 'FALLA ' + str(f['error'])}")
    for c in criticos:
        print("FALLA:", c)
    print("diagnóstico:", "con fallos" if criticos else "sin fallos")


if __name__ == "__main__":
    raise SystemExit(main())
