from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
import zipfile
from ctypes import wintypes
from pathlib import Path

from .core import ResearchError, canonical, digest, new_id, now, require
from .storage import DB_NAME, Store, reparse

CHUNK_SIZE = 1024 * 1024
VAULT_FILE = re.compile(r"vault/([ABCD])/([0-9a-f]{2})/([0-9a-f]{64})\Z")


class DataBlob(ctypes.Structure):
    _fields_ = [("length", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(data: bytes, *, decrypt=False) -> bytes:
    require(os.name == "nt", "Verschlüsselte Sicherungen verwenden Windows DPAPI.", "unavailable")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    pointer = ctypes.POINTER(DataBlob)
    function.argtypes = [pointer, ctypes.c_void_p, pointer, ctypes.c_void_p, ctypes.c_void_p,
                         wintypes.DWORD, pointer]
    function.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    source = DataBlob(len(data), buffer)
    target = DataBlob()
    if not function(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)):
        raise ResearchError("integrity_error" if decrypt else "unavailable",
                            f"Windows-DPAPI hat den Vorgang abgelehnt (Code {ctypes.get_last_error()}).")
    try:
        return ctypes.string_at(target.data, target.length)
    finally:
        kernel.LocalFree(target.data)


def verify(registry):
    require(registry.actor.role in {"operator", "auditor"} and registry.actor.projects is None,
            "Integritätsprüfung benötigt Registerzugang.", "forbidden")
    store = registry.store
    with store.connect() as db:
        return verify_connection(store, db)


def verify_connection(store, db):
    require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and not db.execute(
        "PRAGMA foreign_key_check").fetchone(), "Datenbankintegrität fehlgeschlagen.", "integrity_error")
    previous, expected_seq = "0" * 64, 1
    for row in db.execute("SELECT * FROM events ORDER BY seq"):
        envelope = json.loads(row["payload"])
        expected = {"schema_version": 1, "sequence": expected_seq, "previous": previous, "event_id": row["id"],
                    "event_type": row["type"], "producer_id": row["actor"], "occurred_at": row["at"],
                    "project": row["project"], "zone": row["zone"]}
        require(all(envelope.get(k) == v for k, v in expected.items()) and row["seq"] == expected_seq
                and row["previous"] == previous and row["sha256"] == digest(envelope),
                "Auditkette ist inkonsistent.", "integrity_error")
        proof = db.execute("SELECT sha256 FROM versions WHERE id=? AND version=?",
                           (row["record_id"], row["record_version"])).fetchone()
        require(proof and envelope["payload"] == {"id": row["record_id"], "version": row["record_version"],
                                                  "sha256": proof["sha256"]},
                "Auditreferenz ist inkonsistent.", "integrity_error")
        previous, expected_seq = row["sha256"], expected_seq + 1
    verified = {}
    version_count = 0
    for row in db.execute("SELECT o.kind,o.zone,v.title,v.body,v.sha256 FROM versions v JOIN objects o ON o.id=v.id"):
        body = json.loads(row["body"])
        require(row["sha256"] == digest({"schema": 1, "kind": row["kind"], "title": row["title"], "body": body}),
                "Objektprüfsumme weicht ab.", "integrity_error")
        version_count += 1
        if row["kind"] == "artifact":
            path = store.blob_path(row["zone"], body["sha256"])
            if path not in verified:
                store.read_blob(row["zone"], body)
                verified[path] = body["bytes"]
            require(verified[path] == body["bytes"], "Inkonsistente Artefaktgröße.", "integrity_error")
    return {"ok": True, "events": expected_seq - 1, "audit_head": previous,
            "versions": version_count, "artifact_files": len(verified), "artifact_bytes": sum(verified.values())}


def audit(registry, *, limit=100):
    require(registry.actor.role in {"operator", "auditor"} and registry.actor.projects is None,
            "Audit benötigt Registerzugang.", "forbidden")
    require(type(limit) is int and 1 <= limit <= 500, "Ungültige Auditgrenze.")
    with registry.store.connect() as db:
        return [{"envelope": json.loads(row["payload"]), "sha256": row["sha256"]} for row in
                db.execute("SELECT * FROM events ORDER BY seq DESC LIMIT ?", (limit,))]


