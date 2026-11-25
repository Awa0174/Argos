"""Offline-Signale für die US-Aktien-Eröffnungsspanne mit relativem Volumen."""
import datetime as dt
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from math import isfinite
from statistics import median
from typing import Literal

import numpy as np
import pandas as pd

from ereignisse import kalender


PLAETZE = 4
SLOTGEWICHT = 1 / PLAETZE
VORLAUF = 20
MINDEST_RVOL = 2.0
BEOBACHTUNGSLAG = pd.Timedelta(seconds=35)
MINUTE = pd.Timedelta(minutes=1)


@dataclass(frozen=True)
class Eroeffnung:
    hoch: float
    volumen: float


@dataclass(frozen=True)
class Auswahl:
    strategie: tuple[str, ...]
    vergleich: tuple[str, ...]
    rvol: dict[str, float]


@dataclass(frozen=True)
class Ausbruch:
    status: Literal["signal", "kein_signal", "datenluecke"]
    balken_ende: pd.Timestamp | None = None
    signal_am: pd.Timestamp | None = None


def _minute_werte(balken: pd.DataFrame, raster: pd.DatetimeIndex, spalten: list[str]) -> pd.DataFrame:
    if not isinstance(balken.index, pd.DatetimeIndex) or balken.index.tz is None or not balken.index.is_unique:
        raise ValueError("Minutenbalken brauchen eindeutige Startzeitstempel mit Zeitzone.")
    return balken.reindex(index=raster, columns=spalten).apply(pd.to_numeric, errors="coerce")


def eroeffnung(balken: pd.DataFrame, tag: dt.date) -> Eroeffnung | None:
    """Hoch und Volumen der fünf Minutenbalken mit Start 09:30 bis 09:34 NY."""
    raster = pd.date_range(kalender.eroeffnung(tag), periods=5, freq=MINUTE)
    werte = _minute_werte(balken, raster, ["high", "volume"])
    zahlen = werte.to_numpy(dtype=float, na_value=np.nan)
    if not (np.isfinite(zahlen) & (zahlen > 0)).all():
        return None
    return Eroeffnung(float(werte.high.max()), float(werte.volume.sum()))


def auswahl(
    heutige_volumen: Mapping[str, float | None],
    vorvolumen: Mapping[str, Sequence[float | None]],
    tag: dt.date,
    *,
    seed: int = 0,
) -> Auswahl:
    """Zeitgleich bis zu vier Kandidaten je Arm wählen, unter CUSIPs geschlüsselt.

    Vorvolumen enthält für jeden Titel genau die vorherigen 20 regulären
    Sitzungen in vergleichbaren Stückeinheiten. Eine Lücke bleibt am
    entsprechenden Platz und wird als None übergeben.
    """
    rvol = {}
    for cusip, volumen in heutige_volumen.items():
        vergangen = vorvolumen.get(cusip, ())
        if volumen is None or not isfinite(volumen) or volumen <= 0 or len(vergangen) != VORLAUF:
            continue
        if any(wert is None or not isfinite(wert) or wert <= 0 for wert in vergangen):
            continue
        rvol[cusip] = volumen / median(vergangen)
    sortiert = sorted((cusip for cusip in rvol if rvol[cusip] >= MINDEST_RVOL),
                      key=lambda cusip: (-rvol[cusip], cusip))
    strategie = tuple(sortiert[:PLAETZE])
    zufall = np.random.default_rng([seed, tag.toordinal()])
    vergleich = tuple(sorted(zufall.choice(sorted(rvol), size=len(strategie), replace=False).tolist()))
    return Auswahl(strategie, vergleich, rvol)


def ausbruch(balken: pd.DataFrame, tag: dt.date, hoch: float) -> Ausbruch:
    """Ersten späteren Minutenschluss strikt über dem Eröffnungshoch erkennen."""
    if not isfinite(hoch) or hoch <= 0:
        raise ValueError("Das Eröffnungshoch muss endlich und positiv sein.")
    start = kalender.eroeffnung(tag)
    raster = pd.date_range(start + 5 * MINUTE, start + 90 * MINUTE, freq=MINUTE, inclusive="left")
    close = _minute_werte(balken, raster, ["close"]).close.to_numpy(dtype=float, na_value=np.nan)
    luecke = ~np.isfinite(close) | (close <= 0)
    ereignisse = np.flatnonzero(luecke | (close > hoch))
    if not len(ereignisse):
        return Ausbruch("kein_signal")
    erster = ereignisse[0]
    if luecke[erster]:
        return Ausbruch("datenluecke")
    ende = raster[erster] + MINUTE
    return Ausbruch("signal", ende, ende + BEOBACHTUNGSLAG)
