from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import MappingProxyType
from uuid import uuid4


class ResearchError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def require(condition, message: str, code: str = "invalid_input") -> None:
    if not condition:
        raise ResearchError(code, message)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def timestamp(value: str) -> str:
    try:
        point = datetime.fromisoformat(value)
        if point.tzinfo is None:
            raise ValueError()
        return point.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (ValueError, TypeError, OverflowError) as error:
        raise ResearchError("invalid_input", "Zeitpunkt mit UTC-Offset erforderlich.") from error


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def source_bytes(path) -> bytes:
    """Quelltext mit einheitlichen Zeilenenden. Windows speichert oft CRLF, das Repo LF: derselbe Code
    soll auf beiden Rechnern denselben Fingerabdruck ergeben."""
    return Path(path).read_bytes().replace(b"\r\n", b"\n")


def canonical(value) -> bytes:
    """mnemosyne-json-v1. JSON-native values, finite floats and sorted keys."""
    def check_keys(item):
        if isinstance(item, dict):
            for key, child in item.items():
                if not isinstance(key, str):
                    raise TypeError("JSON key must be text")
                check_keys(child)
        elif isinstance(item, (list, tuple)):
            for child in item:
                check_keys(child)

    try:
        check_keys(value)
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (TypeError, ValueError, UnicodeError, RecursionError) as error:
        raise ResearchError("invalid_input", "Inhalt ist kein kanonisch speicherbares JSON.") from error


def digest(value) -> str:
    return sha256(canonical(value))


def new_id() -> str:
    return str(uuid4())


def identifier(value: str) -> str:
    require(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,159}", value),
            "Ungültige Kennung.")
    return value


def words(value: str, label: str, limit: int = 4000) -> str:
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit, f"Ungültiges Feld {label}.")
    return value.strip()


def finite(value, label: str) -> float:
    require(type(value) in (float, int), f"{label} muss eine Zahl sein.")
    try:
        number = float(value)
    except OverflowError as error:
        raise ResearchError("invalid_input", f"{label} ist außerhalb des Zahlenbereichs.") from error
    require(math.isfinite(number), f"{label} muss endlich sein.")
    return number


ROLE_ZONES = MappingProxyType({
    "researcher": ("A", "B"),
    "assistant": ("A",),
    "adapter": ("A", "B"),
    "reviewer": ("A", "B"),
    "validator": ("A", "B", "C"),
    "auditor": ("D",),
    "operator": ("A", "B", "C", "D"),
})


@dataclass(frozen=True)
class Actor:
    """Trusted local identity supplied by the caller or constructed by the transport."""

    name: str
    role: str = "researcher"
    projects: frozenset[str] | None = None

    def __post_init__(self):
        identifier(self.name)
        require(self.role in ROLE_ZONES, "Unbekannte Rolle.")
        if self.projects is not None:
            object.__setattr__(self, "projects", frozenset(identifier(x) for x in self.projects))

    def sees(self, project: str, zone: str) -> bool:
        return zone in ROLE_ZONES[self.role] and (self.projects is None or project in self.projects)

    def allow(self, project: str, zone: str, roles: set[str]) -> None:
        require(self.role in roles and self.sees(project, zone), "Zugriff verweigert.", "forbidden")
