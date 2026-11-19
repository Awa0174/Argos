"""
87  Probability Calibration Engine
=================================

Frage: Wenn das Modell "70 %" sagt - tritt das Ereignis dann auch in etwa 70 von
100 Faellen ein? Wenn nicht, ist die Zahl wertlos fuer Positionsgroessen und fuer
die Enthaltung (Idee 88).

Werkzeuge:
  zuverlaessigkeit()     Tabelle "gesagt vs. eingetreten" je Wahrscheinlichkeits-Klasse,
                         mit 95-%-Intervall (Wilson). Grundlage fuer ein Reliability-Diagramm.
  brier_zerlegung()      Brier = Zuverlaessigkeit - Aufloesung + Unsicherheit (Murphy 1973)
  ece()                  mittlere Abweichung zwischen gesagt und eingetreten
  spiegelhalter_test()   Test: "Die Wahrscheinlichkeiten sind korrekt" (z-Wert, p-Wert)
  PlattKalibrierer, IsotonischKalibrierer, BetaKalibrierer
                         reparieren systematisch falsche Wahrscheinlichkeiten
  kalibriere_walk_forward()  die Reparatur selbst ohne Blick in die Zukunft lernen
  aus_gedaechtnis()      Vorhersagen aus vorhersagen.py (Idee 18) pruefen

Wichtig bei Horizont > 1: Die Ziele benachbarter Tage ueberlappen (wer heute "in 5 Tagen
hoeher" sagt, sagt morgen fast dasselbe). Dann gibt es effektiv nur etwa n / horizont
unabhaengige Beobachtungen. Alle Intervalle und Tests hier nehmen dafuer 'ueberlappung'
entgegen und rechnen mit der kleineren effektiven Anzahl.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from statistics import NormalDist

import numpy as np
import pandas as pd

from modelle.prognose import Prognose, letzte_trainings_zeile

_N = NormalDist()
_EPS = 1e-6


def _sauber(p, y) -> tuple[np.ndarray, np.ndarray]:
    p, y = np.asarray(p, float), np.asarray(y, float)
    m = ~(np.isnan(p) | np.isnan(y))
    return np.clip(p[m], 0, 1), y[m]


def wilson(treffer: float, n: float, z: float = 1.96) -> tuple[float, float]:
    """95-%-Intervall fuer eine Trefferquote (Wilson; besser als +-1,96*sqrt(p(1-p)/n) bei kleinem n).
    n darf eine 'effektive' Kommazahl sein."""
    if n <= 0:
        return 0.0, 1.0
    q = treffer / n
    nenner = 1 + z * z / n
    mitte = (q + z * z / (2 * n)) / nenner
    breite = z * math.sqrt(q * (1 - q) / n + z * z / (4 * n * n)) / nenner
    return max(0.0, mitte - breite), min(1.0, mitte + breite)


def _klassen(p: np.ndarray, klassen: int, art: str) -> np.ndarray:
    if art == "gleich":
        grenzen = np.linspace(0, 1, klassen + 1)
    else:                                    # "quantil": gleich viele Faelle je Klasse
        grenzen = np.unique(np.quantile(p, np.linspace(0, 1, klassen + 1)))
        if len(grenzen) < 2:
            grenzen = np.array([0.0, 1.0])
    grenzen[0], grenzen[-1] = -np.inf, np.inf
    return np.clip(np.searchsorted(grenzen, p, side="right") - 1, 0, len(grenzen) - 2)


def zuverlaessigkeit(p, y, klassen: int = 10, art: str = "quantil", ueberlappung: int = 1) -> pd.DataFrame:
    """Je Klasse: mittlere vorhergesagte Wahrscheinlichkeit, tatsaechliche Haeufigkeit,
    Anzahl, 95-%-Intervall der Haeufigkeit. 'passt' = gesagter Wert liegt im Intervall."""
    p, y = _sauber(p, y)
    if len(p) == 0:
        return pd.DataFrame(columns=["von", "bis", "gesagt", "eingetreten", "n", "ci_unten", "ci_oben", "passt"])
    k = _klassen(p, klassen, art)
    zeilen = []
    for j in np.unique(k):
        m = k == j
        n = int(m.sum())
        n_eff = n / max(1, ueberlappung)
        rate = y[m].mean()
        lo, hi = wilson(rate * n_eff, n_eff)
        gesagt = p[m].mean()
        zeilen.append({"von": p[m].min(), "bis": p[m].max(), "gesagt": gesagt, "eingetreten": rate,
                       "n": n, "ci_unten": lo, "ci_oben": hi, "passt": lo <= gesagt <= hi})
    return pd.DataFrame(zeilen)


def ece(p, y, klassen: int = 10, art: str = "quantil") -> float:
    """Expected Calibration Error: gewichtete mittlere |gesagt - eingetreten|. 0 = perfekt."""
    t = zuverlaessigkeit(p, y, klassen, art)
    if t.empty:
        return float("nan")
    return float((t["n"] * (t["gesagt"] - t["eingetreten"]).abs()).sum() / t["n"].sum())


def brier_zerlegung(p, y, klassen: int = 10, art: str = "quantil") -> dict:
    """Murphy-Zerlegung:  Brier ~ Zuverlaessigkeit - Aufloesung + Unsicherheit
      Zuverlaessigkeit  (klein = gut) wie weit gesagt und eingetreten auseinanderliegen
      Aufloesung        (gross = gut) wie stark die Prognosen gute von schlechten Tagen trennen
      Unsicherheit      liegt an den Daten, nicht am Modell (Basisrate * (1 - Basisrate))
    Ein Modell, das immer die Basisrate sagt, ist perfekt zuverlaessig, hat aber Aufloesung 0."""
    p, y = _sauber(p, y)
    if len(p) == 0:
        return {}
    t = zuverlaessigkeit(p, y, klassen, art)
    rate = y.mean()
    w = t["n"] / t["n"].sum()
    rel = float((w * (t["gesagt"] - t["eingetreten"]) ** 2).sum())
    res = float((w * (t["eingetreten"] - rate) ** 2).sum())
    unc = float(rate * (1 - rate))
    return {"brier": float(((p - y) ** 2).mean()), "zuverlaessigkeit": rel, "aufloesung": res,
            "unsicherheit": unc, "brier_skill": (res - rel) / unc if unc > 0 else float("nan")}


def spiegelhalter_test(p, y, ueberlappung: int = 1) -> dict:
    """Spiegelhalter-z-Test (1986). Nullhypothese: die Wahrscheinlichkeiten stimmen.
    Grosses |z| / kleiner p-Wert -> systematisch falsch kalibriert.
    Bei Ueberlappung wird z durch sqrt(ueberlappung) geteilt (weniger unabhaengige Faelle)."""
    p, y = _sauber(p, y)
    p = np.clip(p, _EPS, 1 - _EPS)
    zaehler = ((y - p) * (1 - 2 * p)).sum()
    nenner = math.sqrt(((1 - 2 * p) ** 2 * p * (1 - p)).sum())
    if nenner == 0:
        return {"z": float("nan"), "p_wert": float("nan")}
    z = zaehler / nenner / math.sqrt(max(1, ueberlappung))
    return {"z": float(z), "p_wert": float(2 * (1 - _N.cdf(abs(z))))}


def ueberheblichkeit(p, y) -> float:
    """Steigung der logistischen Rekalibrierung (Cox 1958):
       ~1  passt     <1  zu selbstsicher (Prognosen zu weit von 50 % weg)     >1  zu zaghaft
    Fuer Trading-Modelle ist < 1 der Normalfall."""
    a, b = _platt_parameter(*_sauber(p, y))
    return float(b)


# ===========================================================================
# Kalibrierer
# ===========================================================================
def _logit(p):
    p = np.clip(np.asarray(p, float), _EPS, 1 - _EPS)
    return np.log(p / (1 - p))


def _sigmoid(x):
    return 0.5 * (1 + np.tanh(0.5 * np.asarray(x, float)))     # wie 1/(1+e^-x), ohne Ueberlauf


def _logistisch_anpassen(X: np.ndarray, y: np.ndarray, ziel: np.ndarray, l2: float = 1e-3,
                         schritte: int = 100) -> np.ndarray:
    """Logistische Regression per gedaempftem Newton-Verfahren (ohne scikit-learn).
    Die kleine L2-Strafe zieht die Parameter Richtung 'ziel' (= nichts aendern).
    Gedaempft: ist ein Schritt zu gross (Verlust steigt), wird er halbiert - noetig bei
    sehr selbstsicheren Prognosen, wo das reine Newton-Verfahren ueberschiesst."""
    n = len(y)
    pen = l2 * max(n, 1)

    def verlust(w):
        z = X @ w
        return float(np.sum(np.logaddexp(0, z) - y * z) + 0.5 * pen * np.sum((w - ziel) ** 2))

    w = ziel.astype(float).copy()
    alt = verlust(w)
    for _ in range(schritte):
        q = _sigmoid(X @ w)
        grad = X.T @ (q - y) + pen * (w - ziel)
        H = (X * (q * (1 - q))[:, None]).T @ X + pen * np.eye(len(w))
        schritt = np.linalg.solve(H, grad)
        t = 1.0
        while t > 1e-6:
            neu_w = w - t * schritt
            neu = verlust(neu_w)
            if neu <= alt:
                break
            t /= 2
        else:
            break
        w, fertig = neu_w, abs(alt - neu) < 1e-12 * max(1.0, abs(alt))
        alt = neu
        if fertig or np.abs(t * schritt).max() < 1e-10:
            break
    return w


def _platt_parameter(p, y, l2: float = 1e-3) -> tuple[float, float]:
    """y ~ sigmoid(a + b * logit(p))."""
    x = _logit(p)
    w = _logistisch_anpassen(np.column_stack([np.ones_like(x), x]), np.asarray(y, float),
                             np.array([0.0, 1.0]), l2)
    return float(w[0]), float(w[1])


class PlattKalibrierer:
    """Zwei Parameter: verschiebt und staucht/streckt die Prognosen auf der Logit-Skala.
    Robust auch bei wenigen Daten. Standardwahl."""
    name = "platt"

    def fit(self, p, y):
        self.a, self.b = _platt_parameter(*_sauber(p, y))
        return self

    def transform(self, p):
        return _sigmoid(self.a + self.b * _logit(p))


class BetaKalibrierer:
    """Beta-Kalibrierung (Kull et al. 2017): drei Parameter, kann auch unsymmetrische
    Fehler korrigieren (z. B. nur hohe Wahrscheinlichkeiten zu optimistisch)."""
    name = "beta"

    def fit(self, p, y, l2: float = 1e-3):
        p, y = _sauber(p, y)
        p = np.clip(p, _EPS, 1 - _EPS)
        X = np.column_stack([np.ones_like(p), np.log(p), -np.log(1 - p)])
        w = _logistisch_anpassen(X, y, np.array([0.0, 1.0, 1.0]), l2)
        self.w = w
        return self

    def transform(self, p):
        p = np.clip(np.asarray(p, float), _EPS, 1 - _EPS)
        return _sigmoid(self.w[0] + self.w[1] * np.log(p) - self.w[2] * np.log(1 - p))


class IsotonischKalibrierer:
    """Isotonische Regression: beliebige, aber monoton steigende Korrektur ('hoeher gesagt
    -> nie seltener eingetreten'). Flexibel, braucht aber viele Daten (Faustregel > 1000).
    'schrumpfen' mischt mit Platt, damit kleine Stichproben keine Treppen-Artefakte erzeugen."""
    name = "isotonisch"

    def __init__(self, schrumpfen: float = 0.0):
        self.schrumpfen = schrumpfen

    def fit(self, p, y):
        p, y = _sauber(p, y)
        reihenfolge = np.argsort(p, kind="mergesort")
        xs, ys = p[reihenfolge], y[reihenfolge]
        # Pool-Adjacent-Violators: Bloecke zusammenlegen, bis die Folge monoton ist
        werte, gewichte, laengen = [], [], []
        for v in ys:
            werte.append(v)
            gewichte.append(1.0)
            laengen.append(1)
            while len(werte) > 1 and werte[-2] > werte[-1]:
                w = gewichte[-2] + gewichte[-1]
                v2 = (werte[-2] * gewichte[-2] + werte[-1] * gewichte[-1]) / w
                l2 = laengen[-2] + laengen[-1]
                werte[-2:], gewichte[-2:], laengen[-2:] = [v2], [w], [l2]
        angepasst = np.repeat(werte, laengen)
        # Bei gleichen x den Mittelwert nehmen, dann Stuetzstellen fuer Interpolation
        df = pd.DataFrame({"x": xs, "f": angepasst}).groupby("x")["f"].mean()
        self.x, self.f = df.index.values, np.clip(df.values, _EPS, 1 - _EPS)
        self.platt = PlattKalibrierer().fit(p, y) if self.schrumpfen > 0 else None
        return self

    def transform(self, p):
        p = np.asarray(p, float)
        out = np.interp(p, self.x, self.f)          # ausserhalb: Randwert halten
        if self.platt is not None:
            out = (1 - self.schrumpfen) * out + self.schrumpfen * self.platt.transform(p)
        return out


KALIBRIERER = {"platt": PlattKalibrierer, "beta": BetaKalibrierer,
               "isotonisch": lambda: IsotonischKalibrierer(schrumpfen=0.3)}


def kalibriere_walk_forward(prognose: Prognose, methode: str = "platt", min_historie: int = 500,
                            neu_alle: int = 63, fenster: int | None = None) -> Prognose:
    """Lernt die Korrektur NUR aus frueheren Out-of-Sample-Prognosen, deren Ausgang
    damals schon bekannt war (Purging wie in prognose.py). Vor 'min_historie' solchen Tagen
    bleibt die Prognose unveraendert (lieber unkalibriert als auf 50 Faellen kalibriert).
    Rueckgabe: neue Prognose; extra['kalibrierer'] = Liste (ab, Kalibrierer)."""
    p, y, h = prognose.wahrscheinlichkeit, prognose.ziel, prognose.horizont
    neu = p.copy()
    gueltig = np.flatnonzero(p.notna().values)
    if len(gueltig) == 0:
        return prognose.mit(neu, f"{prognose.name} ({methode})")
    erster = gueltig[0]
    liste = []
    for i in range(erster, len(p), neu_alle):
        ende = letzte_trainings_zeile(i, h, embargo=0)
        anfang = erster if fenster is None else max(erster, ende + 1 - fenster)
        hist = pd.DataFrame({"p": p.iloc[anfang:ende + 1], "y": y.iloc[anfang:ende + 1]}).dropna()
        if len(hist) < min_historie or hist["y"].nunique() < 2:
            continue
        k = KALIBRIERER[methode]().fit(hist["p"].values, hist["y"].values)
        teil = p.iloc[i:i + neu_alle]
        m = teil.notna().values
        werte = teil.values.copy()
        werte[m] = k.transform(werte[m])
        neu.iloc[i:i + neu_alle] = werte
        liste.append((p.index[i], k))
    return prognose.mit(neu, f"{prognose.name} ({methode})", kalibrierer=liste)


# ===========================================================================
# Bericht
# ===========================================================================
@dataclass
class KalibrierungsBericht:
    n: int
    ece: float
    spiegelhalter_z: float
    spiegelhalter_p: float
    steigung: float
    zerlegung: dict
    tabelle: pd.DataFrame

    @property
    def urteil(self) -> str:
        if self.n < 200:
            return f"zu wenig Daten ({self.n} Faelle) fuer ein Urteil"
        teile = []
        if self.spiegelhalter_p < 0.05:
            teile.append("systematisch falsch kalibriert (Spiegelhalter p < 5 %)")
        if self.steigung < 0.8:
            teile.append(f"zu selbstsicher (Steigung {self.steigung:.2f} < 0.8)")
        elif self.steigung > 1.25:
            teile.append(f"zu zaghaft (Steigung {self.steigung:.2f} > 1.25)")
        if not teile:
            teile.append("kein Hinweis auf Fehlkalibrierung")
        if self.zerlegung.get("aufloesung", 0) < 1e-4:
            teile.append("aber kaum Aufloesung: Prognosen trennen gute und schlechte Tage nicht")
        return "; ".join(teile)

    def text(self) -> str:
        t = self.tabelle[["gesagt", "eingetreten", "ci_unten", "ci_oben", "n", "passt"]].copy()
        for c in ("gesagt", "eingetreten", "ci_unten", "ci_oben"):
            t[c] = t[c].map(lambda v: f"{v:6.1%}")
        z = self.zerlegung
        return (f"Faelle: {self.n}   ECE: {self.ece:.3f}   Spiegelhalter z={self.spiegelhalter_z:.2f} "
                f"(p={self.spiegelhalter_p:.3f})   Steigung: {self.steigung:.2f}\n"
                f"Brier {z.get('brier', float('nan')):.4f} = Zuverl. {z.get('zuverlaessigkeit', 0):.4f}"
                f" - Aufloesung {z.get('aufloesung', 0):.4f} + Unsicherheit {z.get('unsicherheit', 0):.4f}\n"
                f"{t.to_string(index=False)}\nUrteil: {self.urteil}")


def bericht(p, y, klassen: int = 10, ueberlappung: int = 1) -> KalibrierungsBericht:
    ps, ys = _sauber(p, y)
    if len(ps) < 2 or len(np.unique(ys)) < 2:
        return KalibrierungsBericht(len(ps), float("nan"), float("nan"), float("nan"), float("nan"), {},
                                    zuverlaessigkeit(ps, ys, klassen, ueberlappung=ueberlappung))
    s = spiegelhalter_test(ps, ys, ueberlappung)
    return KalibrierungsBericht(len(ps), ece(ps, ys, klassen), s["z"], s["p_wert"], ueberheblichkeit(ps, ys),
                                brier_zerlegung(ps, ys, klassen),
                                zuverlaessigkeit(ps, ys, klassen, ueberlappung=ueberlappung))


def bericht_prognose(prognose: Prognose, klassen: int = 10) -> KalibrierungsBericht:
    d = prognose.bewertbar()
    return bericht(d["p"], d["y"], klassen, ueberlappung=prognose.horizont)


def aus_gedaechtnis(gedaechtnis, strategie: str | None = None) -> pd.DataFrame:
    """Vorhersagen aus vorhersagen.py (Idee 18) fuer die Kalibrierung aufbereiten.
    Dort ist 'wahrscheinlichkeit' die Sicherheit fuer die genannte Richtung, 'treffer' 1/0.
    Rueckgabe: DataFrame mit p (Sicherheit) und y (Treffer) -> bericht(df.p, df.y)."""
    v = gedaechtnis.alle().merge(gedaechtnis.ausgaenge(), on="id")
    if strategie:
        v = v[v["strategie"] == strategie]
    v = v[v["wahrscheinlichkeit"] != ""]
    return pd.DataFrame({"p": v["wahrscheinlichkeit"].astype(float).values,
                         "y": v["treffer"].astype(float).values,
                         "strategie": v["strategie"].values}, index=pd.to_datetime(v["basis_datum"]).values)
