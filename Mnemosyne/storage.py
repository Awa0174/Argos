from __future__ import annotations

import json
import os
import sqlite3
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .core import Actor, canonical, digest, identifier, new_id, now, require, sha256, words

SCHEMA_VERSION = 1
DB_NAME = "research.sqlite"
RUNTIME = Path(__file__).parent / "daten"
# Ein Register je Betriebsprofil, das alle Module teilen: Uebungsdaten in "pilot", echte Forschung in "archiv".
HOMES = {"fixture": "pilot", "research": "archiv"}
IMMUTABLE = ("settings", "objects", "versions", "links", "commands", "events", "aliases",
             "attempts", "terminals", "holdout_reservations")
SELECT = """SELECT o.id, o.kind, o.project, o.zone, o.owner, v.version, v.title, v.body,
                   v.sha256, v.author, v.recorded_at
            FROM objects o JOIN versions v ON v.id=o.id"""


def home(profile: str = "fixture", explicit=None) -> Path:
    """Der Registerordner fuer dieses Profil. Reihenfolge: ausdruecklicher Pfad, MNEMOSYNE_HOME, Standardordner."""
    require(profile in HOMES, "Unbekanntes Betriebsprofil.")
    return Path(explicit or os.getenv("MNEMOSYNE_HOME") or RUNTIME / HOMES[profile])


def unpack(row):
    if row is None:
        return None
    result = dict(row)
    result["body"] = json.loads(result["body"])
    return result


def reference(record: dict) -> dict:
    return {key: record[key] for key in ("id", "version", "sha256")}


