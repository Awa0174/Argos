"""
Ereignisstudie mit erstem handelbarem Kurs
==========================================

Die alte Ereignisstudie (alternativ/basis.py, ereignis_studie) rechnet nur mit Schlusskursen. Steckt die Reaktion in
der Kursluecke ueber Nacht, zaehlt sie trotzdem als Bewegung, die man haette mitnehmen koennen. Mit kuenstlichen
Kursen meldete sie so +5,7 %, handelbar ab der naechsten Eroeffnung waren +0,7 % (Bestandsaufnahme 21.11.2026).
Ihr p-Wert schlug ohne jeden Effekt in 25 % der Laeufe an, wenn die Kurse nach dem Ereignis doppelt so stark
schwankten. Diese Auswertung hier ersetzt sie fuer neue Studien. Die alte bleibt fuer die bestehenden Bausteine.

Was hier anders ist:
  1. Drei Zeitpunkte je Ereignis (aus ereignisse/kalender.py):
       Bezugskurs   letzter Schlusskurs VOR der Nachricht
       Einstieg     erster Kurs, zu dem man nach der Nachricht handeln konnte (Eroeffnung oder Schlusskurs)
       Ausstieg     der 1., 5. oder 20. Schlusskurs nach dem Einstieg
     Die Luecke (Bezugskurs bis Einstieg) und der handelbare Teil (Einstieg bis Ausstieg) stehen getrennt da.
  2. Marktbereinigt ueber genau dieselbe Zeit: Rendite des Werts minus Beta mal Rendite des Markts, beide vom
     selben Einstieg (also auch die Eroeffnung des Markts, wenn zur Eroeffnung eingestiegen wird). Beta aus
     taeglichen Schlusskurs-Renditen vor dem Ereignis. Kein Alpha: Ein Alpha aus einem Jahr ist fast nur Rauschen
     und wuerde ueber 20 Tage leicht ein Prozent vortaeuschen.
  3. p-Werte, die nicht voraussetzen, dass alle Ereignisse gleich stark schwanken:
       Vorzeichen-Tausch-Test   Sind die Werte im Mittel ungleich null? Unter "kein Effekt" darf jedes Ereignis
                                sein Vorzeichen wechseln. Wie oft ist der Mittelwert dann so weit weg wie der echte?
       Vorzeichentest           Liegen mehr Ereignisse ueber (oder unter) null, als der Zufall erwarten laesst?
       Vertauschungstest        Unterscheiden sich zwei Familien? Die Familien werden zufaellig neu verteilt.
     Bis 18 Ereignisse werden alle Moeglichkeiten durchgerechnet (genau), darueber 200 000 zufaellige mit fester
     Zufallszahl (jeder Lauf gibt dasselbe Ergebnis).

Eingaben: Kurse als Tabellen mit 'Open' und 'Close' (dividendenbereinigt, siehe bereinigt()), Index = Handelstag.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ereignisse import kalender

GENAU_BIS = 18             # bis zu so vielen Werten rechnen die Tests alle Moeglichkeiten durch
ZUFALL_ZIEHUNGEN = 200_000
ZUFALL_SAAT = 20261122


@dataclass(frozen=True)
class Fenster:
    vorher: int = 5            # Schlusskurse vor dem Bezugskurs im Chart
    nachher: int = 20          # Schlusskurse nach dem Einstieg im Chart
    horizonte: tuple = (1, 5, 20)
    schaetz_tage: int = 250    # Tage fuer das Beta ...
    schaetz_min: int = 120     # ... mindestens so viele gueltige
    abstand: int = 10          # ... und sie enden so viele Handelstage vor dem Bezugskurs


# ---------------------------------------------------------------------------
# Kurse
# ---------------------------------------------------------------------------
def bereinigt(tab: pd.DataFrame) -> pd.DataFrame:
    """Eroeffnung und Schluss mit Dividenden. Steht 'Adj Close' in der Tabelle (Yahoo, unbereinigt geladen),
    wird die Eroeffnung mit demselben Faktor wie der Schluss umgerechnet. Sonst gelten die Kurse als schon bereinigt.
    Rueckgabe: Tabelle mit 'Open' und 'Close', Index = Tag ohne Uhrzeit, aufsteigend, ohne doppelte Tage."""
    t = tab.copy()
    tage = pd.DatetimeIndex(pd.to_datetime(t.index))
    if tage.tz is not None:
        tage = tage.tz_localize(None)
    t.index = tage.normalize()
    if t.index.has_duplicates:
        raise ValueError("Die Kurstabelle hat doppelte Tage.")
    t = t.sort_index()
    if "Adj Close" in t.columns:
        faktor = t["Adj Close"] / t["Close"]
        aus = pd.DataFrame({"Open": t["Open"] * faktor, "Close": t["Adj Close"]}, index=t.index)
    else:
        aus = t[["Open", "Close"]].astype(float)
    return aus


def _beta(wert: pd.DataFrame, markt: pd.DataFrame, pos_bezug: int, f: Fenster) -> float | None:
    ende = pos_bezug - f.abstand
    anfang = max(ende - f.schaetz_tage, 0)
    if ende - anfang < f.schaetz_min:
        return None
    x = np.log(markt["Close"].iloc[anfang:ende + 1].to_numpy(float))
    y = np.log(wert["Close"].iloc[anfang:ende + 1].to_numpy(float))
    rx, ry = np.diff(x), np.diff(y)
    ok = np.isfinite(rx) & np.isfinite(ry)
    if ok.sum() < f.schaetz_min or np.var(rx[ok]) == 0:
        return None
    return float(np.polyfit(rx[ok], ry[ok], 1)[0])


def _bereinigte_rendite(wert_a, wert_b, markt_a, markt_b, beta) -> float:
    """Rendite des Werts von a nach b minus Beta mal Rendite des Markts ueber dieselbe Zeit (einfache Renditen)."""
    return (wert_b / wert_a - 1) - beta * (markt_b / markt_a - 1)


def ereignis_tabelle(wert: pd.DataFrame, markt: pd.DataFrame, ereignisse: pd.DataFrame, f: Fenster = Fenster(),
                     holdout_ab=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Je Ereignis: Beta, Luecke, handelbarer Teil je Horizont und der Pfad fuer den Chart.

    wert, markt: bereinigte Kurse (Open, Close). ereignisse: Spalten id, familie, bezugstag, einstieg_tag,
    einstieg_art (aus register.zeitpunkte). holdout_ab: Kurse ab diesem Tag werden vorher abgeschnitten, und ein
    Ereignis, dessen Fenster bis dahin reicht, zaehlt nicht.
    Rueckgabe: (Tabelle je Ereignis, Pfade). Pfade: Zeilen = Ereignis-id, Spalten -vorher..0, 'E', 1..nachher,
    Werte = marktbereinigte Rendite seit dem Bezugskurs. Ereignisse, die nicht gerechnet werden koennen, stehen mit
    'grund' in der Tabelle und haben keinen Pfad."""
    if holdout_ab is not None:
        grenze = pd.Timestamp(holdout_ab)
        wert, markt = wert.loc[wert.index < grenze], markt.loc[markt.index < grenze]
    tage = wert.index
    spalten_pfad = list(range(-f.vorher, 1)) + ["E"] + list(range(1, f.nachher + 1))
    zeilen, pfade = [], {}
    for e in ereignisse.itertuples(index=False):
        z = {"id": e.id, "familie": e.familie, "bezugstag": e.bezugstag, "einstieg_tag": e.einstieg_tag,
             "einstieg_art": e.einstieg_art, "grund": ""}
        zeilen.append(z)
        letzter_noetig = _letzter_noetiger_tag(e.einstieg_tag, e.einstieg_art, f.nachher)
        if holdout_ab is not None and letzter_noetig >= pd.Timestamp(holdout_ab):
            z["grund"] = f"Fenster reicht in den Holdout (ab {pd.Timestamp(holdout_ab).date()})"
            continue
        if e.bezugstag not in tage or e.einstieg_tag not in tage:
            z["grund"] = "Kurs am Bezugstag oder am Einstiegstag fehlt"
            continue
        pb, pe = tage.get_loc(e.bezugstag), tage.get_loc(e.einstieg_tag)
        erwartet = len(kalender.handelstage(e.bezugstag, e.einstieg_tag)) - 1
        if pe - pb != erwartet:
            z["grund"] = f"zwischen Bezugs- und Einstiegstag fehlen Kurstage ({pe - pb} statt {erwartet})"
            continue
        erster_nach = pe if e.einstieg_art == "eroeffnung" else pe + 1     # Position des 1. Schlusskurses danach
        if pb - f.vorher < 0 or erster_nach + f.nachher - 1 >= len(tage):
            z["grund"] = "zu wenige Kurse vor oder nach dem Ereignis"
            continue
        noetig = tage[pb - f.vorher:erster_nach + f.nachher]
        if not noetig.isin(markt.index).all():
            z["grund"] = "Marktkurse fehlen im Fenster"
            continue
        if len(kalender.handelstage(noetig[0], noetig[-1])) != len(noetig):
            z["grund"] = "im Fenster fehlen Kurstage (Kalender und Kurstabelle passen nicht)"
            continue
        m = markt.reindex(tage)
        beta = _beta(wert, m, pb, f)
        if beta is None:
            z["grund"] = f"zu wenige Tage fuer das Beta (mindestens {f.schaetz_min})"
            continue
        preis_art = "Open" if e.einstieg_art == "eroeffnung" else "Close"
        w_ref, m_ref = wert["Close"].iloc[pb], m["Close"].iloc[pb]
        w_e, m_e = wert[preis_art].iloc[pe], m[preis_art].iloc[pe]
        werte = [w_ref, m_ref, w_e, m_e]
        if not all(np.isfinite(werte)) or min(werte) <= 0:
            z["grund"] = "ungueltiger Kurs am Bezugs- oder Einstiegstag"
            continue
        pfad = {}
        for k in range(-f.vorher, 1):
            pfad[k] = _bereinigte_rendite(w_ref, wert["Close"].iloc[pb + k], m_ref, m["Close"].iloc[pb + k], beta)
        pfad["E"] = _bereinigte_rendite(w_ref, w_e, m_ref, m_e, beta)
        for k in range(1, f.nachher + 1):
            pos = erster_nach + k - 1
            pfad[k] = _bereinigte_rendite(w_ref, wert["Close"].iloc[pos], m_ref, m["Close"].iloc[pos], beta)
        if not all(np.isfinite(list(pfad.values()))):
            z["grund"] = "ungueltiger Kurs im Fenster"
            continue
        z["beta"] = beta
        z["luecke"] = pfad["E"]
        z["vorlauf"] = -pfad[-f.vorher] if f.vorher else 0.0
        for h in f.horizonte:
            pos = erster_nach + h - 1
            z[f"wert_{h}"] = wert["Close"].iloc[pos] / w_e - 1
            z[f"markt_{h}"] = m["Close"].iloc[pos] / m_e - 1
            z[f"handelbar_{h}"] = _bereinigte_rendite(w_e, wert["Close"].iloc[pos], m_e, m["Close"].iloc[pos], beta)
            z[f"gesamt_{h}"] = pfad[h]
        pfade[e.id] = pfad
    tabelle = pd.DataFrame(zeilen)
    pfad_tab = pd.DataFrame.from_dict(pfade, orient="index", columns=spalten_pfad) if pfade else \
        pd.DataFrame(columns=spalten_pfad)
    return tabelle, pfad_tab


