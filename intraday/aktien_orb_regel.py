"""Zeitgrenzen und Parameter der registrierten Aktien-Ausbruchsstudie."""
from dataclasses import dataclass
import datetime as dt
from pathlib import Path
from types import MappingProxyType
from typing import Mapping

from intraday.studie import HYPOTHESEN, lade_registrierung


REGEL = "Aktien Eröffnungsausbruch v1"


@dataclass(frozen=True)
class Aktienregel:
    vorlauf_ab: dt.date
    entwicklung_ab: dt.date
    holdout: dt.date
    parameter: Mapping[str, int | float]

    def daten_pruefen(self, von: dt.date, bis: dt.date) -> None:
        """Kursabruf und Cachezugriff sind nur in Vorlauf und Entwicklung zulässig."""
        if not self.vorlauf_ab <= von <= bis < self.holdout:
            raise ValueError("Kurszeitraum muss innerhalb von Vorlauf und Entwicklung liegen. Der Aktien-Holdout bleibt zu.")

    def replay_pruefen(self, von: dt.date, bis: dt.date) -> None:
        self.daten_pruefen(von, bis)
        if von < self.entwicklung_ab:
            raise ValueError("Der Vorlauf dient ausschließlich der Volumenreferenz.")


def lade_aktienregel(pfad: Path = HYPOTHESEN) -> Aktienregel:
    daten = lade_registrierung(pfad, regel=REGEL)
    parameter = daten["replay"]
    auswahl_v1 = {"relativvolumen_min": 2, "volumen_sitzungen": 20, "plaetze": 4,
                  "balken_verzoegerung_s": 35, "seed": 0}
    if any(parameter.get(name) != wert for name, wert in auswahl_v1.items()):
        raise ValueError("Registrierte Aktienparameter weichen von der implementierten Fassung v1 ab.")
    regel = Aktienregel(dt.date.fromisoformat(daten["vorlauf_ab"]),
                        dt.date.fromisoformat(daten["entwicklung_ab"]),
                        dt.date.fromisoformat(daten["holdout_ab"]), MappingProxyType(parameter))
    if not regel.vorlauf_ab < regel.entwicklung_ab < regel.holdout:
        raise ValueError("Vorlauf, Entwicklungsbeginn und Holdout müssen aufeinander folgen.")
    return regel
