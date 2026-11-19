"""
Merkmale (Features) und Ziel fuer die Prognosemodelle
=====================================================

Ein Modell lernt aus einer Tabelle:
    Zeilen  = Handelstage
    Spalten = Merkmale ("quelle:name"), z. B. "preis:rendite_20", "makro:inflation_surprise"
    Ziel    = steigt der Kurs in den naechsten 'horizont' Tagen? (1 = ja, 0 = nein)

Die wichtigste Regel: Der Wert in Zeile t darf NUR aus Daten bestehen, die am
Abend von Tag t (nach Handelsschluss) schon bekannt waren. Sonst ist jede
Prognose-Guete gelogen. pruefe_merkmal_lookahead() prueft das automatisch.

Andock-Stelle fuer andere Module (Nachrichten E, Geopolitik F, Unternehmen G,
alternative Daten H): Jedes Modul liefert eine MerkmalsQuelle. Das Ablationslabor
(Idee 90) entfernt spaeter ganze Quellen und misst, ob die Prognosen schlechter werden.

    from modelle.merkmale import MerkmalsQuelle, MerkmalsKatalog
    def meine_news_merkmale(handelstage, daten):
        ...                                   # DataFrame, Index = handelstage
        return df
    katalog = MerkmalsKatalog()
    katalog.dazu(MerkmalsQuelle("news", meine_news_merkmale, gruppe="E Nachrichten"))
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

TRENNER = ":"            # "quelle:merkmal"


# ===========================================================================
# Quellen und Katalog
# ===========================================================================
@dataclass
class MerkmalsQuelle:
    """Eine Datenquelle, die taegliche Merkmale liefert.

    name         kurzer Name, wird Spalten-Praefix ("preis", "makro", "news" ...)
    bauen        Funktion (handelstage, daten) -> DataFrame mit Index = handelstage.
                 daten ist das uebliche dict Ticker -> OHLCV-DataFrame.
                 Wert in Zeile t: nur, was am Abend von t bekannt war.
    gruppe       Oberbegriff fuer die Ablation (z. B. "E Nachrichten"). Standard: name.
    beschreibung ein Satz fuer Berichte
    """
    name: str
    bauen: Callable[[pd.DatetimeIndex, dict], pd.DataFrame]
    gruppe: str = ""
    beschreibung: str = ""

    def __post_init__(self):
        if TRENNER in self.name:
            raise ValueError(f"Quellen-Name darf kein '{TRENNER}' enthalten: {self.name}")
        self.gruppe = self.gruppe or self.name


@dataclass
class MerkmalsKatalog:
    quellen: list[MerkmalsQuelle] = field(default_factory=list)

    def dazu(self, quelle: MerkmalsQuelle) -> "MerkmalsKatalog":
        if any(q.name == quelle.name for q in self.quellen):
            raise ValueError(f"Quelle '{quelle.name}' gibt es schon")
        self.quellen.append(quelle)
        return self

    def baue(self, handelstage: pd.DatetimeIndex, daten: dict) -> tuple[pd.DataFrame, dict[str, str]]:
        """Alle Quellen bauen -> (Merkmals-Tabelle, Spalte -> Gruppe)."""
        teile, gruppen = [], {}
        for q in self.quellen:
            df = q.bauen(handelstage, daten)
            if df is None or df.empty:
                continue
            df = df.reindex(handelstage)
            df.columns = [f"{q.name}{TRENNER}{c}" for c in df.columns]
            teile.append(df.astype(float))
            gruppen.update({c: q.gruppe for c in df.columns})
        if not teile:
            raise ValueError("Keine Quelle hat Merkmale geliefert")
        return pd.concat(teile, axis=1), gruppen


def gruppen_von(spalten, gruppen: dict[str, str] | None = None) -> dict[str, str]:
    """Spalte -> Gruppe. Ohne Angabe gilt der Praefix vor ':' als Gruppe."""
    gruppen = gruppen or {}
    return {c: gruppen.get(c, c.split(TRENNER)[0]) for c in spalten}


# ===========================================================================
# Ziel (Label)
# ===========================================================================
def zukunftsrendite(close: pd.Series, horizont: int) -> pd.Series:
    """Rendite von Schluss t bis Schluss t+horizont. Die letzten 'horizont' Tage: NaN (noch unbekannt)."""
    return close.shift(-horizont) / close - 1


def ziel_richtung(close: pd.Series, horizont: int = 5, mindest: float = 0.0) -> pd.Series:
    """1.0, wenn der Kurs in 'horizont' Tagen um mehr als 'mindest' gestiegen ist, sonst 0.0.
    NaN, solange der Ausgang noch nicht feststeht. ACHTUNG: Das Ziel von Tag t kennt man
    erst am Tag t+horizont - prognose.py beachtet das beim Training (Purging)."""
    r = zukunftsrendite(close, horizont)
    return (r > mindest).astype(float).where(r.notna())


# ===========================================================================
# Fertige Quellen
# ===========================================================================
def _efficiency(close: pd.Series, n: int) -> pd.Series:
    """Kaufman Efficiency Ratio: 1 = gerader Trend, 0 = reines Hin und Her."""
    netto = (close - close.shift(n)).abs()
    weg = close.diff().abs().rolling(n).sum()
    return netto / weg.replace(0, np.nan)


def preis_merkmale(close: pd.Series, high: pd.Series | None = None, low: pd.Series | None = None,
                   volumen: pd.Series | None = None) -> pd.DataFrame:
    """Klassische, rein rueckwaertsgerichtete Kursmerkmale. Alle skaleninvariant
    (Renditen, Verhaeltnisse), damit ein Modell 2010 und 2025 vergleichen kann."""
    lr = np.log(close).diff()
    m = pd.DataFrame(index=close.index)
    for n in (1, 5, 20, 60, 120):
        m[f"rendite_{n}"] = np.log(close / close.shift(n))
    vol20 = lr.rolling(20).std()
    vol60 = lr.rolling(60).std()
    m["vola_20"] = vol20 * np.sqrt(252)
    m["vola_verhaeltnis"] = vol20 / vol60
    for n in (50, 200):
        m[f"abstand_sma_{n}"] = (close / close.rolling(n).mean() - 1) / (vol60 * np.sqrt(n))
    m["effizienz_20"] = _efficiency(close, 20)
    hoch, tief = close.rolling(60).max(), close.rolling(60).min()
    m["lage_60"] = (close - tief) / (hoch - tief).replace(0, np.nan)        # 0 = Tief, 1 = Hoch
    m["rendite_20_z"] = m["rendite_20"] / (vol60 * np.sqrt(20))             # Trendstaerke in Vola-Einheiten
    if high is not None and low is not None:
        spanne = np.log(high / low)
        m["spanne_rel"] = spanne.rolling(5).mean() / spanne.rolling(60).mean()
    if volumen is not None and (volumen > 0).mean() > 0.5:
        lv = np.log(volumen.replace(0, np.nan))
        m["volumen_z"] = (lv - lv.rolling(60).mean()) / lv.rolling(60).std()
    return m


def kontext_merkmale(daten: dict, handelstage: pd.DatetimeIndex, ohne: str | None = None) -> pd.DataFrame:
    """Wenige Merkmale je Kontext-Markt (Dollar, Zinsen, Aktien, VIX ...)."""
    m = pd.DataFrame(index=handelstage)
    for t, df in daten.items():
        if t == ohne:
            continue
        c = df["Close"].reindex(handelstage)
        name = t.replace("^", "").replace("-", "").replace(".", "").replace(TRENNER, "")
        if (c <= 0).any() or t.upper() in ("^TNX", "^IRX", "^FVX", "^TYX"):
            m[f"{name}_aend_20"] = c - c.shift(20)                           # Zinsen: Differenz statt Rendite
        else:
            m[f"{name}_rendite_20"] = np.log(c / c.shift(20))
        m[f"{name}_z_250"] = (c - c.rolling(250).mean()) / c.rolling(250).std()
    return m


def preis_quelle(ticker: str) -> MerkmalsQuelle:
    def bauen(handelstage, daten):
        df = daten[ticker].reindex(handelstage)
        vol = df["Volume"] if "Volume" in df else None
        return preis_merkmale(df["Close"], df.get("High"), df.get("Low"), vol)
    return MerkmalsQuelle("preis", bauen, gruppe="Preis", beschreibung=f"Kursmerkmale von {ticker}")


def kontext_quelle(ziel_ticker: str) -> MerkmalsQuelle:
    return MerkmalsQuelle("kontext", lambda tage, daten: kontext_merkmale(daten, tage, ohne=ziel_ticker),
                          gruppe="Kontext-Maerkte", beschreibung="Dollar, Zinsen, Aktien, VIX")


def tabellen_quelle(name: str, tabelle: pd.DataFrame, gruppe: str = "", beschreibung: str = "") -> MerkmalsQuelle:
    """Fertig berechnete Merkmale (z. B. makro_strategie.baue_merkmale) als Quelle anmelden.
    Die Tabelle muss bereits zeitlich korrekt auf Handelstage gelegt sein
    (bei Makro: makro_daten.auf_handelstage erledigt das)."""
    def bauen(handelstage, daten):
        return tabelle.reindex(handelstage)
    return MerkmalsQuelle(name, bauen, gruppe=gruppe or name, beschreibung=beschreibung)


def regime_quelle(funktion: Callable[[pd.DatetimeIndex, dict], pd.DataFrame]) -> MerkmalsQuelle:
    """Hilfsfunktion fuer regime.py / strukturbruch.py (Ideen 81, 82)."""
    return MerkmalsQuelle("regime", funktion, gruppe="Regime")


def standard_katalog(ticker: str, mit_kontext: bool = True) -> MerkmalsKatalog:
    k = MerkmalsKatalog().dazu(preis_quelle(ticker))
    if mit_kontext:
        k.dazu(kontext_quelle(ticker))
    return k


# ===========================================================================
# Blick-in-die-Zukunft-Pruefung fuer Merkmale
# ===========================================================================
def pruefe_merkmal_lookahead(quelle: MerkmalsQuelle, daten: dict, handelstage: pd.DatetimeIndex,
                             stichproben: int = 12, seed: int = 0, toleranz: float = 1e-9) -> list[str]:
    """Wie validierung.pruefe_lookahead, aber fuer Merkmale: Der Wert an Tag t muss gleich
    sein, egal ob die Quelle die ganze Historie sieht oder nur Daten bis t.
    Rueckgabe: Liste der Abweichungen (leer = in Ordnung)."""
    voll = quelle.bauen(handelstage, daten).reindex(handelstage)
    rng = np.random.default_rng(seed)
    n = len(handelstage)
    kandidaten = rng.choice(np.arange(n // 4, n - 1), size=min(stichproben, n // 2), replace=False)
    fehler = []
    for i in sorted(kandidaten):
        tag = handelstage[i]
        teil_daten = {t: df.loc[:tag] for t, df in daten.items()}
        teil = quelle.bauen(handelstage[: i + 1], teil_daten).reindex(handelstage[: i + 1])
        a, b = voll.loc[tag], teil.loc[tag]
        gleich = np.isclose(a.values.astype(float), b.values.astype(float), atol=toleranz, equal_nan=True)
        if not gleich.all():
            spalten = [c for c, ok in zip(voll.columns, gleich) if not ok]
            fehler.append(f"{quelle.name} {tag.date()}: {', '.join(spalten[:5])} haengen von spaeteren Daten ab")
    return fehler