def _letzter_noetiger_tag(einstieg_tag, einstieg_art: str, nachher: int) -> pd.Timestamp:
    """Der letzte Handelstag, dessen Kurs das Fenster braucht (nach dem Kalender, ohne die Kurse anzusehen)."""
    tag = pd.Timestamp(einstieg_tag)
    schritte = nachher - 1 if einstieg_art == "eroeffnung" else nachher
    folge = kalender.handelstage(tag, tag + pd.Timedelta(days=3 * schritte + 15))
    return folge[schritte]


# ---------------------------------------------------------------------------
# Tests, die nicht voraussetzen, dass alle Ereignisse gleich stark schwanken
# ---------------------------------------------------------------------------
def _werte(x) -> np.ndarray:
    a = np.asarray(list(x), dtype=float)
    return a[np.isfinite(a)]


def vorzeichen_tausch_p(x, ziehungen: int = ZUFALL_ZIEHUNGEN, saat: int = ZUFALL_SAAT) -> float:
    """Zweiseitiger p-Wert fuer "im Mittel ungleich null". Gilt auch, wenn die Ereignisse verschieden stark
    schwanken, solange ohne Effekt ein Plus so wahrscheinlich ist wie ein gleich grosses Minus."""
    a = _werte(x)
    n = len(a)
    if n == 0:
        return float("nan")
    beob = abs(a.mean())
    toleranz = 1e-12 * max(1.0, float(np.abs(a).max()))
    if n <= GENAU_BIS:
        bits = (np.arange(2 ** n)[:, None] >> np.arange(n)) & 1
        mittel = ((bits * 2 - 1) @ a) / n
        return float(np.mean(np.abs(mittel) >= beob - toleranz))
    rng = np.random.default_rng(saat)
    treffer = 0
    for start in range(0, ziehungen, 20_000):
        k = min(20_000, ziehungen - start)
        vz = rng.integers(0, 2, size=(k, n)) * 2 - 1
        treffer += int(np.sum(np.abs((vz @ a) / n) >= beob - toleranz))
    return (treffer + 1) / (ziehungen + 1)


