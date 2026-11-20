"""
Makro-Merkmale zusammenfuehren und als Beispiel-Strategie fuer Gold durch die Validierung schicken.

baue_merkmale()        alle Signale aus 31, 33, 34, 35 als Tabelle je Handelstag (zeitlich sauber)
gold_scores()          daraus je Signal-Gruppe ein Score (das, womit die Strategie rechnet)
baue_gold_strategie()  macht daraus eine Strategie im Format von validierung.py:
                       strategie(daten, params) -> Gewichte

Die Richtung je Signal ist eine HYPOTHESE (siehe GOLD_VORZEICHEN), keine Tatsache.
Ob sie stimmt, entscheidet allein die Validierung - und auf echten Daten moeglicherweise: nein.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import makro_signale as ms
import zentralbank_sprache as zs
from makro_daten import uhrzeit_von

# Name in diesem Projekt -> FRED-Kennung (fuer Uhrzeit der Veroeffentlichung und zum Laden)
FRED_ID = {
    "PAYEMS": "PAYEMS",
    "Gesamt": "CPIAUCSL",
    "Energie": "CPIENGSL",
    "Nahrung": "CPIUFDSL",
    "Kernwaren": "CUSR0000SACL1E",
    "Kerndienstleistungen": "CUSR0000SASLE",
    "GASREGW": "GASREGW",
}

# Hypothese: was ist gut fuer Gold? +1 = hoher Wert -> Gold kaufen, -1 = niedriger Wert -> Gold kaufen
GOLD_VORZEICHEN = {
    "wachstum_surprise": -1,     # Konjunktur schwaecher als erwartet -> eher Zinssenkungen -> Gold
    "inflation_surprise": +1,    # Inflation hoeher als erwartet -> Inflationsschutz gefragt
    "inflation_impuls": +1,      # Inflation beschleunigt sich gerade
    "arbeitsmarkt_revision": -1, # Vormonate nach unten korrigiert -> Arbeitsmarkt schwaecher
    "fed_haltung": -1,           # taubenhafte Fed -> tiefere Realzinsen -> Gold
}
SIGNAL_GRUPPEN = {
    "alle": list(GOLD_VORZEICHEN),
    "inflation": ["inflation_surprise", "inflation_impuls"],
    "wachstum": ["wachstum_surprise", "arbeitsmarkt_revision"],
    "fed": ["fed_haltung"],
}


def baue_merkmale(quellen: dict, handelstage: pd.DatetimeIndex, konsens: pd.DataFrame | None = None,
                  mit_nowcast: bool = True) -> pd.DataFrame:
    """quellen: VintageReihen unter den Namen aus FRED_ID, optional 'texte' (Tabelle aus
    zentralbank_sprache.lade_texte). Alles, was fehlt, wird einfach weggelassen."""
    m = pd.DataFrame(index=handelstage)
    uhr = {n: uhrzeit_von(i) for n, i in FRED_ID.items()}

    if "PAYEMS" in quellen:
        p = quellen["PAYEMS"]
        nw = ms.neue_werte(p, ms.monatsveraenderung)
        u = ms.ueberraschungen(nw, konsens=konsens, indikator="PAYEMS")
        m["wachstum_surprise"] = ms.surprise_index([u], handelstage, [uhr["PAYEMS"]])
        m["arbeitsmarkt_revision"] = ms.revisions_signal(p, handelstage, uhr["PAYEMS"])

    teile = {n: quellen[n] for n in ms.CPI_GEWICHTE if n in quellen}
    if teile:
        impuls = ms.inflations_impuls(teile, handelstage, uhr["Gesamt"])
        m["inflation_impuls"] = impuls["impuls"]
        m["inflation_breite"] = impuls["breite"]
    if "Gesamt" in quellen:
        nowcast = None
        if mit_nowcast and "Energie" in quellen and "GASREGW" in quellen:
            nowcast = ms.energie_nowcast(quellen["Energie"], quellen["GASREGW"])
        erwartung = ms.cpi_erwartung(teile, quellen["Gesamt"], nowcast) if teile else None
        nw = ms.neue_werte(quellen["Gesamt"], ms.prozent_zum_vormonat)
        u = ms.ueberraschungen(nw, erwartung, konsens=konsens, indikator="CPIAUCSL")
        m["inflation_surprise"] = ms.surprise_index([u], handelstage, [uhr["Gesamt"]])

    texte = quellen.get("texte")
    if texte is not None and len(texte):
        a = zs.analyse(texte)
        if (a["bank"] == "FED").any():
            m["fed_haltung"] = zs.haltung_taeglich(a, "FED", handelstage, uhrzeit_von("FED"), glaetten=2)
        if (a["bank"] == "EZB").any():
            m["ezb_haltung"] = zs.haltung_taeglich(a, "EZB", handelstage, uhrzeit_von("EZB"), glaetten=2)
    return m


def z_werte(merkmale: pd.DataFrame, min_tage: int = 252) -> pd.DataFrame:
    """Macht Signale vergleichbar: (Wert - bisheriger Mittelwert) / bisherige Schwankung.
    'bisherig' = expanding, also nur Vergangenheit. Kein Blick in die Zukunft."""
    mittel = merkmale.expanding(min_periods=min_tage).mean()
    streu = merkmale.expanding(min_periods=min_tage).std()
    return ((merkmale - mittel) / streu.replace(0, np.nan)).clip(-4, 4)


def gold_score(merkmale: pd.DataFrame, signal: str = "alle") -> pd.Series:
    z = z_werte(merkmale)
    spalten = [s for s in SIGNAL_GRUPPEN[signal] if s in z.columns]
    if not spalten:
        return pd.Series(np.nan, index=merkmale.index)
    return pd.concat([z[s] * GOLD_VORZEICHEN[s] for s in spalten], axis=1).mean(axis=1)


def gold_scores(merkmale: pd.DataFrame) -> pd.DataFrame:
    """Die Scores aller Signal-Gruppen als Tabelle (je Gruppe eine Spalte). Genau damit rechnet die
    Strategie - und genau diese Tabelle baut der Bau-Check in regeln.py aus dem Archiv von damals nach."""
    return pd.DataFrame({name: gold_score(merkmale, name) for name in SIGNAL_GRUPPEN})


def baue_gold_strategie(merkmale: pd.DataFrame, ticker: str = "GLD"):
    """Gibt eine Strategie-Funktion fuer validierung.py zurueck.
    params: {"signal": "alle"|"inflation"|"wachstum"|"fed", "schwelle": 0.0}
    Gold halten (100 %), wenn der Score ueber der Schwelle liegt, sonst Cash."""
    scores = gold_scores(merkmale)

    def strategie(daten: dict, params: dict) -> pd.DataFrame:
        index = daten[ticker].index
        s = scores[params.get("signal", "alle")].reindex(index)
        w = (s > params.get("schwelle", 0.0)).astype(float)       # NaN (noch keine Daten) -> 0 = Cash
        return pd.DataFrame({ticker: w}, index=index)

    return strategie
