from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile

from .common import DIGEST, MAX_ARTIFACT_BYTES, ROOT, Settings, db_time, json_bytes, require_id, sha256, utc_now

SCHEMA_VERSION = 2
SQL_MODE = "STRICT_ALL_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE,ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION"


def rows(cursor, sql: str, values: tuple = ()) -> list[dict]:
    cursor.execute(sql, values)
    return cursor.fetchall()


def one(cursor, sql: str, values: tuple = ()) -> dict | None:
    found = rows(cursor, sql, values)
    return found[0] if found else None


class Blobs:
    def __init__(self, directory: Path):
        self.directory = directory

    def path(self, digest: str) -> Path:
        if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
            raise ValueError("Ungültige SHA-256-Prüfsumme.")
        return self.directory / digest[:2] / digest

    def put(self, data: bytes) -> str:
        digest = sha256(data)
        path = self.path(digest)
        if path.exists():
            self.get(digest)
            return digest
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temp = Path(stream.name)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        return digest

    def get(self, digest: str) -> bytes:
        path = self.path(digest)
        try:
            data = path.read_bytes()
        except FileNotFoundError:
            raise ValueError(f"Oracle-Artefakt fehlt ({digest}).") from None
        if sha256(data) != digest:
            raise ValueError(f"Oracle-Artefakt ist beschädigt ({digest}).")
        return data


class Database:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.blobs = Blobs(settings.directory / "objects")

    def connect(self, *, select_database=True):
        from mysql.connector import connect

        config = self.settings
        tls = {}
        if config.ssl_ca:
            tls = {"ssl_ca": config.ssl_ca, "ssl_verify_cert": True, "ssl_verify_identity": True}
        return connect(
            host=config.host, port=config.port, user=config.user, password=config.password,
            database=config.database if select_database else None,
            charset="utf8mb4", collation="utf8mb4_0900_bin", time_zone="+00:00",
            sql_mode=SQL_MODE, connection_timeout=6, read_timeout=20, write_timeout=20, use_pure=True,
            **tls,
        )

    @contextmanager
    def transaction(self, *, lock: str | None = None):
        with self.connect() as connection, connection.cursor(dictionary=True) as cursor:
            name = self._lock_name(lock) if lock else None
            if name:
                self._acquire(cursor, name)
            try:
                yield cursor
                connection.commit()
            except BaseException:
                connection.rollback()
                raise
            finally:
                if name:
                    rows(cursor, "SELECT RELEASE_LOCK(%s)", (name,))

    def _lock_name(self, key: str) -> str:
        return "oracle-" + sha256(f"{self.settings.database}:{key}".encode())[:56]

    @staticmethod
    def _acquire(cursor, name: str) -> None:
        if one(cursor, "SELECT GET_LOCK(%s, 12) AS acquired", (name,))["acquired"] != 1:
            raise TimeoutError("Die Oracle-Datenbanksperre konnte nicht belegt werden.")

    def initialize(self) -> int:
        name = self.settings.database
        with self.connect(select_database=False) as connection, connection.cursor(dictionary=True) as cursor:
            lock = self._lock_name("migrations")
            self._acquire(cursor, lock)
            try:
                exists = one(cursor, "SELECT SCHEMA_NAME FROM information_schema.schemata WHERE SCHEMA_NAME=%s", (name,))
                if not exists:
                    cursor.execute(f"CREATE DATABASE `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_bin")
                cursor.execute(f"USE `{name}`")
                tables = rows(cursor, "SHOW TABLES")
                if not tables:
                    self._migration(cursor, 1)
                elif not any("schema_migrations" in row.values() for row in tables):
                    raise ValueError("Die bestehende Datenbank hat keinen Oracle-Schemastand. Verwende eine leere Oracle-Datenbank.")
                versions = [row["schema_version"] for row in rows(cursor, "SELECT schema_version FROM schema_migrations ORDER BY schema_version")]
                if versions == [1]:
                    self._migration(cursor, 2)
                    connection.commit()
                elif versions != list(range(1, SCHEMA_VERSION + 1)):
                    raise ValueError(f"Nicht unterstützter Oracle-Schemastand: {versions}.")
            finally:
                rows(cursor, "SELECT RELEASE_LOCK(%s)", (lock,))
        return SCHEMA_VERSION

    @staticmethod
    def _migration(cursor, version: int) -> None:
        cursor.execute((ROOT / "docs" / "oracle" / f"schema.v{version}.sql").read_text(encoding="utf-8"))
        while True:
            if cursor.with_rows:
                cursor.fetchall()
            if not cursor.nextset():
                break

    def log(self, component: str, level: str, message: str, correlation_id: str | None = None) -> None:
        with self.transaction() as cursor:
            cursor.execute(
                "INSERT INTO system_logs (recorded_at,component,level,message,correlation_id) VALUES (%s,%s,%s,%s,%s)",
                (db_time(utc_now()), component, level, message, correlation_id),
            )

    def put_artifact(self, cursor, artifact_id: str, content) -> dict:
        require_id(artifact_id)
        raw = json_bytes(content)
        if len(raw) > MAX_ARTIFACT_BYTES:
            raise ValueError("Das JSON-Artefakt ist größer als 16 MiB.")
        digest = self.blobs.put(raw)
        cursor.execute(
            "INSERT INTO artifacts (artifact_id,sha256,recorded_at) VALUES (%s,%s,%s) "
            "ON DUPLICATE KEY UPDATE artifact_id=artifact_id",
            (artifact_id, digest, db_time(utc_now())),
        )
        stored = one(cursor, "SELECT sha256 FROM artifacts WHERE artifact_id=%s", (artifact_id,))
        if stored["sha256"] != digest:
            raise ValueError(f"Die Artefaktkennung {artifact_id} ist bereits belegt.")
        return {"artifact_id": artifact_id, "sha256": digest}

    def get_artifact(self, cursor, ref: dict):
        key = require_id(ref["artifact_id"])
        row = one(cursor, "SELECT sha256 FROM artifacts WHERE artifact_id=%s", (key,))
        if not row or row["sha256"] != ref["sha256"]:
            raise ValueError(f"Das registrierte Artefakt {key} fehlt oder hat eine andere Prüfsumme.")
        return json.loads(self.blobs.get(ref["sha256"]))
