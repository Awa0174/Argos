from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")
SCHEMA_NAME = re.compile(r"[a-z][a-z0-9_]{0,63}")
DIGEST = re.compile(r"[a-f0-9]{64}")
MAX_ARTIFACT_BYTES = 16 * 1024 * 1024


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_time(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        raise ValueError("Ein UTC-Zeitpunkt braucht eine explizite Zeitzone.")
    return value.astimezone(UTC)


def db_time(value: datetime | str) -> datetime:
    return utc_time(value).replace(tzinfo=None)


def wire_time(value: datetime) -> str:
    # MySQL DATETIME values are stored as naive UTC.
    point = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return point.isoformat(timespec="microseconds").replace("+00:00", "Z")


def json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require_id(value: str) -> str:
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Ungültige Kennung.")
    return value


def read_json(path: Path):
    with path.open("rb") as stream:
        raw = stream.read(MAX_ARTIFACT_BYTES + 1)
    if len(raw) > MAX_ARTIFACT_BYTES:
        raise ValueError("Die JSON-Datei ist größer als 16 MiB.")
    return json.loads(raw)


def rows_for_json(value):
    if isinstance(value, datetime):
        return wire_time(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        return [rows_for_json(item) for item in value]
    if isinstance(value, dict):
        return {key: rows_for_json(item) for key, item in value.items()}
    return value


@lru_cache(maxsize=1)
def _contract():
    from jsonschema import Draft202012Validator, FormatChecker

    schema = read_json(ROOT / "contracts" / "v1" / "oracle.schema.json")
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validate_record(record: dict, expected_type: str) -> None:
    from jsonschema.exceptions import best_match

    if not isinstance(record, dict) or record.get("record_type") != expected_type:
        raise ValueError(f"Erwartet wurde ein Record vom Typ {expected_type}.")
    validator = _contract()
    schema = {"$ref": f"#/$defs/{expected_type}", "$defs": validator.schema["$defs"]}
    error = best_match(validator.evolve(schema=schema).iter_errors(record))
    if error is not None:
        path = ".".join(str(item) for item in error.absolute_path) or expected_type
        raise ValueError(f"Ungültiger Vertrag ({path}) [{error.validator}].")


@dataclass(frozen=True)
class Settings:
    database: str
    directory: Path
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = "oracle"
    password: str = field(default="", repr=False)
    ssl_ca: str | None = None
    demo: bool = False

    def __post_init__(self):
        if not SCHEMA_NAME.fullmatch(self.database):
            raise ValueError("Der MySQL-Datenbankname muss mit einem Kleinbuchstaben beginnen und darf nur Kleinbuchstaben, Ziffern und _ enthalten.")
        if not 1 <= self.port <= 65535:
            raise ValueError("Ungültiger MySQL-Port.")

    @classmethod
    def from_env(cls, *, demo: bool = False) -> Settings:
        production = os.getenv("ORACLE_MYSQL_DATABASE", "oracle_research")
        database = os.getenv("ORACLE_DEMO_MYSQL_DATABASE", "oracle_demo") if demo else production
        if demo and database == production:
            raise ValueError("Der Demo-Modus braucht eine eigene MySQL-Datenbank.")
        directory = Path(os.getenv("ORACLE_DATA_DIR", str(ROOT / "var"))).resolve()
        return cls(
            database=database,
            directory=directory / ("demo" if demo else "research"),
            host=os.getenv("ORACLE_MYSQL_HOST", "127.0.0.1"),
            port=int(os.getenv("ORACLE_MYSQL_PORT", "3306")),
            user=os.getenv("ORACLE_MYSQL_USER", "oracle"),
            password=os.getenv("ORACLE_MYSQL_PASSWORD", ""),
            ssl_ca=os.getenv("ORACLE_MYSQL_SSL_CA"),
            demo=demo,
        )
