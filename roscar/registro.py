"""Evidencia local de una tanda: eventos, los cinco CSV del reto, estado para el tablero y el tablero mismo."""
from csv import DictReader, DictWriter
from dataclasses import asdict
import json
from math import hypot
import os
from pathlib import Path
from shutil import copyfile
from threading import Lock
from time import monotonic, time

from app_equipo.estrategia import INTERCAMBIOS

PITS = ("origen", "vuelta", "estacion", "etapa", "llegada_ts", "salida_ts", "freno", "salida", "duracion_s",
        "en_10s", "completo", "reset_confirmado", "detalle_reset", "estado_al_pedir", "pieza_trae", "pieza_dejo",
        "espera_estacion_s", "mediciones_s", "reset_s", "solicitudes", "rechazos_previos",
        "correcciones", "reintentos", "fases_excedidas",
        "antes_dx", "antes_dy", "antes_dth", "despues_dx", "despues_dy", "despues_dth",
        "error_antes_m", "error_despues_m",
        "cd", "ca", "acoplar_s", "esperar_s", "intercambiar_s", "confirmar_s", "salir_s",
        "error", "tiempo_hasta_fallo_s")
VUELTAS = ("vuelta", "inicio_ts", "fin_ts", "tiempo_s", "s1_s", "s2_s", "s3_s", "s4_s", "intervenciones", "valida")
INTERVENCIONES = ("ts", "tipo", "origen", "descripcion")
MENSAJES = ("ts", "direccion", "topico", "carga")
SENSORES = ("ts", "x", "y", "th_deg", "v", "w", "ax", "ay", "az", "gz", "bateria")
ARCHIVOS = {"pits.csv": PITS, "vueltas.csv": VUELTAS, "intervenciones.csv": INTERVENCIONES,
            "mensajes.csv": MENSAJES, "sensores.csv": SENSORES}
ORIGENES_INTERVENCION = ("web", "juez")


