"""Analiza los datos J09-J11 de la pinza sin hardware; propone umbrales sin tocar jetcobot.json."""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import median

# Estados medidos: abierta, vacía (sin pieza) y con_pieza.
ESTADOS = ('abierta', 'vacia', 'con_pieza')
# Columnas del CSV J09-J11.
CAMPOS = ('estado', 'repeticion', 'consigna', 'velocidad', 'lectura', 'duracion_s', 'observacion_confirmada')


# Crea un CSV con n repeticiones vacías por estado.
def plantilla(ruta, n=5):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open('x', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        for estado in ESTADOS:
            for i in range(1, n + 1):
                w.writerow({'estado': estado, 'repeticion': i})


# Lectura típica y tolerancia por estado (solo filas confirmadas a la vista); `margen` se suma al error observado.
def analizar(filas, margen, minimo=5):
    if not math.isfinite(margen) or margen <= 0:
        raise ValueError('El margen adicional debe ser positivo y finito')
    grupos = {e: [] for e in ESTADOS}
    for r in filas:
        e = r['estado']
        if e not in grupos or r['observacion_confirmada'].strip().lower() != 'si':
            raise ValueError('Estado desconocido o ensayo no confirmado visualmente')
        rep = int(r['repeticion'])
        c, v, l, t = (float(r[k]) for k in ('consigna', 'velocidad', 'lectura', 'duracion_s'))
        if not all(math.isfinite(x) for x in (c,v,l,t)) or not (0 <= c <= 100 and 0 <= l <= 100 and 1 <= v <= 100 and t >= 0 and rep >= 1):
            raise ValueError('Datos fuera de rango')
        if any(a[0] == rep for a in grupos[e]):
            raise ValueError('Repetición duplicada')
        grupos[e].append((rep,c,v,l,t))
    if any(len(g) < minimo for g in grupos.values()):
        raise ValueError(f'Se necesitan al menos {minimo} ensayos confirmados por estado')
    if len({r[2] for g in grupos.values() for r in g}) != 1:
        raise ValueError('Usar una misma velocidad autorizada para comparar los tres estados')
    ordenes = {e: {r[1] for r in g} for e,g in grupos.items()}
    if any(len(s) != 1 for s in ordenes.values()) or ordenes['vacia'] != ordenes['con_pieza']:
        raise ValueError('Las dos condiciones de cierre requieren la misma consigna; no mezclar consignas')
    stats = {}
    for e,g in grupos.items():
        lecturas = [r[3] for r in g]; tiempos = [r[4] for r in g]
        m = median(lecturas)
        stats[e] = dict(n=len(g), consigna=next(iter(ordenes[e])), mediana=m, minimo=min(lecturas), maximo=max(lecturas), desviacion_max=max(abs(x-m) for x in lecturas), tiempo_mediana_s=median(tiempos), tiempo_max_s=max(tiempos))
    tol = math.ceil((max(s['desviacion_max'] for s in stats.values()) + margen)*1000)/1000
    separacion = abs(stats['vacia']['mediana'] - stats['con_pieza']['mediana'])
    razones = []
    if separacion <= 2*tol: razones.append('Lecturas de cierre vacío y con pieza no separables con esta tolerancia')
    if abs(stats['abierta']['mediana']-stats['con_pieza']['mediana']) <= 2*tol or abs(stats['abierta']['mediana']-stats['vacia']['mediana']) <= 2*tol:
        razones.append('Apertura no distinguible de un estado de cierre')
    # La consigna enviada y la lectura esperada van por separado (orden_abrir/orden_cerrar frente a abierta/vacia/con_pieza).
    velocidad = next(iter({r[2] for g in grupos.values() for r in g}))
    propuesta = None if razones else {**{e: stats[e]['mediana'] for e in ESTADOS}, 'tolerancia': tol,
                                      'orden_abrir': stats['abierta']['consigna'], 'orden_cerrar': stats['vacia']['consigna'],
                                      'velocidad': velocidad}
    return dict(modo='analisis_offline', estadisticas=stats, separacion_cierre=separacion, margen_adicional=margen, tolerancia_candidata=tol, motivos_bloqueo=razones, propuesta_pinza=propuesta, advertencia='Propuesta preliminar; validar con hardware autorizado y ensayos independientes. No modifica configuraciones.')


# CLI con subcomandos plantilla y analizar.
def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='accion', required=True)
    t = sub.add_parser('plantilla'); t.add_argument('csv', type=Path)
    a = sub.add_parser('analizar'); a.add_argument('csv', type=Path); a.add_argument('--margen', type=float, required=True); a.add_argument('--salida', type=Path, required=True)
    args=p.parse_args()
    try:
        if args.accion=='plantilla':
            plantilla(args.csv); print(args.csv); return 0
        with args.csv.open(newline='',encoding='utf-8-sig') as f:
            resultado=analizar(list(csv.DictReader(f)),args.margen)
        args.salida.parent.mkdir(parents=True,exist_ok=True)
        with args.salida.open('x', encoding='utf-8') as f: json.dump(resultado,f,indent=2,ensure_ascii=False,allow_nan=False)
        print(json.dumps(resultado,indent=2,ensure_ascii=False)); return 0 if resultado['propuesta_pinza'] else 1
    except (OSError,ValueError,KeyError,AttributeError,TypeError) as e:
        p.error(str(e))


if __name__=='__main__':
    raise SystemExit(main())
