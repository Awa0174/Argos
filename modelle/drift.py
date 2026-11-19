"""
89  Feature Drift Monitor - sehen die Daten heute noch aus wie beim Training?
=========================================================================

Ein Modell kennt nur die Welt seiner Trainingsdaten. Liegen die heutigen Merkmale
weit ausserhalb (neue Zinswelt, nie gesehene Volatilitaet, kaputte Datenquelle),
ist seine Wahrscheinlichkeit geraten - egal wie selbstsicher sie aussieht.

Masse je Merkmal (Referenz = Trainingsdaten des Modells, aktuell = letzte 'fenster' Tage):
  PSI         Population Stability Index. Faustregel: < 0.10 stabil, 0.10-0.25 beobachten,
              > 0.25 deutliche Verschiebung. Hier MIT Stichproben-Korrektur: bei 126 Tagen und
              10 Klassen haette selbst unveraenderte Verteilung im Mittel PSI ~ 0.07.
  KS          Kolmogorov-Smirnov: groesster Abstand der Verteilungsfunktionen (0 bis 1)
  ausserhalb  Anteil aktueller Werte ausserhalb des Trainings-Bereichs (0,5 %- bis 99,5 %-Quantil)
  fehlend     Anteil fehlender Werte vorher/nachher (kaputte Datenquelle!)

Dazu fuer das ganze Modell:
  ood_anteil()        je Tag: Anteil Merkmale ausserhalb des Trainings-Bereichs
  adversarial_auc()   kann ein Modell "Training" von "heute" unterscheiden? 0.5 = nein (gut)
  psi_normalbereich() wie stark schwankt der PSI eines Merkmals schon ohne echte Drift?
  drift_ueberwachung() taegliche Ampel passend zum jeweils gueltigen Walk-Forward-Modell,
                       Merkmale gemessen an IHREM Normalbereich; Sperr-Serie fuer die Enthaltung (88)
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from modelle.prognose import Prognose, auc

GRENZEN = {"psi_beobachten": 0.10, "psi_abschalten": 0.25,
           "ood_beobachten": 0.05, "ood_abschalten": 0.15, "ood_tag": 0.34}


def _grenzen(werte: np.ndarray, klassen: int) -> np.ndarray:
    g = np.unique(np.quantile(werte, np.linspace(0, 1, klassen + 1)[1:-1]))
    return g


class _PsiReferenz:
    """Klassengrenzen und Anteile der Referenz einmal berechnen, dann viele Fenster schnell vergleichen."""

    def __init__(self, ref, klassen: int = 10):
        ref = np.asarray(ref, float)
        self.n = len(ref)
        ok = ref[~np.isnan(ref)]
        self.gueltig = len(ok) >= 10
        if not self.gueltig:
            return
        self.grenzen = _grenzen(ok, klassen)
        self.zr = self._zaehlen(ref)

    def _zaehlen(self, x):
        x_ok = x[~np.isnan(x)]
        z = np.bincount(np.searchsorted(self.grenzen, x_ok, side="right"),
                        minlength=len(self.grenzen) + 1).astype(float)
        return np.append(z, len(x) - len(x_ok))             # NaN-Klasse

    def psi(self, akt, korrigiert: bool = True) -> float:
        akt = np.asarray(akt, float)
        if not self.gueltig or len(akt) == 0:
            return float("nan")
        za = self._zaehlen(akt)
        eps = 0.5                                             # Glaettung gegen leere Klassen
        pr = (self.zr + eps) / (self.zr.sum() + eps * len(self.zr))
        pa = (za + eps) / (za.sum() + eps * len(za))
        wert = float(((pa - pr) * np.log(pa / pr)).sum())
        if korrigiert:
            k = int(((self.zr + za) > 0).sum())
            wert -= (k - 1) * (1 / self.n + 1 / len(akt))
        return max(0.0, wert)


def psi(ref, akt, klassen: int = 10, korrigiert: bool = True) -> float:
    """Population Stability Index mit Klassen aus den Quantilen der Referenz.
    Fehlende Werte bilden eine eigene Klasse (ploetzlich viele NaN = Drift).
    korrigiert: zieht den Erwartungswert bei unveraenderter Verteilung ab (~ (k-1)(1/n1+1/n2))."""
    return _PsiReferenz(ref, klassen).psi(akt, korrigiert)


def ks(ref, akt, verkleinerung: float = 1.0) -> tuple[float, float]:
    """Kolmogorov-Smirnov-Abstand D und asymptotischer p-Wert.
    verkleinerung > 1 teilt die Stichproben (Autokorrelation: benachbarte Tage sind kaum
    unabhaengig, ohne Korrektur waere der p-Wert viel zu klein)."""
    a = np.sort(np.asarray(ref, float)[~np.isnan(np.asarray(ref, float))])
    b = np.sort(np.asarray(akt, float)[~np.isnan(np.asarray(akt, float))])
    if len(a) == 0 or len(b) == 0:
        return float("nan"), float("nan")
    alle = np.concatenate([a, b])
    d = float(np.max(np.abs(np.searchsorted(a, alle, side="right") / len(a)
                            - np.searchsorted(b, alle, side="right") / len(b))))
    ne = len(a) * len(b) / (len(a) + len(b)) / max(1.0, verkleinerung)
    lam = (math.sqrt(ne) + 0.12 + 0.11 / math.sqrt(ne)) * d
    p = 2 * sum((-1) ** (k - 1) * math.exp(-2 * k * k * lam * lam) for k in range(1, 101))
    return d, float(min(1.0, max(0.0, p)))


def bereich(X_ref: pd.DataFrame, unten: float = 0.005, oben: float = 0.995) -> pd.DataFrame:
    return X_ref.quantile([unten, oben])


def ood_anteil(X_ref: pd.DataFrame, X: pd.DataFrame, unten: float = 0.005, oben: float = 0.995) -> pd.Series:
    """Je Zeile von X: Anteil der Merkmale ausserhalb des Trainings-Bereichs.
    Bei unveraenderter Verteilung erwartet man ~1 %. NaN-Merkmale zaehlen nicht mit."""
    b = bereich(X_ref, unten, oben)
    draussen = (X.lt(b.iloc[0], axis=1) | X.gt(b.iloc[1], axis=1)).astype(float)
    gueltig = X.notna()
    return (draussen * gueltig).sum(axis=1) / gueltig.sum(axis=1).replace(0, np.nan)


def _status(psi_wert: float, ood: float) -> str:
    if (not np.isnan(psi_wert) and psi_wert > GRENZEN["psi_abschalten"]) or ood > GRENZEN["ood_abschalten"]:
        return "abschalten"
    if (not np.isnan(psi_wert) and psi_wert > GRENZEN["psi_beobachten"]) or ood > GRENZEN["ood_beobachten"]:
        return "beobachten"
    return "ok"


def drift_tabelle(X_ref: pd.DataFrame, X_akt: pd.DataFrame, klassen: int = 10,
                  autokorrelation: float = 5.0) -> pd.DataFrame:
    """Je Merkmal alle Masse und eine Ampel. Sortiert: staerkste Verschiebung oben."""
    b = bereich(X_ref)
    zeilen = []
    for c in X_ref.columns:
        r, a = X_ref[c].values, X_akt[c].values
        d, p = ks(r, a, autokorrelation)
        a_ok = a[~np.isnan(a)]
        aus = float(((a_ok < b.loc[0.005, c]) | (a_ok > b.loc[0.995, c])).mean()) if len(a_ok) else float("nan")
        w = psi(r, a, klassen)
        zeilen.append({"merkmal": c, "psi": w, "ks": d, "ks_p": p, "ausserhalb": aus,
                       "fehlend_vorher": float(np.isnan(r).mean()), "fehlend_jetzt": float(np.isnan(a).mean()),
                       "mittel_vorher": float(np.nanmean(r)) if np.isfinite(r).any() else np.nan,
                       "mittel_jetzt": float(np.nanmean(a)) if np.isfinite(a).any() else np.nan,
                       "status": _status(w, 0 if np.isnan(aus) else aus)})
    t = pd.DataFrame(zeilen).set_index("merkmal")
    t.loc[(t["fehlend_jetzt"] - t["fehlend_vorher"]) > 0.2, "status"] = "abschalten"   # Quelle kaputt?
    return t.sort_values("psi", ascending=False)


def adversarial_auc(X_ref: pd.DataFrame, X_akt: pd.DataFrame, folds: int = 5, seed: int = 0) -> float:
    """Ein kleines Modell soll erraten, ob eine Zeile aus dem Training oder von heute stammt.
    AUC ~0.5: nicht unterscheidbar (gut). > 0.75: die Welt sieht deutlich anders aus.
    Kreuzvalidiert, damit das Ergebnis nicht durch Auswendiglernen entsteht."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    X = pd.concat([X_ref, X_akt]).reset_index(drop=True)
    y = np.r_[np.zeros(len(X_ref)), np.ones(len(X_akt))]
    rng = np.random.default_rng(seed)
    teil = rng.permutation(len(X)) % folds
    p = np.zeros(len(X))
    for k in range(folds):
        m = HistGradientBoostingClassifier(max_depth=3, max_iter=100, learning_rate=0.1,
                                           class_weight="balanced", random_state=seed)
        m.fit(X[teil != k], y[teil != k])
        p[teil == k] = m.predict_proba(X[teil == k])[:, 1]
    return auc(p, y)