class RegistroTanda:
    """Se usa como `registro` de la carrera (callable) y recibe además mensajes, intervenciones y sensores."""
    CAMPOS = PITS

    def __init__(self, destino, origen, pared=time, reloj=monotonic):
        if origen not in ("banco", "laboratorio"):
            raise ValueError("Identificar el origen de los datos")
        self.destino, self.origen = Path(destino), origen
        self.pared, self._desfase = pared, pared() - reloj()
        self.destino.mkdir(parents=True, exist_ok=False)
        self._candado = Lock()
        self.eventos = self.destino / "eventos.jsonl"
        self.eventos.touch()
        for nombre, campos in ARCHIVOS.items():
            with (self.destino / nombre).open("w", encoding="utf-8", newline="") as archivo:
                DictWriter(archivo, fieldnames=campos).writeheader()
        self._estado = {"origen": origen, "estaciones": {}}
        self._llegadas, self._salidas, self._cerradas = {}, {}, 0
        self._guardar_estado()
        copyfile(Path(__file__).with_name("tablero.html"), self.destino / "index.html")

    def ts(self, instante):
        return instante + self._desfase

    def _anexar(self, nombre, fila):
        with self._candado, (self.destino / nombre).open("a", encoding="utf-8", newline="") as archivo:
            DictWriter(archivo, fieldnames=ARCHIVOS[nombre], extrasaction="ignore").writerow(fila)

    def _guardar_estado(self):
        temporal = self.destino / "estado.json.tmp"
        temporal.write_text(json.dumps(self._estado, default=asdict), encoding="utf-8")
        os.replace(temporal, self.destino / "estado.json")  # el tablero nunca lee un archivo a medias

    def estado(self, **campos):
        with self._candado:
            self._estado.update(campos)
            self._estado["actualizado_ts"] = self.pared()
            self._guardar_estado()

    def __call__(self, evento):
        with self._candado, self.eventos.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps({"origen": self.origen, **evento}, default=asdict) + "\n")
        if "fase" in evento:
            self.estado(fase=evento["fase"], **{k: evento[k] for k in ("vuelta", "estacion") if k in evento})
        if "pit" in evento:
            self._pit(evento["pit"], evento["evento"] == "pit_registrado")

    def _pit(self, pit, completado):
        fila = {k: v for k, v in pit.items() if k in PITS}
        fila["origen"] = self.origen
        for momento in ("antes", "despues"):
            if momento in pit:
                fila.update({f"{momento}_{k}": v for k, v in asdict(pit[momento]).items()})
                fila[f"error_{momento}_m"] = hypot(pit[momento].dx, pit[momento].dy)
        fila.update({f"{fase}_s": s for fase, s in pit["fases_s"].items()})
        fila["fases_excedidas"] = ";".join(f"{f}:+{s:.2f}" for f, s in pit.get("excesos_s", {}).items())
        if "freno" in pit:
            fila["llegada_ts"] = self.ts(pit["freno"])
        if "salida" in pit:
            fila["salida_ts"] = self.ts(pit["salida"])
        if completado:
            fila["pieza_trae"], fila["pieza_dejo"] = INTERCAMBIOS[pit["estacion"]]
        self._anexar("pits.csv", fila)
        n = pit["estacion"]
        self.estado(ultimo_pit={**{k: pit.get(k) for k in ("vuelta", "estacion", "duracion_s", "en_10s", "error")},
                                "intercambio_s": pit["fases_s"].get("intercambiar")},
                    estaciones={**self._estado["estaciones"],
                                str(n): {**self._estado["estaciones"].get(str(n), {}), "pit_s": pit.get("duracion_s"),
                                         "error_antes_m": fila.get("error_antes_m"), "error_despues_m": fila.get("error_despues_m")}},
                    **({"pieza": INTERCAMBIOS[n][1], "cd": pit["cd"], "ca": pit["ca"]} if completado else {}))
        if completado:
            self._vuelta(pit)

    def _vuelta(self, pit):
        v, n = pit["vuelta"], pit["estacion"]
        self._llegadas.setdefault(v, {})[n] = self.ts(pit["freno"])
        self._salidas.setdefault(v, {})[n] = self.ts(pit["salida"])
        if n != 4:
            return
        ll, inicio, fin = self._llegadas[v], self._llegadas[v].get(1), self._salidas[v][4]
        completa = set(ll) == {1, 2, 3, 4}
        sectores = ([ll[2] - ll[1], ll[3] - ll[2], ll[4] - ll[3], fin - ll[4]] if completa else [None] * 4)
        intervenciones = self._contar_intervenciones(inicio, fin)
        self._anexar("vueltas.csv", dict(vuelta=v, inicio_ts=inicio, fin_ts=fin, tiempo_s=None if inicio is None else fin - inicio,
                                         **{f"s{i + 1}_s": s for i, s in enumerate(sectores)},
                                         intervenciones=intervenciones, valida=completa))
        self._cerradas += 1
        self.estado(vuelta_cerrada=v, vueltas_cerradas=self._cerradas)

    def _filas_intervenciones(self):
        """Se lee del archivo: otra herramienta (declarar_intervencion) también escribe en él."""
        with self._candado, (self.destino / "intervenciones.csv").open(encoding="utf-8", newline="") as archivo:
            return list(DictReader(archivo))

    def _contar_intervenciones(self, inicio, fin):
        if inicio is None:
            return None
        return sum(1 for f in self._filas_intervenciones() if inicio <= float(f["ts"]) <= fin)

    def intervencion(self, tipo, origen, descripcion, ts=None):
        if origen not in ORIGENES_INTERVENCION:
            raise ValueError(f"El origen de una intervención es {ORIGENES_INTERVENCION}")
        ts = self.pared() if ts is None else ts
        self._anexar("intervenciones.csv", dict(ts=ts, tipo=tipo, origen=origen, descripcion=descripcion))
        self.estado(intervenciones=len(self._filas_intervenciones()))

    def mensaje(self, direccion, topico, carga):
        """direccion: 'tx' (publicado por el carrito) o 'rx' (recibido). Alimenta mensajes.csv y el estado del tablero."""
        if direccion not in ("tx", "rx"):
            raise ValueError("direccion debe ser tx o rx")
        self._anexar("mensajes.csv", dict(ts=self.pared(), direccion=direccion, topico=topico,
                                          carga=json.dumps(carga, default=asdict, ensure_ascii=False)))
        self._estado_desde(topico, carga)

    def _estado_desde(self, topico, carga):
        partes = topico.split("/")
        canal = partes[-1]
        if canal == "bandera":
            self.estado(bandera=carga.get("bandera"))
        elif canal == "turno" and partes[1].startswith("eq"):
            self.estado(autorizado=carga.get("autorizado"))
        elif canal == "enlace":
            self.estado(enlace=carga.get("conectado"))
        elif canal == "telemetria":
            self.estado(telemetria=carga)
        elif canal == "estado" and partes[1] == "estacion":
            est = self._estado["estaciones"]
            self.estado(estaciones={**est, partes[2]: {**est.get(partes[2], {}), "estado": carga.get("estado")}})

    def sensor(self, fila):
        self._anexar("sensores.csv", fila)
