"""
Walk-Forward-Prognose ohne Blick in die Zukunft
===============================================

Das Grundgeruest fuer alle Modelle in diesem Ordner. Es beantwortet:
"Welche Wahrscheinlichkeit haette das Modell an Tag t genannt - mit dem Wissen von damals?"

Ablauf (wie validierung.walk_forward, nur fuer Wahrscheinlichkeiten):
  1. Erstes Training nach 'start' Tagen (Standard 3 Jahre).
  2. Modell sagt die naechsten 'neu_alle' Tage voraus (Standard 1 Quartal).
  3. Neu trainieren mit allem, was bis dahin bekannt ist. Weiter bei 2.

Zwei Fallen, die hier vermieden werden:
  Purging  Das Ziel von Tag j (steigt der Kurs bis j+h?) kennt man erst an Tag j+h.
           Am Trainingstag i duerfen also nur Zeilen j <= i-h ins Training.
  Embargo  Zusaetzlicher Sicherheitsabstand (Standard = h Tage), weil benachbarte Tage
           sich stark aehneln (Ueberlappung der Ziele, Autokorrelation).

Ein "Modell" ist alles mit fit(X, y) und predict_proba(X) wie in scikit-learn.
Uebergeben wird eine FABRIK (Funktion ohne Argumente, die ein frisches Modell baut),
damit jedes Training bei null anfaengt.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
import pandas as pd

ModellFabrik = Callable[[], object]


@dataclass
class Prognose:
    """Ergebnis eines Walk-Forward-Laufs. Alle Serien haben denselben Index (Handelstage)."""
    name: str
    wahrscheinlichkeit: pd.Series        # P(Ziel = 1), NaN vor dem ersten Training
    ziel: pd.Series                      # tatsaechlicher Ausgang (NaN = noch offen)
    horizont: int
    trainings: pd.DataFrame = field(default_factory=pd.DataFrame)
    # trainings: je Neu-Training eine Zeile: ab (erster Prognosetag), bis, train_von, train_bis,
    #            n_train, basisrate, sekunden
    merkmale: list[str] = field(default_factory=list)
    extra: dict = field(default_factory=dict)

    def bewertbar(self) -> pd.DataFrame:
        """Nur Tage mit Prognose UND bekanntem Ausgang."""
        d = pd.DataFrame({"p": self.wahrscheinlichkeit, "y": self.ziel}).dropna()
        return d

    def modell_am(self, tag) -> pd.Series | None:
        """Welches Training war an 'tag' in Kraft? (Zeile aus self.trainings)"""
        if self.trainings.empty:
            return None
        t = self.trainings[self.trainings["ab"] <= pd.Timestamp(tag)]
        return None if t.empty else t.iloc[-1]

    def mit(self, wahrscheinlichkeit: pd.Series, name: str | None = None, **extra) -> "Prognose":
        """Kopie mit anderen Wahrscheinlichkeiten (z. B. nach Kalibrierung)."""
        return Prognose(name or self.name, wahrscheinlichkeit.reindex(self.ziel.index), self.ziel,
                        self.horizont, self.trainings, self.merkmale, {**self.extra, **extra})


def trainings_termine(n: int, start: int, neu_alle: int) -> list[int]:
    return list(range(start, n, neu_alle))


def letzte_trainings_zeile(i: int, horizont: int, embargo: int) -> int:
    """Hoechste Zeile j, deren Ziel am Abend von Tag i-1 sicher bekannt war.
    Ziel von j kennt man an j+horizont. Prognosen fuer Tag i entstehen am Abend von i
    mit Daten bis i, Training aber vorher -> bekannt ist alles mit j+horizont <= i-1."""
    return i - 1 - horizont - embargo


def walk_forward_prognose(X: pd.DataFrame, y: pd.Series, fabrik: ModellFabrik, name: str = "Modell",
                          horizont: int = 5, start: int = 756, neu_alle: int = 63,
                          fenster: int | None = None, embargo: int | None = None,
                          min_train: int = 250, gewichte: Callable[[pd.Index], np.ndarray] | None = None
                          ) -> Prognose:
    """Erzeugt echte Out-of-Sample-Wahrscheinlichkeiten.

    X        Merkmale (Zeilen = Tage). NaN erlaubt; das Modell muss damit umgehen
             (die Fabriken in diesem Ordner tun das).
    y        Ziel 0/1 (NaN = unbekannt), z. B. merkmale.ziel_richtung()
    fenster  None = alles seit Beginn (expanding), sonst nur die letzten 'fenster' Tage
    embargo  Sicherheitsabstand; None = horizont
    gewichte optionale Funktion Index -> Stichprobengewichte (z. B. neuere Tage staerker)
    """
    if not X.index.equals(y.index):
        raise ValueError("X und y brauchen denselben Index")
    embargo = horizont if embargo is None else embargo
    n = len(X)
    p = pd.Series(np.nan, index=X.index, name=name)
    zeilen = []
    termine = trainings_termine(n, start, neu_alle)
    for k, i in enumerate(termine):
        ende = letzte_trainings_zeile(i, horizont, embargo)
        anfang = 0 if fenster is None else max(0, ende + 1 - fenster)
        if ende < anfang:
            continue
        Xt, yt = X.iloc[anfang:ende + 1], y.iloc[anfang:ende + 1]
        ok = yt.notna() & Xt.notna().any(axis=1)
        Xt, yt = Xt[ok], yt[ok].astype(int)
        if len(yt) < min_train or yt.nunique() < 2:
            continue
        t0 = time.perf_counter()
        modell = fabrik()
        if gewichte is not None:
            modell.fit(Xt, yt, sample_weight=gewichte(Xt.index))
        else:
            modell.fit(Xt, yt)
        bis = termine[k + 1] if k + 1 < len(termine) else n
        Xp = X.iloc[i:bis]
        p.iloc[i:bis] = modell.predict_proba(Xp)[:, list(modell.classes_).index(1)]
        zeilen.append({"ab": X.index[i], "bis": X.index[bis - 1], "train_von": Xt.index[0],
                       "train_bis": Xt.index[-1], "n_train": len(yt), "basisrate": float(yt.mean()),
                       "sekunden": time.perf_counter() - t0, "modell": modell})
    return Prognose(name, p, y.astype(float), horizont, pd.DataFrame(zeilen), list(X.columns))


# ===========================================================================
# Einfache Modelle (Vergleichsmassstab). Gradient Boosting: boosting.py (Idee 83)
# ===========================================================================
def basisrate() -> object:
    """Sagt immer die bisherige Haeufigkeit von 'steigt' voraus. Jedes Modell muss DAS schlagen."""
    from sklearn.dummy import DummyClassifier
    return DummyClassifier(strategy="prior")


def logistisch(C: float = 0.05) -> object:
    """Logistische Regression mit starker Regularisierung (kleines C = vorsichtig).
    Fehlende Werte werden durch den Median der TRAININGSdaten ersetzt."""
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler(),
                         LogisticRegression(C=C, max_iter=2000))


# ===========================================================================
# Kennzahlen fuer Wahrscheinlichkeiten
# ===========================================================================
_EPS = 1e-6


def log_verlust_je_tag(p, y) -> np.ndarray:
    p = np.clip(np.asarray(p, float), _EPS, 1 - _EPS)
    y = np.asarray(y, float)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def brier_je_tag(p, y) -> np.ndarray:
    return (np.asarray(p, float) - np.asarray(y, float)) ** 2


def auc(p, y) -> float:
    """Flaeche unter der ROC-Kurve: 0.5 = Zufall, 1 = perfekte Reihenfolge. (Rang-Formel, Bindungen gemittelt)"""
    p, y = np.asarray(p, float), np.asarray(y, float)
    pos, neg = y == 1, y == 0
    n1, n0 = pos.sum(), neg.sum()
    if n1 == 0 or n0 == 0:
        return float("nan")
    raenge = pd.Series(p).rank().values
    return float((raenge[pos].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def guete(p, y) -> dict:
    """Die wichtigsten Kennzahlen. Skill = Verbesserung gegenueber 'immer Basisrate' (0 = keine)."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    m = ~(np.isnan(p) | np.isnan(y))
    p, y = p[m], y[m]
    if len(y) == 0:
        return {"n": 0}
    rate = y.mean()
    ll, ll0 = log_verlust_je_tag(p, y).mean(), log_verlust_je_tag(np.full_like(p, rate), y).mean()
    br, br0 = brier_je_tag(p, y).mean(), brier_je_tag(np.full_like(p, rate), y).mean()
    return {"n": int(len(y)), "basisrate": float(rate), "log_loss": float(ll), "brier": float(br),
            "brier_skill": float(1 - br / br0) if br0 > 0 else float("nan"),
            "logloss_skill": float(1 - ll / ll0) if ll0 > 0 else float("nan"),
            "auc": auc(p, y), "trefferquote": float(((p > 0.5) == (y == 1)).mean())}


