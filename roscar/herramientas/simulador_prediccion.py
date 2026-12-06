"""Port a Python del simulador de la pestaña «Simulador» del HTML del docente, para la predicción firmada.

  python -m roscar.herramientas.simulador_prediccion --tswap 6 --semilla 28 --vueltas 4
  python -m roscar.herramientas.simulador_prediccion --sd 1,1 --sa=-1 ... --json   (los negativos con coma: --sa=-0,3)

Reproduce el bloque `SIM-START … SIM-END` del HTML (mismo generador mulberry32, mismas fórmulas y mismo orden de
llamadas al azar), así que una semilla da la misma corrida que la página. Calcula lo que la página no muestra directo:
reintentos totales y tiempo de cada vuelta. La tabla «40 corridas» usa las semillas `semilla·1000 + n` (n = 1…40).
Constantes del simulador, no ajustables: v = 0,10 m/s, ω = 0,5 rad/s, tolerancia angular 6°, +4 s por reintento.
El simulador no modela fallos del brazo: el único dato del brazo es el tiempo de intercambio (`tswap`).
Sin pit no hay reintentos: una llegada fuera de tolerancia es una pieza caída (`llegadas_fuera_de_tolerancia`)."""
import argparse
import json
import math
from dataclasses import dataclass

DEG = math.pi / 180
DOCKS = ((.40, .40), (2.40, .40), (2.40, 2.40), (.40, 2.40))
NOMH = (-math.pi / 2, 0., math.pi / 2, math.pi)           # rumbo nominal al llegar a cada dock
SIDE = DOCKS[1][0] - DOCKS[0][0]
V, W, HTOL, RETRY_T = .10, .5, 6., 4.
MODOS = {"sin_pit": "open", "reset": "reset", "recal": "recal"}
_M = 0xFFFFFFFF


@dataclass
class Parametros:
    sd: float = 1.          # error real de escala, distancia (%)
    sa: float = -1.2        # error real de escala, giro (%)
    sdd: float = .5         # ruido por tramo (%)
    sth: float = .4         # ruido por giro (°)
    tag: float = .5         # ruido de la medición con tag (cm)
    alpha: float = .35      # paso de calibración
    tol: float = 4.         # tolerancia de acople (cm)
    tswap: float = 6.       # tiempo de intercambio (s)
    laps: int = 4
    seed: int = 7


def _imul(a, b):
    return (a * b) & _M


def mulberry32(semilla):
    estado = [semilla & _M]

    def siguiente():
        a = (estado[0] + 0x6D2B79F5) & _M
        estado[0] = a
        t = _imul(a ^ (a >> 15), 1 | a)
        t = ((t + _imul(t ^ (t >> 7), 61 | t)) & _M) ^ t
        return ((t ^ (t >> 14)) & _M) / 4294967296
    return siguiente


class Azar:
    def __init__(self, semilla):
        self.u = mulberry32(semilla)

    def n(self):
        x = 0.
        while not x:
            x = self.u()
        return math.sqrt(-2 * math.log(x)) * math.cos(2 * math.pi * self.u())


def wrap(a):
    while a > math.pi:
        a -= 2 * math.pi
    while a < -math.pi:
        a += 2 * math.pi
    return a


