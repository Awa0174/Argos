"""Kurse fuer Argos v1: aus dem Archiv von echtdaten/ laden, alles ab dem Holdout abschneiden, pruefen und
zu einer Tafel (Handelstage x Werte) zusammenlegen.

Reihenfolge je Wert (so in HYPOTHESEN.md festgelegt):
  1. neuester Abruf aus dem Archiv, Quelle muss Yahoo sein (Stooq hat keine Dividenden)
  2. alles ab HOLDOUT_AB abschneiden, BEVOR irgendetwas gerechnet wird
  3. Gesamtertrags-Index aus Close und Dividends selbst rechnen (nicht Yahoos Adj Close),
     Eroeffnungskurse mit demselben Faktor
  4. auf die Handelstage der NYSE legen; an fehlenden Tagen gilt der letzte Schluss (hoechstens 20 je ETF)
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from argos_ki import universum as u


class DatenFehler(RuntimeError):
    """Die Daten erfuellen die Vorab-Bedingungen nicht: kein Ergebnis, kein Versuch."""


@dataclass
class Tafel:
    """Alle Kurse auf den NYSE-Handelstagen. Zeilen = Tage, Spalten = Werte."""
    tage: pd.DatetimeIndex
    eroeffnung: pd.DataFrame          # Eroeffnung mit Dividenden-Faktor (fuer Kauf und Verkauf)
    schluss: pd.DataFrame             # Gesamtertrags-Index (Schluss mit Dividenden)
    roh_schluss: pd.DataFrame         # unbereinigter Schluss (VIX, Zins, Dollar sind keine Preise)
    volumen: pd.DataFrame
    erster_tag: dict                  # erster Tag mit echtem Kurs je Wert (Position in tage)
    quellen: dict = field(default_factory=dict)


def abschneiden(tab: pd.DataFrame) -> pd.DataFrame:
    """Schritt 2: alles ab dem Holdout weg. Bewusst als erstes nach dem Laden."""
    tab = tab.sort_index()
    return tab[tab.index < pd.Timestamp(u.HOLDOUT_AB)]


def gesamtertrag(tab: pd.DataFrame) -> pd.DataFrame:
    """Schritt 3: Index = Produkt aus (Close_t + Dividende_t) / Close_{t-1}. Yahoo meldet die Dividende am
    Ex-Tag; an diesem Tag faellt der Kurs um etwa die Dividende, der Index nicht."""
    close = tab["Close"].astype(float)
    div = tab["Dividends"].fillna(0.0).astype(float) if "Dividends" in tab.columns else 0.0 * close
    wachstum = (close + div) / close.shift(1)
    index = wachstum.fillna(1.0).cumprod() * float(close.iloc[0])
    faktor = index / close
    aus = pd.DataFrame({"eroeffnung": tab["Open"].astype(float) * faktor, "schluss": index,
                        "roh_schluss": close,
                        "volumen": tab["Volume"].astype(float) if "Volume" in tab.columns else np.nan},
                       index=tab.index)
    return aus


def nyse_tage(von: dt.date, bis: dt.date) -> pd.DatetimeIndex:
    from ereignisse import kalender
    return kalender.handelstage(von, bis)


def pruefen_wert(name: str, tab: pd.DataFrame, quelle: str, tage: pd.DatetimeIndex, ist_etf: bool) -> dict:
    """Vorab-Bedingungen je Wert. Rueckgabe: Zaehlung fuer den Bericht. Bei Verstoss: DatenFehler."""
    if quelle != "yahoo":
        raise DatenFehler(f"{name}: Abruf stammt von '{quelle}', nicht von Yahoo (ohne Dividenden unbrauchbar).")
    if tab.empty:
        raise DatenFehler(f"{name}: keine Kurse vor dem {u.HOLDOUT_AB:%d.%m.%Y}.")
    erster = max(tab.index[0].date(), u.KURSE_FRUEHESTENS)
    im_fenster = tage[tage >= pd.Timestamp(erster)]
    fehlend = int(len(im_fenster.difference(tab.index)))
    zaehlung = {"erster_kurs": str(tab.index[0].date()), "tage": int(len(tab)), "fehlende_handelstage": fehlend}
    if not ist_etf:
        return zaehlung
    for spalte in ("Open", "Close"):
        werte = tab.loc[tab.index >= pd.Timestamp(erster), spalte]
        if werte.isna().any() or (werte <= 0).any():
            raise DatenFehler(f"{name}: {spalte} fehlt oder ist nicht größer null.")
    if fehlend > u.LUECKEN_HOECHSTENS:
        raise DatenFehler(f"{name}: {fehlend} Handelstage der NYSE fehlen (erlaubt {u.LUECKEN_HOECHSTENS}).")
    zaehlung["dividenden"] = int((tab.get("Dividends", pd.Series(dtype=float)).fillna(0) > 0).sum())
    zaehlung["splits"] = int((tab.get("Stock Splits", pd.Series(dtype=float)).fillna(0) > 0).sum())
    return zaehlung


def tafel_bauen(roh: dict[str, tuple[pd.DataFrame, str]], tage: pd.DatetimeIndex | None = None) -> tuple[Tafel, dict]:
    """roh: Wert -> (Tabelle wie im Archiv, Quelle). Schneidet, prueft, rechnet, legt auf NYSE-Tage."""
    fehlt = [w for w in u.ALLE_WERTE if w not in roh]
    if fehlt:
        raise DatenFehler(f"Im Archiv fehlen: {', '.join(fehlt)}. Erst: python -m argos_ki daten --holen")
    geschnitten = {w: abschneiden(tab) for w, (tab, _) in roh.items()}          # Schritt 2 zuerst
    if tage is None:
        letzter = max(t.index[-1] for t in geschnitten.values() if not t.empty).date()
        tage = nyse_tage(u.KURSE_FRUEHESTENS - dt.timedelta(days=800), letzter)
    zaehlung, spalten = {}, {"eroeffnung": {}, "schluss": {}, "roh_schluss": {}, "volumen": {}}
    erster_tag = {}
    for w in u.ALLE_WERTE:
        tab = geschnitten[w]
        zaehlung[w] = pruefen_wert(w, tab, roh[w][1], tage, ist_etf=w in u.ETFS)
        g = gesamtertrag(tab)
        g = g[g.index.isin(tage)]                                              # Zeilen ausserhalb der NYSE-Tage weg
        erster_tag[w] = int(tage.searchsorted(g.index[0]))
        for k in spalten:
            reihe = g[k].reindex(tage)
            if k != "volumen":
                reihe = reihe.ffill()
            spalten[k][w] = reihe
    # fehlende Eroeffnung (Tag ohne Kurs): letzter Schluss
    eroeffnung = pd.DataFrame(spalten["eroeffnung"])
    schluss = pd.DataFrame(spalten["schluss"])
    luecke = pd.DataFrame({w: roh_luecke(geschnitten[w], tage) for w in u.ALLE_WERTE})
    eroeffnung = eroeffnung.mask(luecke, schluss.shift(1))
    tafel = Tafel(tage=tage, eroeffnung=eroeffnung, schluss=schluss,
                  roh_schluss=pd.DataFrame(spalten["roh_schluss"]), volumen=pd.DataFrame(spalten["volumen"]),
                  erster_tag=erster_tag, quellen={w: roh[w][1] for w in u.ALLE_WERTE})
    return tafel, zaehlung


def roh_luecke(tab: pd.DataFrame, tage: pd.DatetimeIndex) -> pd.Series:
    """True an Handelstagen ohne eigenen Kurs (nach dem ersten Kurs)."""
    da = pd.Series(tage.isin(tab.index), index=tage)
    vorher = tage < tab.index[0] if len(tab) else np.ones(len(tage), bool)
    return (~da) & (~pd.Series(vorher, index=tage))


def aus_archiv(ordner=None) -> tuple[dict, dict]:
    """Neuester Abruf je Wert aus echtdaten/. Rueckgabe: (Wert -> (Tabelle, Quelle), Wert -> Archiv-Eintrag)."""
    from echtdaten import quellen as q
    roh, eintraege = {}, {}
    for w in u.ALLE_WERTE:
        try:
            tab, e = q.kurse_aus_archiv(w, ordner=ordner)
        except FileNotFoundError:
            continue
        roh[w] = (tab, e.get("adresse", ""))
        eintraege[w] = {k: e.get(k) for k in ("abruf_utc", "sha256", "datei", "adresse")}
    return roh, eintraege


# ------------------------------------------------------------------------------------------ kuenstlich
def demo_roh(vorteil: float = 0.0, seed: int = 0, bis: dt.date = dt.date(2022, 7, 1),
             tage: pd.DatetimeIndex | None = None) -> dict[str, tuple[pd.DataFrame, str]]:
    """Kuenstliche Kurse fuer alle Werte (nur zum Pruefen, dass alles laeuft). Mit 'vorteil' > 0 folgt der
    kuenftige 20-Tage-Ertrag schwach dem vergangenen (Momentum), das ein Modell finden kann."""
    rng = np.random.default_rng(seed)
    tage = tage if tage is not None else pd.bdate_range("2003-01-02", bis)
    n = len(tage)
    markt = rng.standard_normal(n) * 0.008
    roh = {}
    for i, w in enumerate(u.ALLE_WERTE):
        start = 0 if i % 4 else min(n // 3, 250 * (i % 5))
        e = rng.standard_normal(n) * 0.01 + 0.6 * markt + 0.0002
        if vorteil:
            trend = pd.Series(e).rolling(20, min_periods=1).sum().shift(20).fillna(0).to_numpy()
            e = e + vorteil * np.sign(trend)
        if w.startswith("^") or w.startswith("DX"):
            close = 20 + 5 * np.sin(np.arange(n) / 200) + np.cumsum(e) * 2
            close = np.abs(close) + 1
        else:
            close = 50 * np.exp(np.cumsum(e))
        offen = close * np.exp(rng.standard_normal(n) * 0.002)
        div = np.where((np.arange(n) % 63 == 30) & (u.ART.get(w) != "sachwert"), close * 0.004, 0.0)
        tab = pd.DataFrame({"Open": offen, "High": np.maximum(offen, close), "Low": np.minimum(offen, close),
                            "Close": close, "Adj Close": close, "Volume": 1e6 * np.exp(rng.standard_normal(n) * 0.2),
                            "Dividends": div, "Stock Splits": 0.0}, index=tage)
        roh[w] = (tab.iloc[start:], "yahoo")
    return roh
