"""
Kuenstliche Makrodaten zum Ausprobieren ohne Internet und ohne API-Schluessel.
ALLES HIER IST ERFUNDEN. Die Zahlen haben die richtige FORM (Veroeffentlichungsverzug,
Revisionen, woechentliche Benzinpreise), aber nichts davon ist echt.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from makro_daten import VintageReihe, ohne_revisionen
from makro_signale import CPI_GEWICHTE


def _erster_freitag(monat: pd.Timestamp) -> pd.Timestamp:
    t = monat
    while t.weekday() != 4:
        t += pd.Timedelta(days=1)
    return t


def _werktag(t: pd.Timestamp) -> pd.Timestamp:
    while t.weekday() >= 5:
        t += pd.Timedelta(days=1)
    return t


def _mit_revisionen(werte: pd.Series, termine: list, rauschen: list[float], rng) -> list[tuple]:
    """Stand je Veroeffentlichung: wahre Werte + Fehler, der mit jeder weiteren Meldung kleiner wird.
    rauschen[k] = Fehler-Standardabweichung bei der (k+1)-ten Meldung, danach 0."""
    fehler = rng.normal(0, 1, (len(werte), len(rauschen))) * np.array(rauschen)
    staende = []
    for i, tag in enumerate(termine):
        stand = werte.iloc[:i + 1].copy()
        for alter in range(min(len(rauschen), i + 1)):
            j = i - alter
            stand.iloc[j] += fehler[j, alter]
        staende.append((tag, stand.round(3)))
    return staende


def demo_makro(start: str = "2000-01-01", ende: str = "2026-09-01", seed: int = 3) -> dict:
    """Gibt ein dict mit VintageReihen zurueck:
       PAYEMS, Energie, Nahrung, Kernwaren, Kerndienstleistungen, Gesamt, GASREGW."""
    rng = np.random.default_rng(seed)
    monate = pd.date_range(start, ende, freq="MS")
    n = len(monate)
    zyklus = np.sin(np.arange(n) / 30)

    # --- Arbeitsmarkt: Stellen in Tausend, Meldung am ersten Freitag des Folgemonats
    zuwachs = 120 + 80 * zyklus + rng.normal(0, 90, n)
    stellen = pd.Series(130_000 + np.cumsum(zuwachs), index=monate)
    termine_nfp = [_erster_freitag(m + pd.DateOffset(months=1)) for m in monate]
    payems = VintageReihe.aus_staenden(_mit_revisionen(stellen, termine_nfp, [60, 40, 20], rng), "PAYEMS")

    # --- Benzin: woechentlich montags, wird nie revidiert
    wochen = pd.date_range(start, pd.Timestamp(ende) + pd.offsets.MonthEnd(1), freq="W-MON")
    benzin = pd.Series(1.5 * np.exp(np.cumsum(rng.normal(0.0008, 0.025, len(wochen)))), index=wochen)
    gas = ohne_revisionen(benzin.round(3), pd.Series(wochen), "GASREGW")
    gas_mm = benzin.groupby(benzin.index.to_period("M").to_timestamp()).mean().pct_change() * 100
    gas_mm = gas_mm.reindex(monate).fillna(0).values

    # --- CPI-Bestandteile (Index), Meldung um den 13. des Folgemonats
    mm = {
        "Energie": 0.05 + 0.45 * gas_mm + rng.normal(0, 0.5, n),
        "Nahrung": 0.2 + 0.1 * zyklus + rng.normal(0, 0.15, n),
        "Kernwaren": 0.05 + 0.1 * zyklus + rng.normal(0, 0.15, n),
        "Kerndienstleistungen": 0.25 + 0.08 * zyklus + rng.normal(0, 0.08, n),
    }
    mm["Gesamt"] = sum(CPI_GEWICHTE[k] * v for k, v in mm.items())
    termine_cpi = [_werktag(m + pd.DateOffset(months=1, days=12)) for m in monate]
    reihen = {"PAYEMS": payems, "GASREGW": gas}
    for name, r in mm.items():
        index = pd.Series(100 * np.cumprod(1 + r / 100), index=monate)
        reihen[name] = VintageReihe.aus_staenden(_mit_revisionen(index, termine_cpi, [0.03], rng), name)
    return reihen


SAETZE = {
    +1: ["Inflation remains elevated and the Committee is highly attentive to inflation risks.",
         "The Committee decided to raise the target range for the federal funds rate.",
         "The Committee anticipates that ongoing increases in the target range will be appropriate.",
         "The labor market remains tight and economic activity has been strong.",
         "Policy will need to remain sufficiently restrictive for some time."],
    -1: ["Inflation has eased over the past year and labor market conditions have eased.",
         "The Committee decided to lower the target range for the federal funds rate.",
         "Downside risks to employment have increased.",
         "Economic growth has slowed and household spending has moderated.",
         "The Committee will be patient as it determines future adjustments."],
    0: ["The Committee seeks to achieve maximum employment and inflation at the rate of 2 percent over the longer run.",
        "In assessing the appropriate stance of monetary policy, the Committee will continue to monitor incoming information.",
        "The Committee would be prepared to adjust the stance of monetary policy as appropriate.",
        "Voting for the monetary policy action were all members of the Committee."],
}


def demo_texte(start: str = "2000-01-01", ende: str = "2026-09-01", seed: int = 5,
               haltung: pd.Series | None = None) -> pd.DataFrame:
    """Kuenstliche 'Statements' acht Mal im Jahr, aus Bausteinsaetzen zusammengesetzt.
    haltung: optional eine Series (Datum -> -1..+1), nach der die Saetze gewaehlt werden."""
    rng = np.random.default_rng(seed)
    tage = pd.date_range(start, ende, freq="6W-WED")
    zeilen = []
    for i, t in enumerate(tage):
        h = float(haltung.asof(t)) if haltung is not None and len(haltung) else np.sin(i / 9)
        anzahl = rng.integers(1, 4)
        richtung = +1 if h > 0 else -1
        saetze = list(SAETZE[0]) + list(rng.choice(SAETZE[richtung], size=anzahl, replace=False))
        if rng.random() < 0.3:
            saetze.append(str(rng.choice(SAETZE[-richtung])))
        zeilen.append({"bank": "FED", "datum": t, "datei": f"{t.date()}.txt (KUENSTLICH)",
                       "text": " ".join(saetze)})
    return pd.DataFrame(zeilen)