def simular(p, modo, vueltas, semilla):
    """Lista de paradas, una por dock visitado. `modo`: 'open' (sin pit), 'reset' o 'recal'."""
    R = Azar(semilla)
    sd, sa = 1 + p.sd / 100, 1 + p.sa / 100
    tag, tag_a = p.tag / 100, .4 * DEG

    def medir(T):
        return (T[0] + R.n() * tag, T[1] + R.n() * tag, T[2] + R.n() * tag_a)

    T = (DOCKS[0][0], DOCKS[0][1], NOMH[0])
    cd = ca = 1.
    t = 0.
    B = T if modo == "open" else medir(T)
    retry = False
    registros = []
    for k in range(4 * vueltas):
        s, s2 = k % 4, (k + 1) % 4
        pit = p.tswap + (RETRY_T if retry else 0.)
        r = {"k": k, "lap": k // 4, "estacion": s + 1, "reintento": retry, "pit_s": pit, "t0": t}
        t += pit
        if modo == "open":
            B = (DOCKS[s][0], DOCKS[s][1], NOMH[s])
            phi, L = math.pi / 2, SIDE
        else:
            dx, dy = DOCKS[s2][0] - B[0], DOCKS[s2][1] - B[1]
            phi, L = wrap(math.atan2(dy, dx) - B[2]), math.hypot(dx, dy)
        phi_w, l_w = phi / ca, L / cd
        phi_act = phi_w * sa + R.n() * p.sth * DEG
        l_act = l_w * sd * (1 + R.n() * p.sdd / 100)
        th = T[2] + phi_act + R.n() * .3 * DEG
        fin = (T[0] + l_act * math.cos(th), T[1] + l_act * math.sin(th), th)
        t += abs(phi_w) / W + l_w / V
        r["t1"] = t
        r["err_cm"] = math.hypot(fin[0] - DOCKS[s2][0], fin[1] - DOCKS[s2][1]) * 100
        r["err_deg"] = abs(wrap(fin[2] - NOMH[s2])) / DEG
        r["ok"] = r["err_cm"] <= p.tol and r["err_deg"] <= HTOL
        T, retry = fin, False
        if modo != "open":
            Ma = medir(fin)
            if modo == "recal":
                d_med = math.hypot(Ma[0] - B[0], Ma[1] - B[1])
                a_med = wrap(Ma[2] - B[2])
                cd += p.alpha * (d_med / l_w - cd)
                ca += p.alpha * (a_med / phi_w - ca)
            if r["ok"]:
                B = Ma
            else:
                retry = True
                T = (DOCKS[s2][0] + R.n() * .006, DOCKS[s2][1] + R.n() * .006, NOMH[s2] + R.n() * .5 * DEG)
                B = medir(T)
        r["cd"], r["ca"] = cd, ca
        registros.append(r)
    return registros


def tiempos_por_vuelta(registros, vueltas):
    """Segundos de cada vuelta: de la llegada de la anterior a la llegada a E1 de esta."""
    cortes = [0.] + [registros[4 * v + 3]["t1"] for v in range(vueltas)]
    return [cortes[v + 1] - cortes[v] for v in range(vueltas)]


def comparar(p, corridas=40):
    """La tabla de la página (promedio de 40 corridas) más reintentos y tiempo de cada vuelta."""
    salida = {}
    for nombre, modo in MODOS.items():
        por_vuelta = [[] for _ in range(p.laps)]
        todos, fallos, reintentos, tiempo, t_vuelta = [], 0, 0, 0., [0.] * p.laps
        for n in range(corridas):
            recs = simular(p, modo, p.laps, p.seed * 1000 + n + 1)
            for x in recs:
                por_vuelta[x["lap"]].append(x["err_cm"])
                todos.append(x["err_cm"])
                fallos += not x["ok"]
                reintentos += x["reintento"]
            tiempo += recs[-1]["t1"] / p.laps
            t_vuelta = [a + b for a, b in zip(t_vuelta, tiempos_por_vuelta(recs, p.laps))]
        media = lambda a: sum(a) / len(a)
        todos.sort()
        salida[nombre] = {"error_medio_cm": media(todos), "p90_cm": todos[int(.9 * (len(todos) - 1))],
                          "ultima_vuelta_cm": media(por_vuelta[-1]), "fuera_de_tolerancia_pct": 100 * fallos / len(todos),
                          "tiempo_por_vuelta_s": tiempo / corridas, "reintentos_totales": reintentos / corridas,
                          "llegadas_fuera_de_tolerancia_por_corrida": fallos / corridas,
                          "tiempo_de_cada_vuelta_s": [v / corridas for v in t_vuelta]}
    return salida


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for nombre, defecto, ayuda in (("sd", 1., "error real de escala, distancia (%)"), ("sa", -1.2, "error real de escala, giro (%)"),
                                   ("sdd", .5, "ruido por tramo (%)"), ("sth", .4, "ruido por giro (°)"),
                                   ("tag", .5, "ruido de la medición con tag (cm)"), ("alpha", .35, "paso de calibración"),
                                   ("tol", 4., "tolerancia de acople (cm)"), ("tswap", 6., "tiempo de intercambio (s)")):
        ap.add_argument("--" + nombre, type=lambda v: float(v.replace(",", ".")), default=defecto, help=ayuda)
    ap.add_argument("--vueltas", type=int, default=4)
    ap.add_argument("--semilla", type=int, default=7)
    ap.add_argument("--estrategia", choices=list(MODOS), help="muestra una sola corrida de esa estrategia con la semilla dada")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not 1 <= a.vueltas <= 20 or not 1 <= a.semilla <= 9999:
        ap.error("Vueltas de 1 a 20 y semilla de 1 a 9999")
    p = Parametros(a.sd, a.sa, a.sdd, a.sth, a.tag, a.alpha, a.tol, a.tswap, a.vueltas, a.semilla)
    if a.estrategia:
        recs = simular(p, MODOS[a.estrategia], p.laps, p.seed)
        resumen = {"estrategia": a.estrategia, "semilla": p.seed, "t_total_s": recs[-1]["t1"],
                   "llegadas_correctas": f"{sum(r['ok'] for r in recs)}/{len(recs)}",
                   "reintentos": sum(r["reintento"] for r in recs), "tiempo_de_cada_vuelta_s": tiempos_por_vuelta(recs, p.laps),
                   "ultima_llegada": {"error_cm": recs[-1]["err_cm"], "error_deg": recs[-1]["err_deg"]}}
    else:
        resumen = {"parametros": p.__dict__, "promedio_40_corridas": comparar(p)}
    if a.json:
        print(json.dumps(resumen, indent=2, ensure_ascii=False))
        return 0
    if a.estrategia:
        print(f"{a.estrategia} · semilla {p.seed}: t = {resumen['t_total_s']:.0f} s · llegadas {resumen['llegadas_correctas']} · "
              f"reintentos {resumen['reintentos']} · última llegada {resumen['ultima_llegada']['error_cm']:.1f} cm, "
              f"{resumen['ultima_llegada']['error_deg']:.1f}°")
        print("tiempo de cada vuelta (s):", ", ".join(f"{v:.1f}" for v in resumen["tiempo_de_cada_vuelta_s"]))
        return 0
    print(f"{'estrategia':8s} {'error medio':>11s} {'P90':>6s} {'última':>7s} {'fuera tol.':>10s} {'t/vuelta':>8s} {'reintentos':>10s} {'fallos':>7s}")
    for nombre, f in resumen["promedio_40_corridas"].items():
        print(f"{nombre:8s} {f['error_medio_cm']:9.1f} cm {f['p90_cm']:5.1f} {f['ultima_vuelta_cm']:7.1f} "
              f"{f['fuera_de_tolerancia_pct']:9.0f}% {f['tiempo_por_vuelta_s']:7.0f}s {f['reintentos_totales']:10.1f} "
              f"{f['llegadas_fuera_de_tolerancia_por_corrida']:7.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
