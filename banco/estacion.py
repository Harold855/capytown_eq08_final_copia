"""Corre un intercambio de una estación en el banco sintético y muestra los pasos."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from app_equipo.estrategia import EstrategiaDeCambio, INTERCAMBIOS
from app_equipo.geometria import PoseDock, cargar_mesa
from .tanda import BrazoBanco, Reloj, mesa_ficticia


# CLI: estación, --ranura y --pose (dx dy dth).
def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("estacion", type=int, choices=range(1,5))
    p.add_argument("--ranura", type=int, choices=range(4), default=0)
    p.add_argument("--pose", type=float, nargs=3, default=(0.,0.,0.),
                   metavar=("DX_M", "DY_M", "DTH_GRADOS"))
    p.add_argument("--mesas", type=Path, help="JSON de mesas medidas. Se mantiene el brazo ficticio")
    args = p.parse_args()
    mesa = (cargar_mesa(json.loads(args.mesas.read_text(encoding="utf-8"))[f"E{args.estacion}"],
                        args.estacion) if args.mesas else mesa_ficticia())
    reloj = Reloj()
    brazo = BrazoBanco(reloj, .2)
    estrategia = EstrategiaDeCambio(args.estacion, mesa, brazo, args.ranura, 50, reloj)
    r = estrategia.cambiar(PoseDock(*args.pose), INTERCAMBIOS[args.estacion][0])
    print(json.dumps({"modo": "sintetico", "resultado": asdict(r), "pasos_confirmados":
          [{"t": t, **asdict(paso)} for paso,t in estrategia.ultimo_registro]}, indent=2))
    return 0 if r.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
