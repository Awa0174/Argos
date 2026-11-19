"""
86  Multi-Model Ensemble - nur sinnvoll, wenn die Fehler verschieden sind
=====================================================================

Mehrere Modelle zu mitteln hilft genau dann, wenn sie sich an VERSCHIEDENEN Tagen irren.
Irren sie sich gemeinsam (gleiche Daten, aehnliche Methode), ist der Mittelwert nur
ein teureres Einzelmodell. Deshalb zuerst messen, dann kombinieren:

  diversitaet()      Korrelation der Fehler (y - p) zwischen den Modellen, mittlere Uneinigkeit
  kombiniere()       mittel / logit_mittel / stacking (Gewichte aus der Vergangenheit gelernt)
  bestes_bisher()    ehrliche Alternative: jeweils das bisher beste Einzelmodell nehmen
  lohnt_sich()       Ensemble gegen beste Alternativen mit Block-Bootstrap
  streuung           Standardabweichung der Modell-Prognosen je Tag -> Enthaltung (88)

Stacking: logistische Regression auf den Logits der Mitglieder, nur mit frueheren
Out-of-Sample-Prognosen, deren Ausgang bekannt war. L2-Strafe zieht die Gewichte zu
"alle gleich" - bei wenig Daten bleibt es also beim einfachen Mittel.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from modelle import prognose as pg
from modelle.kalibrierung import _logistisch_anpassen, _logit, _sigmoid


def _tabelle(prognosen: dict[str, pg.Prognose]) -> tuple[pd.DataFrame, pd.Series, int]:
    namen = list(prognosen)
    if len(namen) < 2:
        raise ValueError("Ein Ensemble braucht mindestens zwei Modelle")
    erste = prognosen[namen[0]]
    for n in namen[1:]:
        if prognosen[n].horizont != erste.horizont or not prognosen[n].ziel.index.equals(erste.ziel.index):
            raise ValueError(f"{n}: anderer Horizont oder andere Tage als {namen[0]}")
    P = pd.DataFrame({n: prognosen[n].wahrscheinlichkeit for n in namen})
    return P, erste.ziel, erste.horizont


def diversitaet(prognosen: dict[str, pg.Prognose]) -> dict:
    """Fehler-Korrelation (Matrix und Mittel) und Uneinigkeit auf gemeinsamen Tagen.
    Faustregel: mittlere Fehlerkorrelation > 0.9 -> Ensemble bringt kaum etwas."""
    P, y, _ = _tabelle(prognosen)
    d = P.join(y.rename("__y")).dropna()
    fehler = d[P.columns].rsub(d["__y"], axis=0)
    korr = fehler.corr()
    m = len(P.columns)
    oben = korr.values[np.triu_indices(m, 1)]
    paare = [(a, b) for i, a in enumerate(P.columns) for b in P.columns[i + 1:]]
    uneinig = float(np.mean([(d[a] - d[b]).abs().mean() for a, b in paare]))
    mittel = float(oben.mean())
    if mittel > 0.9:
        urteil = "kaum Vielfalt: die Modelle irren sich fast immer gemeinsam - Ensemble lohnt kaum"
    elif mittel > 0.7:
        urteil = "maessige Vielfalt: kleiner Gewinn moeglich"
    else:
        urteil = "gute Vielfalt: Kombinieren kann echte Fehler ausgleichen"
    return {"tage": int(len(d)), "fehler_korrelation": korr, "mittlere_korrelation": mittel,
            "uneinigkeit": uneinig, "urteil": urteil}


def streuung(prognosen: dict[str, pg.Prognose]) -> pd.Series:
    """Standardabweichung der Mitglieder-Prognosen je Tag (0 = alle einig)."""
    P, _, _ = _tabelle(prognosen)
    return P.std(axis=1, ddof=0).where(P.notna().all(axis=1))


def kombiniere(prognosen: dict[str, pg.Prognose], methode: str = "stacking", min_historie: int = 500,
               neu_alle: int = 63, fenster: int | None = None, l2: float = 0.01) -> pg.Prognose:
    """Kombinierte Prognose. Tage, an denen ein Mitglied fehlt, bleiben leer.
    extra['gewichte']: DataFrame (je Neu-Training die Stacking-Gewichte), extra['streuung'].
    Vor 'min_historie' bewertbaren Tagen nutzt stacking das einfache Logit-Mittel."""
    P, y, h = _tabelle(prognosen)
    komplett = P.notna().all(axis=1)
    L = pd.DataFrame(_logit(P.values), index=P.index, columns=P.columns).where(komplett, axis=0)
    m = len(P.columns)
    if methode == "mittel":
        p = P.mean(axis=1).where(komplett)
        gew = pd.DataFrame()
    elif methode == "logit_mittel":
        p = pd.Series(_sigmoid(L.mean(axis=1).values), index=P.index).where(komplett)
        gew = pd.DataFrame()
    elif methode == "stacking":
        p = pd.Series(_sigmoid(L.mean(axis=1).values), index=P.index).where(komplett)
        start_w = np.r_[0.0, np.full(m, 1.0 / m)]
        zeilen = []
        erster = int(np.flatnonzero(komplett.values)[0]) if komplett.any() else len(P)
        for i in range(erster, len(P), neu_alle):
            ende = pg.letzte_trainings_zeile(i, h, embargo=0)
            anfang = erster if fenster is None else max(erster, ende + 1 - fenster)
            hist = L.iloc[anfang:ende + 1].join(y.rename("__y")).dropna()
            if len(hist) < min_historie or hist["__y"].nunique() < 2:
                continue
            X = np.column_stack([np.ones(len(hist)), hist[P.columns].values])
            w = _logistisch_anpassen(X, hist["__y"].values, start_w, l2)
            teil = L.iloc[i:i + neu_alle]
            ok = teil.notna().all(axis=1).values
            werte = np.full(len(teil), np.nan)
            werte[ok] = _sigmoid(w[0] + teil.values[ok] @ w[1:])
            p.iloc[i:i + neu_alle] = werte
            zeilen.append({"ab": P.index[i], "achsenabschnitt": w[0], **dict(zip(P.columns, w[1:]))})
        gew = pd.DataFrame(zeilen)
    else:
        raise ValueError("methode: 'mittel', 'logit_mittel' oder 'stacking'")
    erste = next(iter(prognosen.values()))
    return pg.Prognose(f"Ensemble ({methode})", p, y, h, erste.trainings, erste.merkmale,
                       {"gewichte": gew, "streuung": streuung(prognosen), "mitglieder": list(P.columns)})


def bestes_bisher(prognosen: dict[str, pg.Prognose], min_historie: int = 250, neu_alle: int = 63) -> pg.Prognose:
    """Kein Mitteln: an jedem Stichtag das Modell nehmen, das BIS DAHIN den kleinsten Log-Loss
    hatte. Das ist die faire Messlatte - 'das im Nachhinein beste Modell' waere geschummelt."""
    P, y, h = _tabelle(prognosen)
    p = pd.Series(np.nan, index=P.index)
    wahl = []
    komplett = P.notna().all(axis=1)
    erster = int(np.flatnonzero(komplett.values)[0]) if komplett.any() else len(P)
    for i in range(erster, len(P), neu_alle):
        ende = pg.letzte_trainings_zeile(i, h, embargo=0)
        hist = P.iloc[erster:ende + 1].join(y.rename("__y")).dropna()
        if len(hist) < min_historie:
            name = P.columns[0]
        else:
            verluste = {c: pg.log_verlust_je_tag(hist[c], hist["__y"]).mean() for c in P.columns}
            name = min(verluste, key=verluste.get)
        p.iloc[i:i + neu_alle] = P[name].iloc[i:i + neu_alle].values
        wahl.append({"ab": P.index[i], "modell": name})
    erste = next(iter(prognosen.values()))
    return pg.Prognose("bestes bisher", p, y, h, erste.trainings, erste.merkmale, {"wahl": pd.DataFrame(wahl)})


def lohnt_sich(ensemble: pg.Prognose, prognosen: dict[str, pg.Prognose], **kw) -> pd.DataFrame:
    """Ensemble gegen jedes Mitglied und gegen 'bestes bisher'. vorteil > 0 = Ensemble besser.
    Nur wenn ci_unten > 0 gegen 'bestes bisher', lohnt sich der zusaetzliche Aufwand."""
    gegner = dict(prognosen)
    gegner["bestes bisher"] = bestes_bisher(prognosen)
    zeilen = []
    for name, g in gegner.items():
        v = pg.vergleiche(ensemble, g, **kw)
        zeilen.append({"gegen": name, **v})
    return pd.DataFrame(zeilen).set_index("gegen")
