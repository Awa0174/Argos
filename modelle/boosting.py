"""
83  Gradient Boosting Prediction Engine
======================================

Gradient Boosting baut viele kleine Entscheidungsbaeume nacheinander; jeder korrigiert
die Fehler der vorherigen. Staerken fuer Markt- und Makrotabellen:
  - erkennt Wechselwirkungen ("Trend hilft nur bei niedriger Vola") und Schwellen
  - kommt mit fehlenden Werten klar (Makrodaten starten spaeter als Kurse)
  - Skalen egal (Prozent, Indexpunkte, z-Werte gemischt)
  - laeuft schnell auf der CPU (scikit-learn HistGradientBoosting, keine GPU noetig)
Schwaeche: lernt bei verrauschten Daten (= Maerkte) sehr gern Zufall auswendig.
Deshalb hier: flache Baeume, kleine Lernrate, grosse Blaetter, L2-Strafe - und die
Auswahl der Einstellungen auf einem zeitlich SPAETEREN, gepurgten Validierungsstueck.

    from modelle import boosting, prognose
    p = prognose.walk_forward_prognose(X, y, boosting.gradient_boosting, horizont=5)
    p = prognose.walk_forward_prognose(X, y, boosting.mit_auswahl(horizont=5), horizont=5)
"""
from __future__ import annotations

import itertools

import numpy as np
import pandas as pd

from modelle.prognose import log_verlust_je_tag

VORSICHTIG = dict(max_depth=3, learning_rate=0.02, max_iter=200, min_samples_leaf=150,
                  l2_regularization=1.0, max_features=0.8)

GITTER = {"max_depth": [2, 3], "min_samples_leaf": [50, 150], "max_iter": [100, 300]}


class _Boosting:
    """Duenne Huelle um HistGradientBoostingClassifier: Merkmale, die im Trainingszeitraum
    KOMPLETT fehlen (Quelle startet spaeter), werden ausgeblendet - scikit-learn bricht sonst ab.
    Spaeter auftauchende Werte dieser Spalten ignoriert das Modell, bis es neu trainiert wird."""

    def __init__(self, **einstellungen):
        from sklearn.ensemble import HistGradientBoostingClassifier
        self.modell = HistGradientBoostingClassifier(early_stopping=False, random_state=0, **einstellungen)

    def _leer(self, X):
        X = pd.DataFrame(X).copy()
        if self.leere_spalten:
            X[self.leere_spalten] = 0.0
        return X

    def fit(self, X, y, sample_weight=None):
        X = pd.DataFrame(X)
        self.leere_spalten = [c for c in X.columns if X[c].isna().all()]
        self.modell.fit(self._leer(X), y, sample_weight=sample_weight)
        self.classes_ = self.modell.classes_
        return self

    def predict_proba(self, X):
        return self.modell.predict_proba(self._leer(X))


def gradient_boosting(**einstellungen) -> object:
    """Fabrik mit vorsichtigen Standardwerten. Deterministisch (random_state=0) und ohne
    early_stopping, damit derselbe Lauf immer dasselbe ergibt.
    Ehrliche Warnung: Auch so vorsichtig weicht Boosting auf reinem Rauschen im Mittel
    um ~5 Prozentpunkte von 50 % ab (gelernter Zufall). Darum IMMER kalibrieren (87)
    und die Enthaltung (88) davor schalten."""
    return _Boosting(**{**VORSICHTIG, **einstellungen})


class AuswahlModell:
    """Waehlt die Boosting-Einstellungen bei JEDEM Training neu - nur mit Trainingsdaten:
      Training  |------------- lernen -------------|-- Luecke --|-- pruefen --|
    'pruefen' = die letzten 'anteil' der Zeilen, 'Luecke' = horizont + embargo Zeilen,
    damit sich Lern- und Pruefziele nicht ueberlappen. Danach Neu-Training auf allem.
    Verhaelt sich wie ein scikit-learn-Modell (fit / predict_proba / classes_)."""

    def __init__(self, gitter: dict | None = None, horizont: int = 1, anteil: float = 0.25,
                 basis: dict | None = None):
        self.gitter = gitter or GITTER
        self.horizont = horizont
        self.anteil = anteil
        self.basis = basis or {}
        self.gewaehlt: dict = {}
        self.ergebnisse: list = []

    def fit(self, X: pd.DataFrame, y: pd.Series, sample_weight=None):
        n = len(X)
        pruef = max(50, int(n * self.anteil))
        luecke = 2 * self.horizont
        ende = n - pruef - luecke
        kandidaten = [dict(zip(self.gitter, w)) for w in itertools.product(*self.gitter.values())]
        self.ergebnisse = []
        if ende < 200 or len(kandidaten) == 1 or y.iloc[:ende].nunique() < 2:
            self.gewaehlt = {**self.basis, **kandidaten[0]}
        else:
            for k in kandidaten:
                m = gradient_boosting(**self.basis, **k).fit(X.iloc[:ende], y.iloc[:ende])
                p = m.predict_proba(X.iloc[n - pruef:])[:, list(m.classes_).index(1)]
                self.ergebnisse.append((k, float(log_verlust_je_tag(p, y.iloc[n - pruef:]).mean())))
            self.gewaehlt = {**self.basis, **min(self.ergebnisse, key=lambda t: t[1])[0]}
        self.modell = gradient_boosting(**self.gewaehlt)
        self.modell.fit(X, y, sample_weight=sample_weight)
        self.classes_ = self.modell.classes_
        return self

    def predict_proba(self, X):
        return self.modell.predict_proba(X)


def mit_auswahl(horizont: int = 1, gitter: dict | None = None, **basis):
    """Fabrik fuer walk_forward_prognose: jedes Training mit eigener Einstellungs-Auswahl."""
    return lambda: AuswahlModell(gitter, horizont, basis=basis)


def monotonie(merkmale: list[str], vorgaben: dict[str, int]) -> list[int]:
    """Vorwissen einbauen: +1 = mehr davon darf die Wahrscheinlichkeit nur erhoehen,
    -1 = nur senken, 0 = frei. Beispiel {'makro:inflation_surprise': +1} fuer Gold.
    Weniger Freiheit = weniger Auswendiglernen. Nutzung: gradient_boosting(monotonic_cst=...)"""
    unbekannt = set(vorgaben) - set(merkmale)
    if unbekannt:
        raise ValueError(f"Unbekannte Merkmale: {sorted(unbekannt)}")
    return [int(vorgaben.get(m, 0)) for m in merkmale]


def gewaehlte_einstellungen(prognose) -> pd.DataFrame:
    """Welche Einstellungen hat die Auswahl bei jedem Training genommen? Springen sie wild
    hin und her, ist keine Einstellung wirklich besser - ein Zeichen fuer viel Zufall."""
    zeilen = []
    for _, t in prognose.trainings.iterrows():
        m = t["modell"]
        if isinstance(m, AuswahlModell):
            zeilen.append({"ab": t["ab"], **m.gewaehlt})
    return pd.DataFrame(zeilen)


def merkmals_wichtigkeit(prognose, X: pd.DataFrame, wiederholungen: int = 3) -> pd.Series:
    """Permutations-Wichtigkeit je EINZELNEM Merkmal (Anstieg des Log-Loss beim Mischen).
    Gut zum Verstehen, NICHT fuer Entscheidungen ueber Datenquellen - dafuer ablation.py."""
    from modelle.ablation import permutations_wichtigkeit
    w = permutations_wichtigkeit(prognose, X, {c: c for c in prognose.merkmale}, wiederholungen)
    return w["anstieg"]