def block_indizes(n: int, block: int, durchlaeufe: int, seed: int = 0) -> np.ndarray:
    """Zeilennummern fuer Block-Bootstrap: je Durchlauf n Zeilen aus zufaellig gezogenen,
    zusammenhaengenden Bloecken. Form (durchlaeufe, n)."""
    rng = np.random.default_rng(seed)
    block = max(1, min(block, n))
    anzahl = int(np.ceil(n / block))
    starts = rng.integers(0, n - block + 1, size=(durchlaeufe, anzahl))
    return (starts[:, :, None] + np.arange(block)[None, None, :]).reshape(durchlaeufe, -1)[:, :n]


def block_bootstrap_mittel(werte: np.ndarray, block: int = 20, durchlaeufe: int = 2000,
                           seed: int = 0) -> np.ndarray:
    """Mittelwerte von Block-Bootstrap-Stichproben. Bloecke statt einzelner Tage, weil
    sich ueberlappende Ziele (Horizont > 1) und Marktphasen benachbarte Tage aehnlich machen."""
    x = np.asarray(werte, float)
    x = x[~np.isnan(x)]
    if len(x) == 0:
        return np.array([np.nan])
    return x[block_indizes(len(x), block, durchlaeufe, seed)].mean(axis=1)


def vergleiche(a: Prognose, b: Prognose, mass: str = "log_loss", block: int | None = None,
               durchlaeufe: int = 2000, seed: int = 0) -> dict:
    """Ist a besser als b? Gepaarter Vergleich auf denselben Tagen.
    Rueckgabe: mittlerer Vorteil von a (positiv = a hat kleineren Fehler), 95-%-Intervall,
    Anteil Bootstrap-Ziehungen, in denen a NICHT besser ist (~ einseitiger p-Wert)."""
    d = pd.DataFrame({"pa": a.wahrscheinlichkeit, "pb": b.wahrscheinlichkeit, "y": a.ziel}).dropna()
    f = log_verlust_je_tag if mass == "log_loss" else brier_je_tag
    diff = f(d["pb"], d["y"]) - f(d["pa"], d["y"])
    bs = block_bootstrap_mittel(diff, block or max(20, 2 * a.horizont), durchlaeufe, seed)
    return {"n": int(len(d)), "vorteil": float(diff.mean()) if len(d) else float("nan"),
            "ci_unten": float(np.percentile(bs, 2.5)), "ci_oben": float(np.percentile(bs, 97.5)),
            "p_wert": float((bs <= 0).mean())}


# ===========================================================================
# Von der Wahrscheinlichkeit zur Strategie (Format von validierung.py)
# ===========================================================================
def als_gewichte(signal: pd.Series, ticker: str, short: bool = False) -> pd.DataFrame:
    """signal +1 / -1 / 0 -> Gewichte-Tabelle fuer validierung.simuliere().
    Ohne short wird -1 zu 0 (Cash). Entschieden am Schluss von t, gehandelt am Morgen t+1."""
    s = signal.fillna(0.0).astype(float)
    if not short:
        s = s.clip(lower=0)
    return s.to_frame(ticker)