def reparse(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


class Store:
    def __init__(self, root: Path | str):
        self.root = Path(root).absolute()
        self.file = self.root / DB_NAME

    def initialize(self, profile: str = "fixture"):
        require(profile in ("fixture", "research"), "Unbekanntes Betriebsprofil.")
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(not reparse(self.root) and not reparse(self.file), "Unzulässiger Registerpfad.")
        with self.connect(create=True) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                # The schema contains only complete CREATE statements. Execute them within BEGIN.
                ddl = Path(__file__).with_name("schema.v1.sql").read_text(encoding="utf-8")
                for sql in ddl.split(";"):
                    if sql.strip():
                        db.execute(sql)
                for table in IMMUTABLE:
                    for verb in ("UPDATE", "DELETE"):
                        db.execute(f"""CREATE TRIGGER {table}_{verb.lower()} BEFORE {verb} ON {table}
                                    BEGIN SELECT RAISE(ABORT, 'immutable'); END""")
                db.execute("INSERT INTO settings VALUES ('profile', ?)", (profile,))
                db.execute("INSERT INTO settings VALUES ('instance', ?)", (new_id(),))
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            self.check(db)
            require(self.profile(db) == profile, "Das Profil eines bestehenden Registers ist unveränderlich.",
                    "version_conflict")

    def existing_profile(self) -> str | None:
        """Das Profil eines vorhandenen Registers, sonst None. Liest nur. Eine leere oder noch nicht eingerichtete
        Datei (etwa nach einem abgebrochenen ersten Start) zaehlt als kein Register."""
        if not self.file.is_file() or not self.file.stat().st_size:
            return None
        require(not reparse(self.root) and not reparse(self.file), "Unzulässiger Registerpfad.")
        db = sqlite3.connect(f"{self.file.as_uri()}?mode=ro", uri=True, timeout=10)
        try:
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                return None
            self.check(db)
            return db.execute("SELECT value FROM settings WHERE key='profile'").fetchone()[0]
        finally:
            db.close()

    @staticmethod
    def check(db):
        require(db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION,
                "Unbekannte Datenbankversion. Initialisierung oder Migration erforderlich.", "unavailable")

    @contextmanager
    def connect(self, *, write=False, create=False):
        require(not reparse(self.root) and not reparse(self.file), "Unzulässiger Registerpfad.")
        mode = "rwc" if create else "rw" if write else "ro"
        require(create or self.file.is_file(), "Register fehlt. Zuerst initialisieren.", "unavailable")
        db = sqlite3.connect(f"{self.file.as_uri()}?mode={mode}", uri=True, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        db.create_function("fold", 1, str.casefold, deterministic=True)
        try:
            with db:
                if not create:
                    self.check(db)
                    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    @staticmethod
    def profile(db) -> str:
        return db.execute("SELECT value FROM settings WHERE key='profile'").fetchone()[0]

    @staticmethod
    def get(db, actor: Actor, object_id: str, version: int | None = None, kind: str | None = None):
        sql = SELECT + " WHERE o.id=? AND (? IS NULL OR v.version=?) ORDER BY v.version DESC LIMIT 1"
        row = db.execute(sql, (object_id, version, version)).fetchone()
        require(row and actor.sees(row["project"], row["zone"]) and (kind is None or row["kind"] == kind),
                "Forschungsobjekt nicht gefunden.", "not_found")
        return unpack(row)

    @staticmethod
    def put(db, actor: Actor, *, kind: str, project: str, zone: str, title: str, body: dict,
            object_id: str | None = None, prior: int = 0, at: str | None = None) -> dict:
        object_id = object_id or new_id()
        at = at or now()
        title = words(title, "Titel", 240)
        if prior == 0:
            db.execute("INSERT INTO objects VALUES (?,?,?,?,?,?)", (object_id, kind, project, zone, actor.name, at))
        else:
            last = Store.get(db, actor, object_id, kind=kind)
            require(last["version"] == prior and last["project"] == project and last["zone"] == zone,
                    "Eine neuere Fassung liegt vor.", "version_conflict")
        body_json = canonical(body).decode()
        body_digest = digest({"schema": 1, "kind": kind, "title": title, "body": body})
        db.execute("INSERT INTO versions VALUES (?,?,?,?,?,?,?)",
                   (object_id, prior + 1, title, body_json, body_digest, actor.name, at))
        return Store.get(db, actor, object_id)

    @staticmethod
    def edge(db, actor: Actor, source: dict, relation: str, target: dict) -> None:
        require(source["project"] == target["project"] and source["zone"] >= target["zone"],
                "Referenz liegt außerhalb des zulässigen Bereichs.", "forbidden")
        db.execute("INSERT INTO links VALUES (?,?,?,?,?,?,?)",
                   (source["id"], source["version"], relation, target["id"], target["version"], actor.name, now()))

    @staticmethod
    def event(db, actor: Actor, operation: str, result: dict, request_id: str) -> None:
        last = db.execute("SELECT seq, sha256 FROM events ORDER BY seq DESC LIMIT 1").fetchone()
        envelope = {
            "schema_version": 1, "event_id": new_id(), "event_type": operation, "producer_id": actor.name,
            "occurred_at": now(), "correlation_id": request_id, "project": result["project"],
            "zone": result["zone"], "payload": reference(result), "sequence": last["seq"] + 1 if last else 1,
            "previous": last["sha256"] if last else "0" * 64,
        }
        db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
            envelope["sequence"], envelope["event_id"], operation, actor.name, envelope["occurred_at"],
            result["project"], result["zone"], result["id"], result["version"], canonical(envelope).decode(),
            envelope["previous"], digest(envelope),
        ))

    def command(self, actor: Actor, operation: str, payload: dict, apply, request_id: str | None = None) -> dict:
        request_id = identifier(request_id) if request_id is not None else new_id()
        fingerprint = digest([operation, payload])
        with self.connect(write=True) as db:
            previous = db.execute("SELECT fingerprint,result FROM commands WHERE actor=? AND request_id=?",
                                  (actor.name, request_id)).fetchone()
            if previous:
                require(previous["fingerprint"] == fingerprint, "Abweichender Inhalt für dieselbe Befehls-ID.",
                        "version_conflict")
                receipt = json.loads(previous["result"])
                return self.get(db, actor, receipt["id"], receipt["version"])
            result = apply(db)
            self.event(db, actor, operation, result, request_id)
            db.execute("INSERT INTO commands VALUES (?,?,?,?)",
                       (actor.name, request_id, fingerprint, canonical(reference(result)).decode()))
            return result

    def blob_path(self, zone: str, key: str) -> Path:
        require(zone in ("A", "B", "C", "D") and len(key) == 64 and set(key) <= set("0123456789abcdef"),
                "Ungültiger Artefaktschlüssel.")
        path = self.root / "vault" / zone / key[:2] / key
        require(all(not reparse(p) for p in (path, *list(path.parents)[:4])), "Unzulässiger Artefaktpfad.")
        return path

    def stage(self, zone: str, data: bytes) -> dict:
        require(isinstance(data, bytes), "Artefakte müssen Bytes sein.")
        key = sha256(data)
        target = self.blob_path(zone, key)
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if not target.exists():
            handle = tempfile.NamedTemporaryFile(dir=target.parent, prefix=".staging-", delete=False)
            temp = Path(handle.name)
            try:
                with handle:
                    handle.write(data)
                    handle.flush()
                    os.fsync(handle.fileno())
                # Concurrent writers can only publish identical bytes for this digest.
                os.replace(temp, target)
            except PermissionError:
                if not target.is_file():
                    raise
            finally:
                temp.unlink(missing_ok=True)
        self.read_blob(zone, {"sha256": key, "bytes": len(data)})
        return {"sha256": key, "bytes": len(data)}

    def read_blob(self, zone: str, metadata: dict) -> bytes:
        target = self.blob_path(zone, metadata["sha256"])
        require(target.is_file() and target.stat().st_size == metadata["bytes"],
                "Artefakt fehlt oder hat eine abweichende Größe.", "missing_artifact")
        data = target.read_bytes()
        require(sha256(data) == metadata["sha256"], "Artefaktprüfsumme weicht ab.", "integrity_error")
        return data
