"""Lokale Referenzimplementierung des Mnemosyne-Vertrags mit SQLite-Transaktionen."""

import csv
import json
import os
import sqlite3
import subprocess
from contextlib import closing, contextmanager
from functools import lru_cache
from pathlib import Path

from .protocol import canonical, digest, fingerprint, key, now, validate_protocol


DEFAULT_DB = Path(__file__).resolve().parent / "state" / "mnemosyne.sqlite3"


def registry_path():
    return Path(os.environ.get("AEGIS_REGISTRY", DEFAULT_DB))


@lru_cache(maxsize=1)
def identity():
    if os.name == "nt":
        command = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "whoami.exe"
        output = subprocess.check_output([str(command), "/user", "/fo", "csv", "/nh"], text=True, timeout=5)
        return next(csv.reader(output.splitlines()))[1]
    return f"uid:{os.geteuid()}"


class Registry:
    def __init__(self, path):
        self.path = Path(path).resolve()

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS records (
                    kind TEXT NOT NULL, id TEXT NOT NULL, body BLOB NOT NULL, sha TEXT NOT NULL,
                    created TEXT NOT NULL, PRIMARY KEY (kind, id)
                );
                CREATE TABLE IF NOT EXISTS reservations (
                    request TEXT PRIMARY KEY, family TEXT NOT NULL, symbols TEXT NOT NULL,
                    window_start TEXT NOT NULL, window_end TEXT NOT NULL, state TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS audit (
                    sequence INTEGER PRIMARY KEY, event TEXT NOT NULL, request TEXT NOT NULL,
                    actor TEXT NOT NULL, created TEXT NOT NULL, details BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS observations (
                    request TEXT NOT NULL, session TEXT NOT NULL, capture BLOB NOT NULL, settlement BLOB,
                    PRIMARY KEY (request, session)
                );
            """)

    @contextmanager
    def connect(self, write=False):
        uri = self.path.as_uri() + ("?mode=rw" if write else "?mode=ro")
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
            db.row_factory = sqlite3.Row
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def get_on(db, kind, name):
        row = db.execute("SELECT body, sha, created FROM records WHERE kind=? AND id=?", (kind, name)).fetchone()
        if row is None:
            return None
        if digest(row["body"]) != row["sha"]:
            raise ValueError(f"Registereintrag {kind}/{name} ist beschädigt")
        return {"body": json.loads(row["body"]), "sha256": row["sha"], "created_at": row["created"]}

    def get(self, kind, name):
        with self.connect() as db:
            return self.get_on(db, kind, name)

    def require(self, kind, name):
        record = self.get(kind, name)
        if record is None:
            raise ValueError(f"Registereintrag fehlt: {kind}/{name}")
        return record

    @staticmethod
    def put_on(db, kind, name, body):
        old = Registry.get_on(db, kind, name)
        sha = fingerprint(body)
        if old is not None:
            if old["sha256"] != sha:
                raise ValueError(f"Unveränderliche Kennung bereits anders belegt: {kind}/{name}")
            return old
        created = now().isoformat()
        db.execute("INSERT INTO records VALUES (?,?,?,?,?)", (kind, name, canonical(body), sha, created))
        return {"body": body, "sha256": sha, "created_at": created}

    def put(self, kind, name, body):
        with self.connect(write=True) as db:
            return self.put_on(db, kind, name, body)

    def list(self, kind):
        with self.connect() as db:
            names = [row["id"] for row in db.execute("SELECT id FROM records WHERE kind=? ORDER BY id", (kind,))]
            return [(name, self.get_on(db, kind, name)) for name in names]

    def register(self, protocol):
        validate_protocol(protocol)
        name = f"{protocol['id']}@{protocol['version']}"
        with self.connect(write=True) as db:
            reference = self.put_on(db, "protocol", name, protocol)
            if protocol["scope"] == "research" and protocol["purpose"] == "confirmatory":
                family = protocol["hypothesis"]["family"]
                calibration = self.get_on(db, "laboratory", protocol["statistics"]["calibration_id"])
                if calibration is None:
                    raise ValueError("Null- und Power-Kalibrierung muss vor der Registrierung gespeichert sein")
                for row in db.execute("SELECT id, body FROM records WHERE kind='confirmation'"):
                    locked = json.loads(row["body"])
                    if locked["family"] == family and row["id"] != name:
                        previous, proposed = locked["window"], protocol["windows"]["development"]
                        if previous[0] < proposed[1] and proposed[0] < previous[1]:
                            raise ValueError("Überlappende bestätigende Forschung derselben Familie")
                self.put_on(db, "confirmation", name, {"family": family, "window": protocol["windows"]["development"],
                                                      "sha256": reference["sha256"], "calibration_sha256": calibration["sha256"]})
        return {"protocol": name, "sha256": reference["sha256"], "registered_at": reference["created_at"]}

    @staticmethod
    def audit_on(db, event, request, actor, details):
        db.execute("INSERT INTO audit(event,request,actor,created,details) VALUES (?,?,?,?,?)",
                   (event, request, actor, now().isoformat(), canonical(details)))

    def audit(self, event, request, details):
        with self.connect(write=True) as db:
            self.audit_on(db, event, request, identity(), details)

    def consume(self, request, protocol, actor):
        """Serielle Reservierung und Verbrauch vor dem ersten Lesen der geschützten Preise."""
        request = key(request)
        start, end = protocol["windows"]["holdout"]
        family = protocol["hypothesis"]["family"]
        symbols = set(protocol["strategy"]["symbols"])
        if protocol["scope"] == "fixture":
            family = "fixture/" + family
            symbols = {"fixture/" + symbol for symbol in symbols}
        reason = None
        with self.connect(write=True) as db:
            rows = db.execute("SELECT * FROM reservations WHERE window_start < ? AND window_end > ?", (end, start))
            if db.execute("SELECT 1 FROM reservations WHERE request=?", (request,)).fetchone():
                reason = "Der Auftrag hat sein Holdout-Kontingent bereits verbraucht"
            elif any(row["family"] == family or symbols.intersection(json.loads(row["symbols"])) for row in rows):
                reason = "Überlappendes Holdout-Fenster für verwandte Forschung oder Instrumente"
            elif protocol["scope"] == "research":
                for row in db.execute("SELECT id FROM records WHERE kind='legacy_access'"):
                    prior = self.get_on(db, "legacy_access", row["id"])["body"]
                    if (prior["start"] < end and start < prior["end"]
                            and (not prior["symbols"] or symbols.intersection(prior["symbols"]))):
                        reason = "Ein historisch protokollierter Zugriff überschneidet sich mit dem Holdout"
                        break
            if reason:
                self.audit_on(db, "holdout_denied", request, actor, {"reason": reason})
            else:
                db.execute("INSERT INTO reservations VALUES (?,?,?,?,?,?)",
                           (request, family, canonical(sorted(symbols)), start, end, "consumed"))
                self.audit_on(db, "holdout_reserved", request, actor, {"window": [start, end]})
                self.audit_on(db, "holdout_consumed", request, actor, {})
        if reason:
            raise ValueError(reason)

    def store_holdout(self, request, result, actor):
        with self.connect(write=True) as db:
            row = db.execute("SELECT state FROM reservations WHERE request=?", (request,)).fetchone()
            if row is None or row["state"] != "consumed":
                raise ValueError("Holdout hat keine offene Verarbeitung")
            record = self.put_on(db, "holdout", request, result)
            db.execute("UPDATE reservations SET state='result_recorded' WHERE request=?", (request,))
            self.audit_on(db, "holdout_result_recorded", request, actor, {"sha256": record["sha256"]})
            return record