def vorzeichentest_p(x) -> float:
    """Zweiseitiger Vorzeichentest: Liegen mehr Werte ueber null (oder unter null), als es der Zufall erwarten
    laesst? Genau null zaehlt nicht mit."""
    a = _werte(x)
    a = a[a != 0]
    n = len(a)
    if n == 0:
        return float("nan")
    k = int((a > 0).sum())
    unten = sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    oben = sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n
    return float(min(1.0, 2 * min(unten, oben)))


def vertauschung_p(a, b, ziehungen: int = ZUFALL_ZIEHUNGEN, saat: int = ZUFALL_SAAT) -> float:
    """Zweiseitiger p-Wert fuer "die Mittelwerte zweier Familien unterscheiden sich": Wie oft ist der Unterschied
    so gross, wenn man die Familien zufaellig neu verteilt?"""
    a, b = _werte(a), _werte(b)
    if len(a) == 0 or len(b) == 0:
        return float("nan")
    alle = np.concatenate([a, b])
    beob = abs(a.mean() - b.mean())
    toleranz = 1e-12 * max(1.0, float(np.abs(alle).max()))
    n, na = len(alle), len(a)
    if math.comb(n, na) <= 2 ** GENAU_BIS:
        from itertools import combinations
        summe, treffer, anzahl = alle.sum(), 0, 0
        for gruppe in combinations(range(n), na):
            sa = alle[list(gruppe)].sum()
            treffer += abs(sa / na - (summe - sa) / (n - na)) >= beob - toleranz
            anzahl += 1
        return treffer / anzahl
    rng = np.random.default_rng(saat)
    summe, treffer = alle.sum(), 0
    for start in range(0, ziehungen, 5_000):
        k = min(5_000, ziehungen - start)
        auswahl = np.argsort(rng.random((k, n)), axis=1)[:, :na]
        sa = alle[auswahl].sum(axis=1)
        treffer += int(np.sum(np.abs(sa / na - (summe - sa) / (n - na)) >= beob - toleranz))
    return (treffer + 1) / (ziehungen + 1)


def holm(pwerte: dict) -> dict:
    """Holm-Korrektur fuer mehrere Tests: Name -> korrigierter p-Wert (fehlende Werte bleiben fehlend)."""
    gueltig = sorted(((p, k) for k, p in pwerte.items() if p is not None and np.isfinite(p)))
    m = len(gueltig)
    korr, bisher = {}, 0.0
    for i, (p, k) in enumerate(gueltig):
        bisher = max(bisher, min(1.0, (m - i) * p))
        korr[k] = bisher
    return {k: korr.get(k, float("nan")) for k in pwerte}


def zusammenfassung(x) -> dict:
    """Stichprobe, Mittelwert, Median, Streuung, Viertel, Anteil ueber null, kleinster und groesster Wert."""
    a = _werte(x)
    if len(a) == 0:
        return {"n": 0}
    return {"n": int(len(a)), "mittel": float(a.mean()), "median": float(np.median(a)),
            "streuung": float(a.std(ddof=1)) if len(a) > 1 else float("nan"),
            "viertel_unten": float(np.quantile(a, 0.25)), "viertel_oben": float(np.quantile(a, 0.75)),
            "anteil_ueber_null": float((a > 0).mean()), "min": float(a.min()), "max": float(a.max())}