def psi_normalbereich(ref: pd.DataFrame, fenster: int = 126, stichproben: int = 40,
                      klassen: int = 10) -> pd.DataFrame:
    """Wie gross wird der PSI eines Merkmals schon INNERHALB der Trainingszeit, wenn man ein
    'fenster'-Tage-Stueck mit dem Ganzen vergleicht? Traege Merkmale (z. B. 250-Tage-z-Wert)
    schwanken stark, ohne dass sich die Welt aendert. Rueckgabe: je Merkmal das 95-%- und
    99-%-Quantil dieser 'normalen' PSI-Werte (Zeilen q95, q99)."""
    n = len(ref)
    if n < fenster + 20:
        return pd.DataFrame(np.nan, index=["q95", "q99"], columns=ref.columns)
    starts = np.unique(np.linspace(0, n - fenster, min(stichproben, n - fenster + 1)).astype(int))
    aus = {}
    for c in ref.columns:
        x = ref[c].values
        # Fenster jeweils gegen den REST vergleichen (nicht gegen sich selbst, das waere zu milde)
        werte = np.array([_PsiReferenz(np.r_[x[:st], x[st + fenster:]], klassen).psi(x[st:st + fenster])
                          for st in starts])
        aus[c] = [np.nanquantile(werte, 0.95), np.nanquantile(werte, 0.99)] if np.isfinite(werte).any() \
            else [np.nan, np.nan]
    return pd.DataFrame(aus, index=["q95", "q99"])


