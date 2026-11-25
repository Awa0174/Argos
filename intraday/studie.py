"""Registrierte Regel und Zeitgrenzen für den US500-Entwicklungsversuch."""
import datetime as dt
import json
from math import isfinite
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from ereignisse import kalender


HYPOTHESEN = Path(__file__).resolve().parents[1] / "HYPOTHESEN.md"
REGEL = "Intraday-Momentum US500 v1"
REGEL_SPAET = "Intraday-Momentum US500 spät v1"
ZEITFENSTER = {"schluss_vortag": dt.time(16), "signal": dt.time(10),
               "einstieg": dt.time(15, 30), "ausstieg": dt.time(15, 59)}
REFERENZALTER = pd.Timedelta(seconds=60)
ORDERFRIST = pd.Timedelta(seconds=30)


@dataclass(frozen=True)
class Zeitraum:
    beginn: dt.date
    holdout: dt.date

    def pruefen(self, von: dt.date, bis: dt.date) -> None:
        """Beide Anfragedaten sind inklusive."""
        if not self.beginn <= von <= bis < self.holdout:
            raise ValueError("Der Zeitraum muss vollständig vor dem Holdout und im Entwicklungsfenster liegen.")


def lade_registrierung(pfad: Path = HYPOTHESEN, *, regel: str = REGEL) -> dict:
    """Nur eine ausdrücklich registrierte Fassung autorisiert einen Datenabruf."""
    inhalt = pfad.read_text(encoding="utf-8")
    start = f"<!-- {regel}: Beginn -->"
    ende = f"<!-- {regel}: Ende -->"
    if inhalt.count(start) != 1 or inhalt.count(ende) != 1:
        raise ValueError(f"{regel}: bestätigte Registrierung in HYPOTHESEN.md fehlt.")
    block = inhalt.split(start, 1)[1].split(ende, 1)[0]
    if "```json" not in block or block.count("```") != 2:
        raise ValueError("Die registrierten Zeitgrenzen fehlen.")
    daten = json.loads(block.split("```json", 1)[1].split("```", 1)[0])
    if daten.get("regel") != regel or daten.get("freigegeben") is not True:
        raise ValueError("Die Regelregistrierung ist noch nicht freigegeben.")
    return daten


def lade_zeitraum(pfad: Path = HYPOTHESEN, *, regel: str = REGEL) -> Zeitraum:
    daten = lade_registrierung(pfad, regel=regel)
    zeitraum = Zeitraum(dt.date.fromisoformat(daten["entwicklung_ab"]), dt.date.fromisoformat(daten["holdout_ab"]))
    if zeitraum.beginn >= zeitraum.holdout:
        raise ValueError("Die registrierte Entwicklungsperiode ist leer.")
    return zeitraum


def zeitpunkt(tag, name):
    return pd.Timestamp.combine(pd.Timestamp(tag).date(), ZEITFENSTER[name]).tz_localize(kalender.ZONE).tz_convert("UTC")


def kontrollpunkte(tag, vortag):
    return {"schluss_vortag": kalender.schluss(vortag).tz_convert("UTC"),
            **{name: zeitpunkt(tag, name) for name in ("signal", "einstieg", "ausstieg")}}


def ticks_tabelle(roh):
    """MT5-Ticks in stabile Zeitreihenfolge bringen, Millisekunden bevorzugen."""
    tabelle = pd.DataFrame(roh)
    if tabelle.empty:
        return pd.DataFrame(columns=["bid", "ask"], index=pd.DatetimeIndex([], tz="UTC", name="zeit_utc"))
    zeit = pd.to_datetime(tabelle.time, unit="s", utc=True)
    if "time_msc" in tabelle:
        millisekunden = pd.to_datetime(tabelle.time_msc.where(tabelle.time_msc > 0), unit="ms", utc=True)
        zeit = millisekunden.fillna(zeit)
    return tabelle.set_index(pd.DatetimeIndex(zeit, name="zeit_utc")).sort_index(kind="stable")


def referenzquote(ticks, zeit, alter):
    """Letzter beobachteter Quote strikt vor der Grenze."""
    ende = ticks.index.searchsorted(zeit)
    if ende == 0 or ticks.index[ende - 1] < zeit - alter:
        return None
    for pos in range(ende - 1, ticks.index.searchsorted(zeit - alter) - 1, -1):
        quote = ticks.iloc[pos]
        if gueltig(quote):
            return quote
    return None


def gueltig(quote):
    return isfinite(quote.bid) and isfinite(quote.ask) and 0 < quote.bid <= quote.ask


def ausfuehrungsquote(ticks, zeit, frist, schluss):
    """Erster brauchbarer Quote im erlaubten Ausführungsfenster."""
    links = ticks.index.searchsorted(zeit)
    rechts = min(ticks.index.searchsorted(zeit + frist, side="right"), ticks.index.searchsorted(schluss))
    auswahl = ticks.iloc[links:rechts]
    for quote in auswahl.itertuples():
        if gueltig(quote):
            return quote
    return None
