#!/usr/bin/env python3
"""estacion_brazo.py con el segundo pick & place: de la cuna al depósito antes de cargar el cubo nuevo.

Va junto a estacion_brazo.py, pick_place_simple.py, ciclo_doble.py y pick_place_poses.json.

    python3 estacion_brazo_doble.py --broker 172.32.1.31 --estacion 1 --doble-desde 2

--doble-desde N: los N-1 primeros cambios hacen solo origen -> cuna (la primera vuelta de E1), y desde el N
hacen primero cuna -> depósito. Con --doble-desde 1 siempre hace los dos (E2, E3). Lo demás es de estacion_brazo.py.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ciclo_doble as cd  # noqa: E402
import estacion_brazo as eb  # noqa: E402


class EstacionDoble(eb.Estacion):
    """Cambia `transferir`: antes de cargar el cubo nuevo, saca el que haya en la cuna."""

    def __init__(self, args, brazo, datos, extra):
        super().__init__(args, brazo, datos)
        self.extra = extra
        self.ciclos_ok = 0  # cambios completos hechos
        self.primero_hecho = False  # cuna -> depósito ya hecho en el cambio en curso
        if extra.doble_desde >= 1 and cd.faltan_nuevas(datos):
            sys.exit("faltan poses por enseñar: " + ", ".join(cd.faltan_nuevas(datos)) + " (ciclo_doble.py ensenar ...)")

    def transferir(self):
        doble = self.ciclos_ok + 1 >= self.extra.doble_desde
        if doble and not self.primero_hecho:
            ok, motivo, hubo = cd.cuna_a_deposito(self.b, self.datos, self.a.vel, self.a.vel_fino, self.a.t_suelta,
                                                  self.extra.cuna_vacia, imprimir=lambda m: print(f"[E{self.a.estacion}]{m}", flush=True))
            if not ok:
                return False, motivo
            self.primero_hecho = True
            print(f"[E{self.a.estacion}] cuna → depósito {'hecho' if hubo else 'saltado (cuna vacía)'}", flush=True)
        ok, motivo = super().transferir()
        if ok:
            self.ciclos_ok += 1
            self.primero_hecho = False
        return ok, motivo


def main(argv=None):
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("--doble-desde", type=int, default=2)
    ap.add_argument("--cuna-vacia", choices=("saltar", "error"), default="saltar")
    mio, resto = ap.parse_known_args(sys.argv[1:] if argv is None else argv)
    eb.Estacion = lambda a, b, d: EstacionDoble(a, b, d, mio)  # main() de estacion_brazo usa este nombre
    return eb.main(resto)


if __name__ == "__main__":
    main()
