"""Gemeinsames Format fuer Befunde aller Bausteine (damit der Bericht sie einheitlich zeigt)."""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

STUFEN = {"info": 0, "beobachten": 1, "warnung": 2, "ernst": 3}


@dataclass
class Hinweis:
    nr: int                  # Nummer der Idee (61 ... 70)
    stufe: str               # info | beobachten | warnung | ernst
    text: str
    quartal: pd.Timestamp | None = None
    wert: float | None = None

    def __post_init__(self):
        if self.stufe not in STUFEN:
            raise ValueError(f"unbekannte Stufe {self.stufe!r}")

    def __str__(self):
        q = f" [{self.quartal:%Y-%m-%d}]" if self.quartal is not None else ""
        return f"({self.nr}) {self.stufe.upper():<10}{q} {self.text}"


def sortiert(hinweise: list[Hinweis]) -> list[Hinweis]:
    """Wichtigste zuerst."""
    return sorted(hinweise, key=lambda h: (-STUFEN[h.stufe], h.nr))
