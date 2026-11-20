"""
79  Google Search Demand Tracker - Suchinteresse aus Google Trends
==============================================================

Woher: https://trends.google.com -> Suchbegriff eingeben -> Zeitraum (z. B. "Letzte 5 Jahre"
fuer Wochenwerte, "2004 bis heute" fuer Monatswerte) -> Herunterladen-Pfeil -> CSV.
Datei in den Ordner alternativ/trends/ legen, Name: TICKER_beschreibung.csv
  Beispiel: NKE_nike_schuhe.csv   -> Signal fuer die Nike-Aktie (Yahoo-Ticker NKE)
            GLD_gold_kaufen.csv   -> Signal fuer Gold
Wir benutzen KEIN inoffizielles Abruf-Paket (pytrends): Google sperrt das regelmaessig, und
die Nutzungsbedingungen sehen automatisches Abfragen nicht vor. Handarbeit ist hier ehrlicher.

Drei Haken, die Google selbst nennt, und was wir dagegen tun:
  1. Die Werte sind relativ (0 bis 100, 100 = Hoechstwert IM GEWAEHLTEN ZEITRAUM).
     -> Wir rechnen nur mit Verhaeltnissen innerhalb EINER Datei (heute gegen Vorjahr).
        Der Massstab kuerzt sich dabei heraus.
  2. Es ist eine Stichprobe. Zwei Downloads an verschiedenen Tagen liefern leicht andere Zahlen.
     -> rausch_vergleich(): denselben Begriff zweimal herunterladen und messen, wie gross das
        Rauschen gegen das Signal ist. Ist es aehnlich gross, taugt der Begriff nicht.
  3. Die ganze Historie stammt aus EINEM heutigen Download. Was man damals gesehen haette,
     kann leicht anders gewesen sein. Das bleibt eine Schwaeche jedes Trends-Backtests.

Hypothese (je Datei): mehr Suchinteresse als im Vorjahr -> mehr Nachfrage -> Aktie besser.
Nur ein INDIREKTER Hinweis: Suchen sind nicht Kaeufe, und Schlagzeilen treiben Suchen auch.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import numpy as np
import pandas as pd

from . import basis as b

TRENDS_ORDNER = b.ORDNER / "trends"
_DATUM = re.compile(r"^\s*\"?\d{4}-\d{2}")


def lese_trends_csv(pfad: str | Path) -> pd.Series:
    """Google-Trends-Export -> Series (Index = Periodenbeginn). Kopfzeilen wie
    'Kategorie: Alle Kategorien' werden uebersprungen, '<1' wird zu 0,5."""
    zeilen = Path(pfad).read_text(encoding="utf-8-sig").splitlines()
    erste = next((i for i, z in enumerate(zeilen) if _DATUM.match(z)), None)
    if erste is None or erste == 0:
        raise ValueError(f"{pfad}: keine Datenzeilen im Google-Trends-Format gefunden")
    text = "\n".join(zeilen[erste - 1:])
    t = pd.read_csv(io.StringIO(text), sep=None, engine="python")
    werte = t.iloc[:, 1].astype(str).str.strip().replace({"<1": "0.5"})
    s = pd.Series(pd.to_numeric(werte, errors="coerce").values, index=pd.to_datetime(t.iloc[:, 0]),
                  name=str(t.columns[1]))
    return s.dropna().sort_index()


def takt(s: pd.Series) -> str:
    """'tag', 'woche' oder 'monat' - am typischen Abstand der Daten erkannt."""
    abstand = pd.Series(s.index).diff().dt.days.median()
    return "tag" if abstand <= 1.5 else ("woche" if abstand <= 8 else "monat")


def veroeffentlicht(s: pd.Series) -> pd.DatetimeIndex:
    """Wann war ein Wert vollstaendig? Woche (beginnt Sonntag): nach Wochenende + 1 Tag.
    Monat: 2 Tage nach Monatsende. Tag: 3 Tage spaeter. Lieber etwas zu spaet als zu frueh."""
    t = takt(s)
    if t == "woche":
        return s.index + pd.Timedelta(days=8)
    if t == "monat":
        return s.index + pd.offsets.MonthBegin(1) + pd.Timedelta(days=2)
    return s.index + pd.Timedelta(days=3)


def als_quelle(s: pd.Series, handelstage: pd.DatetimeIndex) -> pd.DataFrame:
    return b.verfuegbarkeits_tabelle(s.to_frame("suche"), veroeffentlicht(s), handelstage, None)


MAX_ALTER_TAGE = {"tag": 5, "woche": 14, "monat": 40}    # so alt darf der letzte nutzbare Wert sein


def stand(tab: pd.DataFrame) -> tuple[pd.Timestamp | None, int]:
    """Wie frisch ist die Datei? Rueckgabe: (Tag, ab dem ihr letzter Wert nutzbar war; erlaubtes Alter in
    Tagen). Die Dateien werden von Hand heruntergeladen. Ist der letzte Wert aelter als erlaubt, fehlt
    mindestens ein neuerer: Dann rechnet die Regel mit einem Stand, den es im Backtest so nie gab."""
    if tab is None or len(tab) == 0:
        return None, MAX_ALTER_TAGE["woche"]
    abstand = pd.Series(pd.DatetimeIndex(tab["periode"]).unique()).sort_values().diff().dt.days.median()
    art = "tag" if abstand <= 1.5 else ("woche" if abstand <= 8 else "monat")
    return pd.Timestamp(tab.index.max()), MAX_ALTER_TAGE[art]


# ===========================================================================
# Merkmale
# ===========================================================================
def vorjahres_veraenderung(tab: pd.DataFrame) -> pd.Series:
    """log(Mittel der letzten Perioden / dieselben Perioden ein Jahr frueher).
    Woche: 4 Wochen, 52 Wochen zurueck (364 Tage, gleicher Wochentag). Monat: 3 Monate, 12 zurueck."""
    s = pd.Series(tab["suche"].values, index=pd.DatetimeIndex(tab["periode"]))
    t = takt(s)
    fenster = {"tag": 28, "woche": 4, "monat": 3}[t]
    glatt = s.rolling(fenster, min_periods=fenster).mean()
    if t == "monat":
        vorher = glatt.reindex(glatt.index - pd.DateOffset(years=1)).values
    else:
        vorher = glatt.reindex(glatt.index - pd.Timedelta(days=364)).values
    return pd.Series(np.log((glatt.values + 0.5) / (vorher + 0.5)), index=tab.index)


def score_trends(tab: pd.DataFrame, params: dict) -> pd.Series:
    vv = vorjahres_veraenderung(tab)
    min_n = {"tag": 365, "woche": 52, "monat": 24}[takt(pd.Series(tab["suche"].values,
                                                              index=pd.DatetimeIndex(tab["periode"])))]
    return params.get("richtung", 1) * b.z_bisher(vv, min_n=min_n)


def rausch_vergleich(a: pd.Series, b_: pd.Series) -> dict:
    """Zwei Downloads desselben Begriffs (verschiedene Tage) vergleichen.
    Wichtigste Zahl: 'Signal-Korrelation' - wie aehnlich ist unser Vorjahres-Signal in beiden?
    Unter etwa 0,8 ist das Stichproben-Rauschen zu gross fuer einen Handelsansatz."""
    gemeinsam = a.index.intersection(b_.index)
    x, y = a.reindex(gemeinsam), b_.reindex(gemeinsam)

    def signal(s):
        tab = pd.DataFrame({"periode": s.index, "suche": s.values}, index=s.index)
        return vorjahres_veraenderung(tab)
    sx, sy = signal(x), signal(y)
    ok = sx.notna() & sy.notna()
    return {
        "gemeinsame Perioden": len(gemeinsam),
        "mittlere Abweichung (Punkte von 100)": float((x - y).abs().mean()),
        "groesste Abweichung (Punkte)": float((x - y).abs().max()),
        "Korrelation der Rohwerte": float(x.corr(y)),
        "Signal-Korrelation (Vorjahresvergleich)": float(sx[ok].corr(sy[ok])) if ok.sum() > 5 else float("nan"),
    }


# ===========================================================================
# Katalog aus den Dateien im Ordner trends/
# ===========================================================================
def dateien(ordner: Path | None = None) -> dict[str, tuple[str, Path]]:
    """{Quellenname: (Ticker, Pfad)} fuer alle TICKER_beschreibung.csv im Ordner.
    Ohne Angabe gilt TRENDS_ORDNER, nachgesehen erst beim Aufruf (nicht beim Import)."""
    ordner = Path(ordner) if ordner is not None else TRENDS_ORDNER
    if not ordner.exists():
        return {}
    out = {}
    for p in sorted(ordner.glob("*.csv")):
        if "_" not in p.stem:
            print(f"  {p.name}: Name muss TICKER_beschreibung.csv sein - uebersprungen")
            continue
        ticker = p.stem.split("_", 1)[0].upper()
        out[f"alt:trends:{p.stem}"] = (ticker, p)
    return out


def katalog(quellen_namen: dict[str, str]) -> dict:
    """quellen_namen: {Quellenname: Ticker}. Je Datei eine Strategie mit 2 Varianten."""
    from validierung import parameter_gitter as g
    return {
        f"79 Suchinteresse {q.split(':', 2)[2]} ({t})": (
            b.long_flat_strategie(t, q, score_trends, max_alter_tage=45),
            g(schwelle=[0.0, 1.0]), {"schwelle": 0.0})
        for q, t in quellen_namen.items()
    }


def lagebild(quellen: dict) -> dict[str, str]:
    out = {}
    for q, tab in quellen.items():
        if q.startswith("alt:trends:"):
            vv = vorjahres_veraenderung(tab).dropna()
            if len(vv):
                out[f"Suche '{q.split(':', 2)[2]}' gegen Vorjahr"] = f"{(np.exp(vv.iloc[-1]) - 1) * 100:+.0f} %"
    return out


def demo_reihe(start: str = "2010-01-03", ende: str = "2026-11-08", seed: int = 4) -> pd.Series:
    rng = np.random.default_rng(seed)
    wochen = pd.date_range(start, ende, freq="W-SUN")
    n = len(wochen)
    trend = np.cumsum(rng.normal(0, 0.03, n))
    saison = 0.3 * np.sin(2 * np.pi * wochen.dayofyear.values / 365.25)
    roh = np.exp(trend + saison + rng.normal(0, 0.08, n))
    return pd.Series(np.round(roh / roh.max() * 100), index=wochen, name="demo: (Welt)")
