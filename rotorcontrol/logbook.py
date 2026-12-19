"""Contact / signal report log stored in SQLite, with CSV and ADIF export."""
import csv
import sqlite3
from datetime import datetime, timezone

FIELDS = ["utc", "call", "freq", "mode", "rst_sent", "rst_rcvd", "grid", "azimuth", "km", "notes"]
HEADERS = ["UTC", "Call", "MHz", "Mode", "RST sent", "RST rcvd", "Grid", "Az °", "km", "Notes"]
BANDS = [(1.8, 2, "160m"), (3.5, 4, "80m"), (5.06, 5.45, "60m"), (7, 7.3, "40m"),
         (10.1, 10.15, "30m"), (14, 14.35, "20m"), (18.068, 18.168, "17m"), (21, 21.45, "15m"),
         (24.89, 24.99, "12m"), (28, 29.7, "10m"), (50, 54, "6m"), (70, 71, "4m"),
         (144, 148, "2m"), (420, 450, "70cm"), (1240, 1300, "23cm")]


EST_MARK = "[grid est.]"   # grid was derived from the callsign, not reported by the station


def band_for(freq):
    try:
        f = float(str(freq).replace(",", "."))
    except ValueError:
        return ""
    return next((b for lo, hi, b in BANDS if lo <= f <= hi), "")


class Logbook:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, %s)" % ", ".join(FIELDS))

    def add(self, **row):
        row.setdefault("utc", datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))
        with self.db:
            self.db.execute("INSERT INTO log (%s) VALUES (%s)" % (",".join(FIELDS), ",".join("?" * len(FIELDS))),
                            [row.get(f, "") for f in FIELDS])

    def rows(self):
        """Newest first: (id, utc, call, ...)."""
        return self.db.execute("SELECT id,%s FROM log ORDER BY utc DESC, id DESC" % ",".join(FIELDS)).fetchall()

    def delete(self, row_id):
        with self.db:
            self.db.execute("DELETE FROM log WHERE id=?", (row_id,))

    def export_csv(self, path):
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(HEADERS)
            w.writerows(r[1:] for r in reversed(self.rows()))

    def export_adif(self, path):
        def tag(name, value):
            value = str(value).encode("ascii", "replace").decode()
            return f"<{name}:{len(value)}>{value} " if value else ""

        with open(path, "w", encoding="ascii", newline="\r\n") as f:
            f.write("RotorControl export\n<ADIF_VER:5>3.1.4 <EOH>\n")
            for r in reversed(self.rows()):
                d = dict(zip(FIELDS, r[1:]))
                date, clock = d["utc"].split()
                estimated = EST_MARK in (d["notes"] or "")
                if estimated:  # an estimated square must not be exported as a real GRIDSQUARE
                    d["grid"], d["notes"] = "", d["notes"].replace(EST_MARK, "").strip()
                f.write(tag("CALL", d["call"]) + tag("QSO_DATE", date.replace("-", ""))
                        + tag("TIME_ON", clock.replace(":", "")) + tag("FREQ", str(d["freq"]).replace(",", "."))
                        + tag("BAND", band_for(d["freq"])) + tag("MODE", d["mode"])
                        + tag("RST_SENT", d["rst_sent"]) + tag("RST_RCVD", d["rst_rcvd"])
                        + tag("GRIDSQUARE", d["grid"]) + tag("ANT_AZ", d["azimuth"])
                        + tag("DISTANCE", d["km"]) + tag("COMMENT", d["notes"]) + "<EOR>\n")
