"""Persistencia por tanda para la misión y su tablero local."""
from csv import DictWriter
from dataclasses import asdict
import json
from pathlib import Path
from shutil import copyfile


class RegistroTanda:
    CAMPOS = ("origen", "vuelta", "estacion", "etapa", "freno", "salida", "duracion_s",
              "en_10s", "completo", "reset_confirmado", "detalle_reset", "estado_al_pedir",
              "espera_estacion_s", "mediciones_s", "reset_s", "solicitudes", "rechazos_previos",
              "correcciones", "reintentos",
              "antes_dx", "antes_dy", "antes_dth", "despues_dx", "despues_dy", "despues_dth",
              "cd", "ca", "acoplar_s", "esperar_s", "intercambiar_s", "confirmar_s", "salir_s",
              "error", "tiempo_hasta_fallo_s")

    def __init__(self, destino, origen):
        if origen not in ("banco", "laboratorio"):
            raise ValueError("Identificar el origen de los datos")
        self.destino, self.origen = Path(destino), origen
        self.destino.mkdir(parents=True, exist_ok=False)
        self.eventos = self.destino / "eventos.jsonl"
        self.eventos.touch()
        with (self.destino / "pits.csv").open("w", encoding="utf-8", newline="") as archivo:
            DictWriter(archivo, fieldnames=self.CAMPOS).writeheader()
        copyfile(Path(__file__).with_name("tablero.html"), self.destino / "index.html")

    def __call__(self, evento):
        with self.eventos.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps({"origen": self.origen, **evento}, default=asdict) + "\n")
        if "pit" in evento:
            pit = evento["pit"]
            fila = {k: v for k, v in pit.items() if k in self.CAMPOS}
            fila["origen"] = self.origen
            for momento in ("antes", "despues"):
                if momento in pit:
                    fila.update({momento + "_" + k: v for k, v in asdict(pit[momento]).items()})
            fila.update({fase + "_s": segundos for fase, segundos in pit["fases_s"].items()})
            with (self.destino / "pits.csv").open("a", encoding="utf-8", newline="") as archivo:
                DictWriter(archivo, fieldnames=self.CAMPOS).writerow(fila)
