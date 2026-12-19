"""DXCC entity list from AD1C's cty.csv (https://www.country-files.com)."""
import csv
import os
import re

DATA = os.path.join(os.path.dirname(__file__), "data")


class Entity:
    def __init__(self, prefix, name, lat, lon):
        self.prefix, self.name, self.lat, self.lon = prefix, name, lat, lon


class Dxcc:
    def __init__(self, path=None):
        self.entities, self._prefix, self._exact = [], {}, {}
        with open(path or os.path.join(DATA, "cty.csv"), encoding="utf-8", errors="replace") as f:
            for row in csv.reader(f):
                if len(row) < 10:
                    continue
                # cty files store longitude as positive-west
                e = Entity(row[0].lstrip("*"), row[1], float(row[6]), -float(row[7]))
                if not row[0].startswith("*"):
                    self.entities.append(e)
                for tok in row[9].rstrip(";").split():
                    key = re.split(r"[(\[<{~]", tok)[0]
                    if key.startswith("="):
                        self._exact[key[1:]] = e
                    else:
                        self._prefix.setdefault(key, e)

    def lookup(self, call):
        call = call.strip().upper()
        if not call:
            return None
        if call in self._exact:
            return self._exact[call]
        parts = [p for p in call.split("/") if p not in ("P", "M", "QRP", "A", "MM", "AM")
                 and not p.isdigit()]
        if not parts or call.endswith(("/MM", "/AM")):
            return None
        base = min(parts, key=len)  # HA/DL1ABC -> HA
        for n in range(len(base), 0, -1):
            if base[:n] in self._prefix:
                return self._prefix[base[:n]]
        return None