def drift_ueberwachung(prognose: Prognose, X: pd.DataFrame, fenster: int = 126, schritt: int = 5,
                       wichtigkeit: dict[str, float] | None = None, klassen: int = 10,
                       anteil_grenze: float = 0.5) -> pd.DataFrame:
    """Taegliche Drift-Ampel. Referenz ist immer der Trainingszeitraum des Modells, das an
    diesem Tag in Kraft ist (aus prognose.trainings).

    Je Merkmal wird der aktuelle PSI (letzte 'fenster' Tage gegen das Training) mit seinem
    eigenen Normalbereich verglichen (psi_normalbereich): Ueber dem 99-%-Wert = auffaellig.
    Feste Grenzen wie 0.25 schlagen bei traegen Merkmalen sonst dauernd Alarm.
      abschalten  gewichteter Anteil auffaelliger Merkmale >= anteil_grenze (Standard: die Haelfte)
                  ODER im Mittel des Fensters > 15 % der Merkmale ausserhalb des Trainingsbereichs
      beobachten  halb so grosser Anteil ueber dem 99-%-Wert, oder anteil_grenze ueber dem
                  95-%-Wert, oder > 5 % ausserhalb
    Gemessen auf kuenstlichen Daten ohne Drift (12 Merkmale, 4 Laeufe): 0 % 'abschalten', < 1 % 'beobachten'.
      sperre      abschalten, oder HEUTE mehr als ein Drittel der Merkmale ausserhalb (Ausnahmetag)

    Spalten: psi (gewichteter Mittelwert), anteil_95, anteil_99, merkmal_max (staerkste
    Verschiebung relativ zum Normalbereich), ood_heute, ood_fenster, status, sperre."""
    spalten = prognose.merkmale or list(X.columns)
    X = X[spalten]
    w = pd.Series(wichtigkeit or {c: 1.0 for c in spalten}).reindex(spalten).fillna(0.0).clip(lower=0)
    w = w / w.sum() if w.sum() > 0 else pd.Series(1.0 / len(spalten), index=spalten)
    num = ["psi", "anteil_95", "anteil_99", "ood_heute", "ood_fenster"]
    aus = pd.DataFrame(np.nan, index=X.index, columns=num)
    aus["merkmal_max"] = ""
    for _, t in prognose.trainings.iterrows():
        ref = X.loc[t["train_von"]:t["train_bis"]]
        abschnitt = X.loc[t["ab"]:t["bis"]]
        if abschnitt.empty or len(ref) < 50:
            continue
        normal = psi_normalbereich(ref, fenster, klassen=klassen)
        refs = {c: _PsiReferenz(ref[c].values, klassen) for c in spalten}
        ood = ood_anteil(ref, X.loc[:t["bis"]].iloc[-(len(abschnitt) + fenster):])
        aus.loc[abschnitt.index, "ood_heute"] = ood.reindex(abschnitt.index).values
        aus.loc[abschnitt.index, "ood_fenster"] = ood.rolling(fenster, min_periods=20).mean().reindex(
            abschnitt.index).values
        for k in range(0, len(abschnitt), schritt):
            tag = abschnitt.index[k]
            akt = X.loc[:tag].iloc[-fenster:]
            werte = pd.Series({c: refs[c].psi(akt[c].values) for c in spalten})
            relativ = werte / normal.loc["q99"].replace(0, np.nan)
            aus.loc[tag, "psi"] = float((werte.fillna(0) * w).sum())
            aus.loc[tag, "anteil_95"] = float((w * (werte > normal.loc["q95"])).sum())
            aus.loc[tag, "anteil_99"] = float((w * (werte > normal.loc["q99"])).sum())
            aus.loc[tag, "merkmal_max"] = relativ.idxmax() if relativ.notna().any() else ""
    if schritt > 1:
        for c in ("psi", "anteil_95", "anteil_99"):
            aus[c] = aus[c].ffill(limit=schritt - 1)
        aus["merkmal_max"] = aus["merkmal_max"].replace("", np.nan).ffill(limit=schritt - 1).fillna("")
    status = []
    for a95, a99, ood_f, ood_h in zip(aus["anteil_95"], aus["anteil_99"], aus["ood_fenster"], aus["ood_heute"]):
        if np.isnan(a99) and np.isnan(ood_f):
            status.append("")
            continue
        ood_f = 0.0 if np.isnan(ood_f) else ood_f
        if (not np.isnan(a99) and a99 >= anteil_grenze) or ood_f > GRENZEN["ood_abschalten"]:
            s = "abschalten"
        elif ((not np.isnan(a99) and a99 >= anteil_grenze / 2) or (not np.isnan(a95) and a95 >= anteil_grenze)
              or ood_f > GRENZEN["ood_beobachten"]):
            s = "beobachten"
        else:
            s = "ok"
        if s == "ok" and not np.isnan(ood_h) and ood_h > GRENZEN["ood_tag"]:
            s = "beobachten"
        status.append(s)
    aus["status"] = status
    aus["sperre"] = (aus["status"] == "abschalten") | (aus["ood_heute"] > GRENZEN["ood_tag"])
    return aus


def zusammenfassung(ueberwachung: pd.DataFrame) -> str:
    u = ueberwachung[ueberwachung["status"] != ""]
    if u.empty:
        return "Keine Drift-Daten (Modell noch nicht trainiert)."
    z = u["status"].value_counts(normalize=True)
    letzte = u.iloc[-1]
    return (f"Drift-Ampel: ok {z.get('ok', 0):.0%}, beobachten {z.get('beobachten', 0):.0%}, "
            f"abschalten {z.get('abschalten', 0):.0%} der Tage. Heute: {letzte['status'].upper()} "
            f"({letzte['anteil_99']:.0%} der Merkmale ueber ihrem normalen PSI, "
            f"staerkste Verschiebung: {letzte['merkmal_max']}, "
            f"ausserhalb heute {letzte['ood_heute']:.0%})")
