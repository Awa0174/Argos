"""
Kuenstliche Daten mit BEKANNTER Wahrheit - fuer Tests und die Demo.

Bei echten Kursen weiss niemand, welches Merkmal wirklich hilft. Hier schon:
  "gut:*"     beeinflussen das Ziel wirklich
  "rauschen:*" sind reiner Zufall
So kann man pruefen, ob die Werkzeuge (Ablation, Kalibrierung, Enthaltung ...)
das Richtige erkennen. Ergebnisse mit diesen Daten sagen NICHTS ueber echte Maerkte.
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def kuenstliche_aufgabe(n: int = 3000, seed: int = 0, staerke: float = 1.0, rauschen: int = 3,
                        bruch_bei: int | None = None, verschiebung_ab: int | None = None,
                        start: str = "2010-01-04") -> tuple[pd.DataFrame, pd.Series]:
    """Liefert (X, y) mit Horizont 1 (Ziele ueberlappen nicht).

    staerke          wie stark 'gut:a' und 'gut:b' das Ziel bestimmen (0 = gar nicht)
    bruch_bei        ab dieser Zeile kehrt sich der Zusammenhang um (Strukturbruch)
    verschiebung_ab  ab dieser Zeile sind die Merkmale verschoben (Drift: Mittelwert +3)
    """
    rng = np.random.default_rng(seed)
    index = pd.bdate_range(start, periods=n)
    a = rng.normal(size=n)
    b = rng.normal(size=n)
    # leichte Autokorrelation wie bei echten Merkmalen
    b = pd.Series(b).ewm(span=5).mean().values * 2
    vorzeichen = np.ones(n)
    if bruch_bei is not None:
        vorzeichen[bruch_bei:] = -1
    logit = vorzeichen * staerke * (0.9 * a - 0.6 * b)
    p = 1 / (1 + np.exp(-logit))
    y = (rng.random(n) < p).astype(float)
    X = pd.DataFrame({"gut:a": a, "gut:b": b}, index=index)
    for k in range(rauschen):
        X[f"rauschen:r{k}"] = rng.normal(size=n)
    if verschiebung_ab is not None:
        X.iloc[verschiebung_ab:] += 3.0
    return X, pd.Series(y, index=index, name="ziel")


def wahre_wahrscheinlichkeit(X: pd.DataFrame, staerke: float = 1.0) -> pd.Series:
    """Die echte Wahrscheinlichkeit (nur ohne Bruch gueltig) - ein perfektes Modell."""
    logit = staerke * (0.9 * X["gut:a"] - 0.6 * X["gut:b"])
    return 1 / (1 + np.exp(-logit))


def kuenstliche_kurse(n: int = 3000, seed: int = 1, regime_wechsel: tuple[int, ...] = (),
                      start: str = "2010-01-04") -> dict[str, pd.DataFrame]:
    """OHLCV-Kurse fuer einen Ticker 'TEST'. An den Stellen in regime_wechsel springt
    die Schwankung zwischen ruhig (0,6 %/Tag) und unruhig (2,2 %/Tag) hin und her."""
    rng = np.random.default_rng(seed)
    index = pd.bdate_range(start, periods=n)
    vola = np.full(n, 0.006)
    unruhig = False
    grenzen = list(regime_wechsel) + [n]
    alt = 0
    for g in grenzen:
        vola[alt:g] = 0.022 if unruhig else 0.006
        unruhig = not unruhig
        alt = g
    r = rng.normal(0.0002, 1, n) * vola
    close = 100 * np.exp(np.cumsum(r))
    open_ = close * np.exp(rng.normal(0, 0.002, n))
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, 0.003, n)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.003, n)))
    vol = rng.lognormal(15, 0.3, n)
    return {"TEST": pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": vol},
                                 index=index)}


def nichtlineare_aufgabe(n: int = 3000, seed: int = 0, staerke: float = 1.0) -> tuple[pd.DataFrame, pd.Series]:
    """Wie kuenstliche_aufgabe, aber das Ziel haengt von einer WECHSELWIRKUNG ab:
    steigt eher, wenn a und b dasselbe Vorzeichen haben (z. B. 'Trend UND niedrige Vola').
    Eine logistische Regression (nur gerade Linien) kann das nicht lernen, Boosting schon."""
    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2010-01-04", periods=n)
    a, b = rng.normal(size=n), rng.normal(size=n)
    logit = staerke * 1.5 * np.tanh(a * b)
    y = (rng.random(n) < 1 / (1 + np.exp(-logit))).astype(float)
    X = pd.DataFrame({"gut:a": a, "gut:b": b, "rauschen:r0": rng.normal(size=n)}, index=index)
    return X, pd.Series(y, index=index, name="ziel")
