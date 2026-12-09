"""Entscheidungstage, Merkmale und Ziel fuer Argos v1 (HYPOTHESEN.md "Studie: Argos v1 Marktmodell").

Grundsatz: Ein Merkmal am Entscheidungstag d nutzt nur Kurse bis einschliesslich Schluss von d.
Das Ziel nutzt die Eroeffnung am Kauftag d+1 und 20 Handelstage danach.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from argos_ki import universum as u
from argos_ki.daten import Tafel

EIGENE = ["ertrag_5", "ertrag_20", "ertrag_65", "ertrag_130", "momentum_12_1", "abstand_sma200",
          "schwankung_20", "schwankung_60", "rueckgang_252", "volumen_20_60",
          "art_aktie", "art_anleihe", "art_sachwert"]
MARKTGRUPPE = ["markt_trend", "markt_ertrag_20", "vix", "vix_aenderung_20", "zins_aenderung_20", "dollar_ertrag_20"]
ALLE = EIGENE + MARKTGRUPPE


def entscheidungstage(tage: pd.DatetimeIndex) -> list[int]:
    """Position (in tage) des letzten Handelstags jeder Kalenderwoche ab ENTSCHEIDUNG_AB.
    Die letzte Woche zaehlt nur, wenn ihr Freitag schon vorbei ist (sonst waere es kein Wochenende)."""
    s = pd.Series(np.arange(len(tage)), index=tage)
    woche = tage.to_period("W-FRI")
    letzte = s.groupby(woche).max()
    pos = [int(p) for p in letzte.to_numpy() if tage[p] >= pd.Timestamp(u.ENTSCHEIDUNG_AB)]
    if pos and tage[pos[-1]].to_period("W-FRI").end_time.normalize() > tage[-1]:
        pos = pos[:-1]
    return pos


def _ertrag(c: pd.DataFrame, n: int) -> pd.DataFrame:
    return c / c.shift(n) - 1.0


def tafel_merkmale(t: Tafel) -> dict[str, pd.DataFrame]:
    """Jedes Merkmal als Tabelle Tage x ETFs (Marktmerkmale fuer alle ETFs gleich)."""
    c = t.schluss[u.ETFS]
    lr = np.log(c).diff()
    m = {"ertrag_5": _ertrag(c, 5), "ertrag_20": _ertrag(c, 20), "ertrag_65": _ertrag(c, 65),
         "ertrag_130": _ertrag(c, 130), "momentum_12_1": c.shift(21) / c.shift(252) - 1.0,
         "abstand_sma200": c / c.rolling(200).mean() - 1.0,
         "schwankung_20": lr.rolling(20).std() * np.sqrt(252), "schwankung_60": lr.rolling(60).std() * np.sqrt(252),
         "rueckgang_252": c / c.rolling(252).max() - 1.0}
    vol = t.volumen[u.ETFS]
    m["volumen_20_60"] = np.log(vol.rolling(20, min_periods=15).mean() / vol.rolling(60, min_periods=45).mean())
    for art in ("aktie", "anleihe", "sachwert"):
        m[f"art_{art}"] = pd.DataFrame({w: float(u.ART[w] == art) for w in u.ETFS}, index=t.tage)
    spy = t.schluss["SPY"]
    markt = {"markt_trend": (spy > spy.rolling(200).mean()).astype(float).where(spy.rolling(200).mean().notna()),
             "markt_ertrag_20": spy / spy.shift(20) - 1.0,
             "vix": t.roh_schluss["^VIX"], "vix_aenderung_20": t.roh_schluss["^VIX"].diff(20),
             "zins_aenderung_20": t.roh_schluss["^TNX"].diff(20),
             "dollar_ertrag_20": t.roh_schluss["DX-Y.NYB"] / t.roh_schluss["DX-Y.NYB"].shift(20) - 1.0}
    for name, reihe in markt.items():
        m[name] = pd.DataFrame({w: reihe for w in u.ETFS}, index=t.tage)
    return m


def zugelassen(t: Tafel, d: int) -> list[str]:
    """ETFs, die am Entscheidungstag d mindestens VORLAUF Handelstage eigene Kurse haben."""
    return [w for w in u.ETFS if d - t.erster_tag[w] >= u.VORLAUF]


def lernfaelle(t: Tafel, kosten: float = u.KOSTEN_JE_SEITE) -> pd.DataFrame:
    """Eine Zeile je (Entscheidungstag, ETF): Merkmale, Ziel und die Tagespositionen.
    Ziel = Eroeffnung(Kauf+HALTEN) / Eroeffnung(Kauf) - 1 - 2*kosten; NaN, wenn der Verkauf nach dem
    letzten Tag laege."""
    m = tafel_merkmale(t)
    o = t.eroeffnung[u.ETFS].to_numpy()
    zeilen = []
    letzter = len(t.tage) - 1
    for d in entscheidungstage(t.tage):
        kauf, verkauf = d + 1, d + 1 + u.HALTEN
        if kauf > letzter:
            continue
        for w in zugelassen(t, d):
            j = u.ETFS.index(w)
            ziel = o[verkauf, j] / o[kauf, j] - 1.0 - 2 * kosten if verkauf <= letzter else np.nan
            zeile = {"tag": d, "datum": t.tage[d], "etf": w, "kauf": kauf, "verkauf": verkauf, "ziel": ziel}
            for name, tab in m.items():
                zeile[name] = tab.iat[d, j]
            zeilen.append(zeile)
    f = pd.DataFrame(zeilen)
    vollstaendig = f[ALLE].notna().all(axis=1)
    f.attrs["ohne_merkmal"] = int((~vollstaendig).sum())
    return f[vollstaendig].reset_index(drop=True)
