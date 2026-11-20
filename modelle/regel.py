"""
Die Prognosemodelle (81-90) als EINE Handelsregel fuer die Regel-Zentrale.
============================================================================

Bisher lief die Modellkette nur als Bericht (python -m modelle.starten). Hier wird sie zu einer
Regel wie jede andere: strategie(daten, params) -> Gewichte. Damit muss sie durch dieselben fuenf
Pruefungen wie SMA 200 und alle anderen.

Die Kette ist fest (eine einzige Variante, nichts zum Aussuchen):
  1. Merkmale je Tag: Kurs-Merkmale von Gold, Nachbarmaerkte (Dollar, Zinsen, Aktien, VIX),
     Marktphasen (81) und die Stellung der sieben Gold-Signale (drin / nicht drin).
  2. Zwei Modelle sagen die Wahrscheinlichkeit, dass Gold in 5 Handelstagen hoeher steht:
     eine logistische Regression und ein Gradient Boosting (83). Gelernt wird nur aus der
     Vergangenheit, neu trainiert jedes Quartal (Walk-Forward mit Sicherheitsabstand).
  3. Kalibrierung (87): Die Wahrscheinlichkeiten werden an frueheren Treffern geeicht.
  4. Ensemble (86): Beide Modelle werden zu einer Prognose verbunden (Stacking).
  5. Enthaltung (88): Gehandelt wird nur, wenn die Wahrscheinlichkeit deutlich ueber 50 % liegt,
     die Modelle sich einig sind UND fruehere, aehnlich sichere Prognosen nachweislich oefter
     richtig lagen als stumpfes Raten. Sonst: Cash.

Bewusst NICHT uebernommen aus modelle/starten.py: Dort wird am Ende das Modell gewaehlt, das
ueber die ganze gezeigte Zeit besser war. Das ist fuer einen Bericht in Ordnung, in einer Handelsregel
waere es ein Blick in die Zukunft. Hier gilt immer das Ensemble. Die Waechter fuer Drift (89)
und Strukturbruch (82) laufen weiter im Bericht, sind aber nicht Teil der Regel.

Rechenzeit: Ein Durchlauf dauert etwa eine halbe Minute. Deshalb merkt sich die Regel ihr
Ergebnis je Datenstand, und der Blick-in-die-Zukunft-Check nimmt nur vier Stichproben.

Die Idee und was sie widerlegt, steht in HYPOTHESEN.md unter "81-90 Prognosemodell".
"""
from __future__ import annotations

import pandas as pd

from modelle import boosting as gb
from modelle import enthaltung as en
from modelle import ensemble as es
from modelle import kalibrierung as kal
from modelle import merkmale as mm
from modelle import prognose as pg
from modelle import regime as rg

TICKER = "GLD"
NAME = f"81-90 Prognosemodell ({TICKER})"
STANDARD = {"horizont": 5}       # Prognose ueber 5 Handelstage
GITTER = [STANDARD]              # genau EINE Variante
ANLAUF = 756                     # 3 Jahre Daten, bevor das erste Modell trainiert wird
VORLAUF = ANLAUF
LOOKAHEAD_STICHPROBEN = 4        # jede Stichprobe rechnet die ganze Kette neu

_GEMERKT: dict = {}              # Datenstand -> Entscheidungen (spart Rechenzeit, aendert nichts)


def signal_quelle() -> mm.MerkmalsQuelle:
    """Die sieben Gold-Signale als Merkmale: je Signal 1.0 (drin) oder 0.0 (nicht drin)."""
    def bauen(handelstage, daten):
        import signale as s
        m = pd.DataFrame(index=handelstage)
        for name, (strat, _gitter, standard, _ohne) in s.katalog().items():
            m["nr" + name.split()[0]] = strat(daten, standard)[s.GOLD].reindex(handelstage)
        return m
    return mm.MerkmalsQuelle("signale", bauen, gruppe="Gold-Signale",
                             beschreibung="Stellung der sieben Gold-Signale")


def katalog(ticker: str = TICKER) -> mm.MerkmalsKatalog:
    return mm.standard_katalog(ticker).dazu(rg.regime_quelle(ticker)).dazu(signal_quelle())


def entscheidungen(daten: dict[str, pd.DataFrame], horizont: int = 5, ticker: str = TICKER) -> pd.DataFrame:
    """Die ganze Kette einmal rechnen. Rueckgabe: Tabelle von enthaltung.entscheide()
    (Spalten u. a. p, signal, grund). signal = 1 heisst: heute Abend Gold kaufen oder halten."""
    tage = daten[ticker].index
    X, _gruppen = katalog(ticker).baue(tage, daten)
    y = mm.ziel_richtung(daten[ticker]["Close"], horizont)
    lauf = dict(horizont=horizont, start=ANLAUF, neu_alle=63)
    roh = {"Logistisch": pg.walk_forward_prognose(X, y, pg.logistisch, "Logistisch", **lauf),
           "Boosting": pg.walk_forward_prognose(X, y, gb.gradient_boosting, "Boosting", **lauf)}
    kalibriert = {n: kal.kalibriere_walk_forward(p, "platt") for n, p in roh.items()}
    ensemble = es.kombiniere(kalibriert, "stacking")
    return en.entscheide(ensemble, en.EnthaltungsRegeln(), streuung=ensemble.extra["streuung"])


def _datenstand(daten: dict[str, pd.DataFrame], horizont: int, ticker: str) -> tuple:
    """Woran die Regel erkennt, dass sie genau diese Daten schon gerechnet hat."""
    teile = [horizont, ticker]
    for name in sorted(daten):
        close = daten[name]["Close"]
        teile += [name, len(close), str(close.index[0]), str(close.index[-1]),
                  round(float(close.iloc[-1]), 6), round(float(close.sum()), 4)]
    return tuple(teile)


def baue_strategie(ticker: str = TICKER):
    """Strategie-Funktion fuer validierung.py und regeln.py."""
    def strategie(daten: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
        horizont = int(params.get("horizont", 5))
        tage = daten[ticker].index
        if len(tage) <= ANLAUF + 1:                  # zu wenig Historie: noch keine Prognose, also Cash
            return pd.DataFrame({ticker: 0.0}, index=tage)
        stand = _datenstand(daten, horizont, ticker)
        if stand not in _GEMERKT:
            if len(_GEMERKT) > 12:                   # nicht unbegrenzt wachsen lassen
                _GEMERKT.clear()
            _GEMERKT[stand] = entscheidungen(daten, horizont, ticker)
        return pg.als_gewichte(_GEMERKT[stand]["signal"], ticker)
    return strategie


def gruende(daten: dict[str, pd.DataFrame], horizont: int = 5, ticker: str = TICKER) -> pd.Series:
    """Zum Anschauen: Wie oft gab es ein Signal, wie oft welche Art von Enthaltung?"""
    return entscheidungen(daten, horizont, ticker)["grund"].value_counts()