def backup(registry, target):
    require(registry.actor.role == "operator" and registry.actor.projects is None,
            "Sicherung benötigt vollständigen Betriebszugang.", "forbidden")
    require(os.name == "nt", "Windows DPAPI ist für diesen Sicherungstyp erforderlich.", "unavailable")
    store = registry.store
    output = Path(target).absolute()
    require(not output.exists() and not reparse(output), "Sicherungsdatei existiert bereits.")
    output.parent.mkdir(parents=True, exist_ok=True)
    snapshot_id = new_id()
    elapsed = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=".backup-", dir=store.root) as staging:
        snapshot = Path(staging) / DB_NAME
        out_db = sqlite3.connect(snapshot)
        try:
            with store.connect() as live:
                live.backup(out_db)
        finally:
            out_db.close()
        snap = Store(staging)
        with snap.connect() as db:
            proof = verify_connection(store, db)
            instance = db.execute("SELECT value FROM settings WHERE key='instance'").fetchone()[0]
            blobs = sorted({store.blob_path(row["zone"], json.loads(row["body"])["sha256"])
                            for row in db.execute("""SELECT o.zone,v.body FROM objects o JOIN versions v ON v.id=o.id
                                                     WHERE o.kind='artifact'""")})
        file_list = [(DB_NAME, snapshot), *((path.relative_to(store.root).as_posix(), path) for path in blobs)]
        handle = tempfile.NamedTemporaryFile(dir=output.parent, delete=False, prefix=".mnemosyne-")
        path = Path(handle.name)
        handle.close()
        try:
            with zipfile.ZipFile(path, "w", allowZip64=True) as archive:
                manifest = {"schema": 1, "id": snapshot_id, "instance": instance, "created_at": now(),
                            "verification": proof, "entries": []}
                for idx, (name, source) in enumerate(file_list):
                    hashes = hashlib.sha256()
                    size, chunks = 0, 0
                    with source.open("rb") as stream:
                        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
                            prefix = f"{snapshot_id}/{idx}/{chunks}\n".encode()
                            archive.writestr(f"{idx}/{chunks}", dpapi(prefix + chunk))
                            hashes.update(chunk)
                            size += len(chunk)
                            chunks += 1
                    manifest["entries"].append({"name": name, "bytes": size, "chunks": chunks,
                                                "sha256": hashes.hexdigest()})
                archive.writestr("manifest", dpapi(canonical(manifest)))
            with path.open("rb+") as file:
                os.fsync(file.fileno())
            os.rename(path, output)
        finally:
            path.unlink(missing_ok=True)
    return {"id": snapshot_id, "created_at": manifest["created_at"], "backup_bytes": output.stat().st_size,
            "elapsed_seconds": round(time.perf_counter() - elapsed, 3), **proof}


def restore(source, target, *, expected_head=None):
    directory = Path(target).absolute()
    require(not directory.exists() and not reparse(directory), "Restore braucht ein neues Zielverzeichnis.")
    directory.parent.mkdir(parents=True, exist_ok=True)
    elapsed = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix=".restore-", dir=directory.parent) as temp:
        staging = Path(temp) / "registry"
        staging.mkdir(mode=0o700)
        try:
            with zipfile.ZipFile(source) as archive:
                names = archive.namelist()
                require(len(set(names)) == len(names) and "manifest" in names,
                        "Sicherungsmanifest fehlt oder ist mehrdeutig.", "integrity_error")
                manifest = json.loads(dpapi(archive.read("manifest"), decrypt=True))
                require(manifest["schema"] == 1 and (expected_head is None
                        or manifest["verification"]["audit_head"] == expected_head),
                        "Sicherung passt nicht zum angeforderten Auditstand.", "integrity_error")
                restored = set()
                for idx, entry in enumerate(manifest["entries"]):
                    name = entry["name"]
                    match = VAULT_FILE.fullmatch(name)
                    require(name not in restored and (name == DB_NAME or match and match[2] == match[3][:2]),
                            "Ungültiger Sicherungspfad.", "integrity_error")
                    restored.add(name)
                    file = staging / name
                    file.parent.mkdir(parents=True, exist_ok=True)
                    hasher = hashlib.sha256()
                    size = 0
                    with file.open("xb") as stream:
                        for part in range(entry["chunks"]):
                            member = f"{idx}/{part}"
                            require(archive.getinfo(member).file_size <= CHUNK_SIZE + 8192,
                                    "Sicherungsblock hat eine ungültige Größe.", "integrity_error")
                            block = dpapi(archive.read(member), decrypt=True)
                            prefix = f"{manifest['id']}/{idx}/{part}\n".encode()
                            require(block.startswith(prefix), "Sicherungsblock passt nicht zum Manifest.",
                                    "integrity_error")
                            data = block[len(prefix):]
                            stream.write(data)
                            hasher.update(data)
                            size += len(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    require(hasher.hexdigest() == entry["sha256"] and size == entry["bytes"],
                            "Sicherungsdatei stimmt nicht mit dem Manifest überein.", "integrity_error")
        except (zipfile.BadZipFile, KeyError, json.JSONDecodeError, UnicodeError) as error:
            raise ResearchError("integrity_error", "Sicherung ist unvollständig oder ungültig.") from error
        store = Store(staging)
        with store.connect() as db:
            verified = verify_connection(store, db)
            instance = db.execute("SELECT value FROM settings WHERE key='instance'").fetchone()[0]
            require(instance == manifest["instance"] and manifest["verification"] == verified,
                    "Wiederhergestelltes Register weicht vom Manifest ab.", "integrity_error")
        os.rename(staging, directory)
    return {"backup_id": manifest["id"], "snapshot_at": manifest["created_at"],
            "elapsed_seconds": round(time.perf_counter() - elapsed, 3), **verified}
