"""
Schluessel aus der Datei schluessel.env laden (liegt nur auf deinem Laptop, nie im Repo).

Format, eine Zeile je Schluessel:
    FRED_API_KEY=...
    EIA_API_KEY=...
    SEC_USER_AGENT=Name mail@adresse.de
Zeilen mit # am Anfang werden ignoriert.

Ist dieselbe Umgebungsvariable schon gesetzt (z. B. mit setx), gewinnt die Umgebungsvariable.
.gitignore enthaelt *.env, deshalb kann die Datei nicht aus Versehen ins Repo gelangen.
"""
from __future__ import annotations

import os
from pathlib import Path

DATEI = Path(__file__).parent / "schluessel.env"


def laden(datei: Path | None = None) -> list[str]:
    """Liest die Datei und setzt fehlende Umgebungsvariablen. Rueckgabe: Namen (nie die Werte).
    Ohne Angabe gilt DATEI, nachgesehen erst beim Aufruf (nicht beim Import)."""
    datei = Path(datei) if datei is not None else DATEI
    if not datei.exists():
        return []
    gesetzt = []
    for zeile in datei.read_text(encoding="utf-8-sig").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        name, wert = (t.strip() for t in zeile.split("=", 1))
        wert = wert.strip('"').strip("'")
        if name and wert and not os.environ.get(name, "").strip():
            os.environ[name] = wert
            gesetzt.append(name)
    return gesetzt


laden()
