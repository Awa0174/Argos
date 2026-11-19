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
  drift_ueberwachung() taegliche Ampel passend zum jeweils gueltigen Walk-Forward-Modell,
                       liefert die Sperr-Serie fuer die Enthaltung (Idee 88)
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


def psi(ref, akt, klassen: int = 10, korrigiert: bool = True) -> float:
    """Population Stability Index mit Klassen aus den Quantilen der Referenz.
    Fehlende Werte bilden eine eigene Klasse (ploetzlich viele NaN = Drift).
    korrigiert: zieht den Erwartungswert bei unveraenderter Verteilung ab (~ (k-1)(1/n1+1/n2))."""
    ref, akt = np.asarray(ref, float), np.asarray(akt, float)
    r_ok, a_ok = ref[~np.isnan(ref)], akt[~np.isnan(akt)]
    if len(r_ok) < 10 or len(akt) == 0:
        return float("nan")
    g = _grenzen(r_ok, klassen)
    def anteile(x, x_ok):
        z = np.bincount(np.searchsorted(g, x_ok, side="right"), minlength=len(g) + 1).astype(float)
        z = np.append(z, len(x) - len(x_ok))                  # NaN-Klasse
        return z
    zr, za = anteile(ref, r_ok), anteile(akt, a_ok)
    eps = 0.5                                                 # Glaettung gegen leere Klassen
    pr = (zr + eps) / (zr.sum() + eps * len(zr))
    pa = (za + eps) / (za.sum() + eps * len(za))
    wert = float(((pa - pr) * np.log(pa / pr)).sum())
    if korrigiert:
        k = int(((zr + za) > 0).sum())
        wert -= (k - 1) * (1 / len(ref) + 1 / len(akt))
    return max(0.0, wert)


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


def drift_ueberwachung(prognose: Prognose, X: pd.DataFrame, fenster: int = 126, schritt: int = 5,
                       wichtigkeit: dict[str, float] | None = None, klassen: int = 10) -> pd.DataFrame:
    """Taegliche Drift-Ampel. Referenz ist immer der Trainingszeitraum des Modells, das an
    diesem Tag in Kraft ist (aus prognose.trainings). PSI wird alle 'schritt' Tage neu
    berechnet (spart Zeit), der OOD-Anteil jeden Tag.

    Spalten: psi (gewichteter Mittelwert ueber Merkmale), psi_max, merkmal_max, ood_heute,
             ood_fenster, status, sperre (True = Enthaltung, fuer enthaltung.entscheide)."""
    spalten = prognose.merkmale or list(X.columns)
    X = X[spalten]
    w = pd.Series(wichtigkeit or {c: 1.0 for c in spalten}).reindex(spalten).fillna(0.0).clip(lower=0)
    w = w / w.sum() if w.sum() > 0 else pd.Series(1.0 / len(spalten), index=spalten)
    aus = pd.DataFrame(index=X.index, columns=["psi", "psi_max", "merkmal_max", "ood_heute", "ood_fenster"],
                       dtype=object)
    for _, t in prognose.trainings.iterrows():
        ref = X.loc[t["train_von"]:t["train_bis"]]
        abschnitt = X.loc[t["ab"]:t["bis"]]
        if abschnitt.empty or len(ref) < 50:
            continue
        ood = ood_anteil(ref, X.loc[:t["bis"]].iloc[-(len(abschnitt) + fenster):])
        aus.loc[abschnitt.index, "ood_heute"] = ood.reindex(abschnitt.index).values
        aus.loc[abschnitt.index, "ood_fenster"] = ood.rolling(fenster, min_periods=20).mean().reindex(
            abschnitt.index).values
        for k in range(0, len(abschnitt), schritt):
            tag = abschnitt.index[k]
            akt = X.loc[:tag].iloc[-fenster:]
            werte = pd.Series({c: psi(ref[c].values, akt[c].values, klassen) for c in spalten})
            aus.loc[tag, "psi"] = float((werte.fillna(0) * w).sum())
            aus.loc[tag, "psi_max"] = float(werte.max())
            aus.loc[tag, "merkmal_max"] = werte.idxmax() if werte.notna().any() else ""
    for c in ("psi", "psi_max", "merkmal_max"):
        aus[c] = aus[c].ffill(limit=schritt - 1) if schritt > 1 else aus[c]
    for c in ("psi", "psi_max", "ood_heute", "ood_fenster"):
        aus[c] = pd.to_numeric(aus[c], errors="coerce")
    status = []
    for psi_w, ood_f, ood_h in zip(aus["psi"], aus["ood_fenster"], aus["ood_heute"]):
        if np.isnan(psi_w) and np.isnan(ood_f):
            status.append("")
            continue
        s = _status(psi_w, 0.0 if np.isnan(ood_f) else ood_f)
        if not np.isnan(ood_h) and ood_h > GRENZEN["ood_tag"] and s == "ok":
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
            f"(PSI {letzte['psi']:.3f}, staerkste Verschiebung: {letzte['merkmal_max']}, "
            f"ausserhalb heute {letzte['ood_heute']:.0%})")
