"""
Validierungs-Schicht fuer die Trading-KI
========================================

Frage, die diese Datei beantwortet: Hat eine Strategie einen ECHTEN Vorteil,
oder sieht sie nur zufaellig gut aus?

Die Bausteine (Nummern wie in deiner Liste, Kategorie B):
  11 Historical Replay Engine        -> simuliere(), daten_bis(), pruefe_lookahead(), pruefe_bau(),
                                        fertige_daten(), dateien_beobachten(), Gedaechtnis
  12 Walk-Forward Optimization       -> walk_forward()
  13 Monte-Carlo Trade Simulator     -> monte_carlo()
  14 Transaction Cost Simulator      -> KostenModell, kosten_stresstest()
  15 Strategy Benchmarking           -> benchmark_tabelle(), vorteil_gegen()
  16 Out-of-Sample Testing           -> teile_holdout(), HoldoutTresor
  18 Prediction Memory               -> eigene Datei vorhersagen.py
  19 Statistical Significance        -> sharpe_test(), deflated_sharpe(), zufallstest(), Versuchsbuch
  20 Strategy Decay Detector         -> verfall_pruefen()
  (17 Paper Trading kommt separat.)

Wie eine Strategie hier aussieht
--------------------------------
Eine Strategie ist eine Funktion   strategie(daten, params) -> gewichte
  daten    : dict  Ticker -> DataFrame mit Open, High, Low, Close (wie in backtest_mit_risiko.py)
  params   : dict  z. B. {"sma": 200}
  gewichte : DataFrame (Zeilen = Tage, Spalten = Ticker), Zielanteil am Konto,
             entschieden mit dem SCHLUSSKURS dieses Tages. 0.25 = 25 % des Kontos in diesem Wert.
             Eine Luecke (NaN) heisst: heute keine neue Entscheidung, die letzte gilt weiter
             (siehe gewichte_fuellen). Wer verkaufen will, schreibt 0.
Gehandelt wird erst am naechsten Morgen zur Eroeffnung. Das erledigt simuliere().
"""
from __future__ import annotations

import builtins
import collections
import collections.abc as cabc
import contextlib
import copy
import datetime as dt
import enum
import functools
import hashlib
import inspect
import io
import json
import math
import numbers
import os
import re
import sys
import sysconfig
import time
import types
import zoneinfo
from dataclasses import dataclass, field, fields, is_dataclass
from pathlib import Path, PurePath
from statistics import NormalDist
from typing import Callable

import numpy as np
import pandas as pd

TAGE_PRO_JAHR = 252
_N = NormalDist()            # Standard-Normalverteilung (fuer p-Werte)


# ===========================================================================
# Kennzahlen (als Zahlen, damit man damit rechnen kann)
# ===========================================================================
def kennzahlen(renditen: pd.Series) -> dict:
    """Tagesrenditen -> wichtigste Kennzahlen. Gleiche Formeln wie in erster_backtest.py."""
    r = renditen.dropna()
    if len(r) < 2:
        return {"CAGR": np.nan, "Vola": np.nan, "Sharpe": np.nan, "MaxDD": np.nan, "Tage": len(r)}
    equity = (1 + r).cumprod()
    jahre = len(r) / TAGE_PRO_JAHR
    std = r.std()
    return {
        "CAGR": equity.iloc[-1] ** (1 / jahre) - 1 if equity.iloc[-1] > 0 else -1.0,
        "Vola": std * math.sqrt(TAGE_PRO_JAHR),
        "Sharpe": r.mean() / std * math.sqrt(TAGE_PRO_JAHR) if std > 0 else 0.0,
        "MaxDD": (equity / equity.cummax() - 1).min(),
        "Tage": len(r),
    }


def sharpe(renditen: pd.Series) -> float:
    """Jahres-Sharpe ohne risikofreien Zins."""
    r = renditen.dropna()
    s = r.std()
    return float(r.mean() / s * math.sqrt(TAGE_PRO_JAHR)) if s > 0 else 0.0


def sharpe_unsicherheit(sharpe_jahr: float, tage: int) -> float:
    """Halbe Breite des 95-%-Bereichs um einen gemessenen Jahres-Sharpe (Faustformel nach Lo, 2002).
    Beispiel: 4 Jahre Daten, Sharpe 1,0 -> etwa +/- 1,0. Ein Vierteljahr: etwa +/- 4. Kurze Zeitraeume
    sagen also sehr wenig.

    Die Formel von Lo gilt fuer den Sharpe JE TAG: Streuung = Wurzel((1 + Sharpe_Tag^2 / 2) / Tage).
    Auf das Jahr umgerechnet (Sharpe_Jahr = Sharpe_Tag * Wurzel(252)) steht deshalb 2 * 252 unter dem
    Sharpe und nicht 2. Bis zum 20.11.2026 fehlte die 252: Bei grossem gemessenem Sharpe war der Bereich
    bis zu dreimal zu breit (Fund der zweiten Gegenpruefung).

    Grenze: Die Formel nimmt an, dass die Tage voneinander unabhaengig sind. Echte Kurse sind das nicht
    ganz (ruhige und wilde Phasen haengen zusammen), der wahre Bereich kann dort etwas BREITER sein."""
    jahre = tage / TAGE_PRO_JAHR
    if jahre <= 0:
        return float("nan")
    return 1.96 * math.sqrt((1 + sharpe_jahr ** 2 / (2 * TAGE_PRO_JAHR)) / jahre)


def zeige(tabelle: pd.DataFrame) -> str:
    """Huebsche Ausgabe: Prozente als Prozent, Sharpe mit 2 Stellen."""
    t = tabelle.copy().astype(object)
    for spalte in t.columns:
        for zeile in t.index:
            v = tabelle.loc[zeile, spalte]
            if isinstance(v, (float, np.floating)) and not pd.isna(v):
                if spalte in ("CAGR", "Vola", "MaxDD", "Kosten/Jahr") or zeile in ("CAGR", "Vola", "MaxDD"):
                    t.loc[zeile, spalte] = f"{v:7.2%}"
                else:
                    t.loc[zeile, spalte] = f"{v:7.2f}"
    return t.to_string()


# ===========================================================================
# 14  Transaction Cost Simulator
# ===========================================================================
@dataclass
class KostenModell:
    """Alle Kosten eines Trades. Prozentwerte als Dezimalzahl (0.001 = 0,1 %).

    Standardwerte = grobe Annahme fuer grosse US-ETFs bei einem Online-Broker.
    Lieber zu hoch als zu niedrig ansetzen!"""
    gebuehr_prozent: float = 0.0005    # Provision in % vom Ordervolumen
    gebuehr_fix: float = 1.0           # feste Gebuehr pro Order (in Konto-Waehrung)
    spread: float = 0.0004             # Abstand Geld/Brief. Pro Kauf ODER Verkauf zahlst du die Haelfte
    slippage: float = 0.0005           # Kurs bewegt sich gegen dich, bis die Order ausgefuehrt ist
    finanzierung_pa: float = 0.06      # Zins pro Jahr auf geliehenes Geld (nur bei Hebel > 100 %)
    leihgebuehr_pa: float = 0.01       # Gebuehr pro Jahr fuer Leerverkaeufe (negative Gewichte)
    konto: float = 10_000              # Kontogroesse, um feste Gebuehren in % umzurechnen

    swap_pa: float = 0.0             # signierter jaehrlicher CFD-Kostensatz auf den Nominalwert

    def satz(self) -> float:
        """Prozentuale Kosten pro Kauf oder Verkauf (ohne Fixgebuehr)."""
        return self.gebuehr_prozent + self.spread / 2 + self.slippage

    def mal(self, faktor: float) -> "KostenModell":
        """Kopie mit allen Kosten mal faktor (fuer den Stresstest)."""
        return KostenModell(self.gebuehr_prozent * faktor, self.gebuehr_fix * faktor,
                            self.spread * faktor, self.slippage * faktor,
                            self.finanzierung_pa * faktor, self.leihgebuehr_pa * faktor, self.konto, self.swap_pa * faktor)


KEINE_KOSTEN = KostenModell(0, 0, 0, 0, 0, 0)


# ===========================================================================
# 11  Historical Replay Engine
# ===========================================================================
def daten_bis(daten: dict[str, pd.DataFrame], datum) -> dict[str, pd.DataFrame]:
    """Nur das, was am Abend von 'datum' bekannt war (inklusive Schlusskurs dieses Tages)."""
    return {t: df.loc[:datum] for t, df in daten.items()}


def daten_zwischen(daten: dict[str, pd.DataFrame], von=None, bis=None) -> dict[str, pd.DataFrame]:
    return {t: df.loc[von:bis] for t, df in daten.items()}


@dataclass
class Simulation:
    renditen: pd.Series          # Tagesrendite des Kontos NACH Kosten
    brutto: pd.Series            # Tagesrendite VOR Kosten
    kosten: pd.Series            # Kosten pro Tag (Anteil am Konto)
    gewichte: pd.DataFrame       # tatsaechlich gehaltene Gewichte (ab Eroeffnung)
    trades: int                  # Anzahl Orders

    orders_je_tag: pd.Series | None = None

    @property
    def kosten_pro_jahr(self) -> float:
        return float(self.kosten.mean() * TAGE_PRO_JAHR)


def gewichte_fuellen(gewichte: pd.DataFrame) -> pd.DataFrame:
    """Was eine Luecke (NaN) in den Zielgewichten heisst, steht nur HIER: An dem Tag gibt es keine neue
    Entscheidung, also gilt die letzte weiter (halten). Vor der ersten Entscheidung: nichts kaufen (0).

    Warum halten und nicht verkaufen: So rechnet der Abendlauf (regeln.stimmen_heute nimmt das letzte
    gueltige Gewicht). Bis zum 20.11.2026 deutete simuliere() eine Luecke als "verkaufen",
    gewichte_der_testjahre() aber als "halten". Lieferte eine Regel an manchen Tagen NaN (zum Beispiel,
    weil ein Merkmal fehlt), haben Pruefung 2 und 4 deshalb eine andere Spur gemessen als 1, 3 und 5.
    Jetzt benutzen alle diese Funktion."""
    return gewichte.ffill().fillna(0.0)


def _korb_simulieren(opn, close, ziel, kosten, ausfuehrung, korb_umschichten):
    """Stueckzahlen zwischen Entscheidungen halten. Bei geaenderten Zielquoten umschichten."""
    if ausfuehrung not in ("open", "close"):
        raise ValueError("Unbekannte Ausfuehrung")
    n, maerkte = ziel.shape
    stueck = np.zeros(maerkte)
    vorheriges_exposure = 0.0
    letzter_auftrag = np.zeros(maerkte)
    offen = np.zeros(maerkte, dtype=bool)
    cash = vorher = float(kosten.konto)
    ertrag, kostenquote, orders = np.zeros(n), np.zeros(n), np.zeros(n, dtype=int)
    gewichte = np.zeros((n, maerkte))
    entscheidungen = ziel.shift(1).fillna(0) if ausfuehrung == "open" else ziel
    quoten = entscheidungen.to_numpy()
    schluss = close.ffill().fillna(0).to_numpy()
    kurse = opn.to_numpy() if ausfuehrung == "open" else close.to_numpy()
    vorhanden = np.isfinite(kurse)
    grenzwerte = np.any(np.diff(quoten, axis=0) != 0, axis=1) | np.any(vorhanden[1:] != vorhanden[:-1], axis=1)
    grenzen = np.r_[0, np.flatnonzero(grenzwerte) + 1, n]
    kalendertage = ziel.index.to_series().diff().dt.total_seconds().div(86400).fillna(0).to_numpy()
    for von, bis in zip(grenzen[:-1], grenzen[1:]):
        if von == bis:
            continue
        geaendert = quoten[von] != letzter_auftrag
        if np.any(geaendert):
            offen |= True if korb_umschichten else geaendert
        handeln = offen & vorhanden[von]
        preis = np.where(vorhanden[von], kurse[von], schluss[von - 1] if von else 0)
        wert = cash + stueck @ preis
        if wert <= 0:
            raise ValueError("Portfolio aufgebraucht")
        differenz = np.where(handeln, wert * quoten[von] - stueck * preis, 0)
        orders[von] = np.count_nonzero(np.abs(differenz) > wert * 1e-9)
        gebuehr = np.abs(differenz).sum() * kosten.satz() + orders[von] * kosten.gebuehr_fix
        kaeufe = differenz > 0
        kaufvolumen = differenz[kaeufe].sum()
        fehlbetrag = differenz.sum() + gebuehr - cash
        if fehlbetrag > 0 and kaufvolumen > 0 and np.all(quoten[von] >= 0) and quoten[von].sum() <= 1 + 1e-12:
            # Voll investierte ETF-Koerbe bezahlen Gebuehren aus dem verfuegbaren Kapital.
            entlastung = min(kaufvolumen, fehlbetrag / (1 + kosten.satz()))
            differenz[kaeufe] *= 1 - entlastung / kaufvolumen
            gebuehr = np.abs(differenz).sum() * kosten.satz() + orders[von] * kosten.gebuehr_fix
        cash -= differenz.sum() + gebuehr
        stueck[handeln] += differenz[handeln] / preis[handeln]
        nominal = schluss[von:bis] * stueck
        gebuehren = np.zeros(bis - von)
        if kosten.swap_pa or np.any(stueck < 0):
            for j, position in enumerate(nominal):
                vorheriger_tag = von + j - 1
                swap = 0.0
                if vorheriger_tag >= 0:
                    swap = vorheriges_exposure * kosten.swap_pa * kalendertage[von + j] / 365
                gebuehren[j] = (max(0, np.abs(position).sum() - position.sum() - cash)
                                 * kosten.finanzierung_pa + np.maximum(-position, 0).sum()
                                 * kosten.leihgebuehr_pa) / TAGE_PRO_JAHR + swap
                cash -= gebuehren[j]
                vorheriges_exposure = np.abs(position).sum()
            cashreihe = cash + gebuehren.sum() - np.cumsum(gebuehren)
        else:
            cashreihe = (cash * (1 + kosten.finanzierung_pa / TAGE_PRO_JAHR) ** np.arange(1, bis-von+1)
                         if cash < 0 else np.full(bis-von, cash))
            gebuehren = -np.diff(cashreihe, prepend=cash)
            cash = cashreihe[-1]
        vorheriges_exposure = np.abs(nominal[-1]).sum()
        equity = cashreihe + nominal.sum(axis=1)
        if np.any(equity <= 0):
            raise ValueError("Portfolio aufgebraucht")
        kapital = np.r_[vorher, equity[:-1]]
        gebuehren[0] += gebuehr
        kostenquote[von:bis] = gebuehren / kapital
        ertrag[von:bis] = equity / kapital - 1
        bewertung = np.where(vorhanden[von:bis], kurse[von:bis], schluss[von:bis]) * stueck
        gewichte[von:bis] = bewertung / (cashreihe + gebuehren + bewertung.sum(axis=1))[:, None]
        vorher = equity[-1]
        offen[handeln] = False
        letzter_auftrag = quoten[von]
    idx = ziel.index
    return Simulation(pd.Series(ertrag, idx), pd.Series(ertrag + kostenquote, idx), pd.Series(kostenquote, idx),
                      pd.DataFrame(gewichte, idx, ziel.columns), int(orders.sum()), pd.Series(orders, idx))


def simuliere(daten: dict[str, pd.DataFrame], ziel_gewichte: pd.DataFrame,
              kosten: KostenModell | None = None, ausfuehrung: str = "open", *,
              korb_umschichten: bool = True) -> Simulation:
    """Spielt Zielgewichte zeitlich korrekt ab. Luecken (NaN) in den Gewichten: siehe gewichte_fuellen().

    Bei korb_umschichten=False handelt nur der Markt mit geaendertem Zielgewicht.
    Bereits gehaltene Stuecke der anderen Maerkte bleiben im Konto.
    Ablauf je Tag t:
      - Abends (Schluss t-1) hat die Strategie Gewichte entschieden.
      - Ueber Nacht halten wir noch die ALTEN Gewichte (Kursluecke Schluss t-1 -> Eroeffnung t).
      - Zur Eroeffnung t wird umgeschichtet (Kosten!), danach gelten die neuen Gewichte bis Schluss t.
    ausfuehrung="close": vereinfacht, Handel zum Schlusskurs des Signaltags (wie erster_backtest.py).

    Tage OHNE Kurs: Gerechnet wird auf dem Kalender der Gewichte. Hat ein Markt an einem dieser Tage keinen
    Kurs (sein Feiertag, eine Datenluecke, ein Korb mit verschiedenen Kalendern), dann gilt fuer ihn:
      - An dem Tag wird nichts umgeschichtet. Die Order wartet bis zum naechsten Tag mit Kurs.
      - Die Rendite ueber die Luecke geht nicht verloren: Am naechsten Tag mit Kurs zaehlt die Bewegung
        vom letzten bekannten Schlusskurs bis zur Eroeffnung.
      - Ein Tag zaehlt nur mit BEIDEN Kursen (Open und Close) als Tag mit Kurs. Fehlt einer der beiden, ist es
        fuer diesen Markt ein Tag ohne Kurs. Vorher ging bei "nur Close" eine Bewegung verloren, und bei
        "nur Open" zaehlte die Bewegung ueber Nacht doppelt (Fund der kleinen Gegenpruefung, 20.11.2026).
      - ausfuehrung="close": Eine Entscheidung von einem Tag ohne Kurs wird erst zum naechsten Schlusskurs
        gehandelt. Vorher verdiente sie schon die Bewegung seit dem letzten Schlusskurs, also Kurse von VOR
        der Entscheidung (derselbe Fund).
    Bis zum 20.11.2026 zaehlte die Bewegung ueber die Luecke als 0, und die Order galt am Tag ohne Kurs schon als
    ausgefuehrt. Bei Regeln, deren Gewichte genau auf den Handelstagen ihres Marktes stehen, aendert sich nichts.
    Die Zeilen ohne Kurs bleiben im Ergebnis stehen (Rendite 0). Stehen die Gewichte auf einem Kalender mit
    vielen solchen Tagen, faellt der Jahres-Sharpe dadurch etwas kleiner aus (Wurzel aus dem Anteil der
    Handelstage), weil mit 252 Tagen je Jahr gerechnet wird.
    """
    kosten = kosten or KostenModell()
    ticker = list(ziel_gewichte.columns)
    close = pd.DataFrame({t: daten[t]["Close"] for t in ticker}).reindex(ziel_gewichte.index)
    opn = pd.DataFrame({t: daten[t]["Open"] for t in ticker}).reindex(ziel_gewichte.index)
    kurs_da = close.notna() & opn.notna()            # ein Tag mit Kurs braucht BEIDE: Open und Close
    close, opn = close.where(kurs_da), opn.where(kurs_da)

    ziel = gewichte_fuellen(ziel_gewichte)
    if len(ticker) > 1:
        return _korb_simulieren(opn, close, ziel, kosten, ausfuehrung, korb_umschichten)
    if ausfuehrung == "open":
        neu = ziel.shift(1).fillna(0.0)              # abends entschieden -> morgens gehandelt
        neu = neu.where(kurs_da).ffill().fillna(0.0)     # ohne Kurs kein Handel: Die Order wartet
        alt = neu.shift(1).fillna(0.0)
        luecke = (opn / close.ffill().shift(1) - 1).fillna(0.0)    # letzter Schluss -> Eroeffnung heute
        tagsueber = (close / opn - 1).fillna(0.0)           # Eroeffnung -> Schluss
        brutto = (1 + (alt * luecke).sum(axis=1)) * (1 + (neu * tagsueber).sum(axis=1)) - 1
    elif ausfuehrung == "close":
        # Gehandelt wird zum Schluss des Tages, an dem entschieden wurde. Hat der Markt an dem Tag keinen
        # Kurs, wartet die Order auf den naechsten Schluss: erst die Tage ohne Kurs ausblenden, DANN verschieben.
        neu = ziel.where(kurs_da).ffill().fillna(0.0).shift(1).fillna(0.0)
        alt = neu.shift(1).fillna(0.0)
        brutto = (neu * close.ffill().pct_change().fillna(0.0)).sum(axis=1)
    else:
        raise ValueError("ausfuehrung muss 'open' oder 'close' sein")

    umschichtung = (neu - alt).abs()
    anzahl_orders = (umschichtung > 1e-9).sum(axis=1)
    k = umschichtung.sum(axis=1) * kosten.satz()                       # Gebuehr %, Spread, Slippage
    k += anzahl_orders * kosten.gebuehr_fix / kosten.konto             # feste Gebuehren
    hebel = (neu.abs().sum(axis=1) - 1).clip(lower=0)
    k += hebel * kosten.finanzierung_pa / TAGE_PRO_JAHR                # Finanzierung
    k += (-neu.clip(upper=0)).sum(axis=1) * kosten.leihgebuehr_pa / TAGE_PRO_JAHR   # Leerverkauf

    if kosten.swap_pa:
        kalendertage = neu.index.to_series().diff().dt.total_seconds().div(86400).fillna(0)
        k += alt.abs().sum(axis=1) * kosten.swap_pa * kalendertage / 365
    return Simulation(renditen=brutto - k, brutto=brutto, kosten=k, gewichte=neu,
                      trades=int(anzahl_orders.sum()), orders_je_tag=anzahl_orders)


class Abweichungen(list):
    """Ergebnis eines Blick-in-die-Zukunft-Checks: die Liste der Abweichungen (leer = alles in Ordnung).
    verglichen = an so vielen Tagen wurde wirklich verglichen (steht im Bericht, statt nur 'OK')."""
    verglichen: int = 0


BLOCK_TAGE = 5                   # ein Block im Check = eine Handelswoche am Stueck


def stichproben_tage(n: int, stichproben: int, seed: int = 0) -> list[int]:
    """Welche Tage (als Position 0..n-1) ein Blick-in-die-Zukunft-Check vergleicht.

    Zufallstage aus den letzten drei Vierteln der Zeit (davor liegt fast nur Anlauf), und je 15 Stichproben
    ein Block von fuenf Handelstagen hintereinander. Die Bloecke braucht es, weil manche Fehler nur an
    bestimmten Wochentagen sichtbar sind: Wer Wochenwerte auf die Tage davor zuruecklegt, kennt am Montag
    schon den Freitag, am Freitag selbst faellt aber nichts auf. Der letzte Tag fehlt mit Absicht: Fuer
    ihn sind 'alle Daten' und 'Daten bis zu diesem Tag' dasselbe."""
    start, ende = n // 4, n - 1
    anzahl = min(stichproben, ende - start)
    if anzahl <= 0:
        return []
    rng = np.random.default_rng(seed)
    tage: set[int] = set()
    anfaenge = np.arange(start, max(start + 1, ende - BLOCK_TAGE + 1))
    for anfang in rng.choice(anfaenge, size=min(anzahl // 15, len(anfaenge)), replace=False):
        tage.update(range(int(anfang), min(int(anfang) + BLOCK_TAGE, ende)))
    rest = np.array([i for i in range(start, ende) if i not in tage])
    if anzahl > len(tage) and len(rest):
        tage.update(int(i) for i in rng.choice(rest, size=min(anzahl - len(tage), len(rest)), replace=False))
    return sorted(tage)


def _zeile_als_text(werte: np.ndarray, spalten) -> str:
    """Eine Zeile Gewichte fuer die Meldung: {'GLD': 1.0}, eine Luecke steht als 'Luecke' da."""
    return str({str(s): ("Luecke" if np.isnan(w) else round(float(w), 4)) for s, w in zip(spalten, werte)})


def pruefe_lookahead(strategie: Callable, daten: dict[str, pd.DataFrame], params: dict,
                     stichproben: int = 15, seed: int = 0) -> Abweichungen:
    """Findet 'Blick in die Zukunft' (Look-ahead-Bias), den haeufigsten Backtest-Fehler.

    Idee: Das Gewicht fuer Tag t muss gleich sein, egal ob die Strategie die
    GANZE Historie sieht oder nur die Daten bis t. Ist es anders, hat die Strategie
    Daten nach t benutzt. Rueckgabe: Liste der Abweichungen (leer = alles in Ordnung).

    Verglichen wird am Tag t zweierlei:
      1. Was die Regel an dem Tag SAGT (der rohe Wert). Eine Luecke gegen eine Zahl ist eine Abweichung:
         Mit den Daten bis t wusste die Regel noch nichts, mit den spaeteren Daten doch. So sieht der
         haeufigste Fehler aus, ein um einen Tag vorgezogenes Signal (shift(-1)): Mit allen Daten steht am
         Tag t schon der Wert von morgen, mit den Daten bis t steht dort eine Luecke.
      2. Was an dem Tag GILT (nach gewichte_fuellen: eine Luecke heisst halten). Das faengt den Fall, dass
         beide Male eine Luecke dasteht, die letzte Entscheidung davor aber verschieden ist.
    Vom 20.11.2026 nachmittags bis abends zaehlte nur Punkt 2. Ein vorgezogenes Signal fiel dann nur noch an
    den Tagen auf, an denen es gerade wechselt, und rutschte bei Regeln mit wenig Stichproben durch.
    Eine saubere Regel hat an Tag t in beiden Rechnungen denselben rohen Wert, auch dieselbe Luecke: Beide
    Vergleiche schlagen bei ihr nie an.

    Das ist eine STICHPROBE (welche Tage: siehe stichproben_tage). Ein Fehler, der nur an wenigen
    Tagen wirkt, kann durchrutschen: Aendert er das Gewicht an 5 % der Tage, uebersehen ihn 15
    Stichproben in fast der Haelfte der Faelle, 200 Stichproben praktisch nie. Die Regel-Pruefung
    (regeln_pruefen.py) nimmt deshalb 200 je Variante und jeden Tag andere (seed)."""
    voll_roh = strategie(daten, params)
    voll = gewichte_fuellen(voll_roh)                    # was am Tag t wirklich GILT
    index = voll.index
    fehler = Abweichungen()
    for i in stichproben_tage(len(index), stichproben, seed):
        datum = index[i]
        teil_roh = strategie(daten_bis(daten, datum), params)
        teil = gewichte_fuellen(teil_roh)
        a_roh = voll_roh.loc[datum].to_numpy(dtype=float)
        b_roh = teil_roh.loc[datum].to_numpy(dtype=float)
        a, b = voll.loc[datum], teil.loc[datum]
        fehler.verglichen += 1
        if not np.allclose(a_roh, b_roh, atol=1e-9, equal_nan=True):
            fehler.append(f"{datum.date()}: mit allen Daten {_zeile_als_text(a_roh, voll_roh.columns)}, "
                          f"nur bis zu diesem Tag {_zeile_als_text(b_roh, teil_roh.columns)}")
        elif not np.allclose(a.values, b.values, atol=1e-9):
            fehler.append(f"{datum.date()}: an dem Tag gilt mit allen Daten {a.round(4).to_dict()}, "
                          f"nur bis zu diesem Tag {b.round(4).to_dict()} (die letzte Entscheidung davor ist anders)")
    return fehler


def pruefe_bau(bauen: Callable, stichproben: int = 8, seed: int = 0, toleranz: float = 1e-9) -> list[str]:
    """Wie pruefe_lookahead(), aber fuer Merkmale, die VOR der Pruefung aus Rohdaten gebaut werden
    (z. B. ein Index aus Nachrichten oder Wirtschaftszahlen). So ein Merkmal steckt fertig in der
    Strategie-Funktion. pruefe_lookahead() kuerzt nur die Kurse und saehe einen Fehler beim Bauen nicht.

      bauen(None) -> das Merkmal je Handelstag, so wie die Strategie es benutzt (Series oder DataFrame)
      bauen(t)    -> dasselbe, neu gebaut NUR aus den Rohdaten, die am Abend von Handelstag t bekannt waren
    Am Tag t muessen beide gleich sein. Rueckgabe: Liste der Abweichungen (leer = alles in Ordnung)."""
    voll = bauen(None)
    gueltig = voll.dropna(how="all").index if isinstance(voll, pd.DataFrame) else voll.dropna().index
    if len(gueltig) < 4:
        return ["Merkmal hat fast keine Werte - nichts zu pruefen"]
    rng = np.random.default_rng(seed)
    kandidaten = sorted(rng.choice(np.arange(len(gueltig) // 4, len(gueltig)),
                                   size=min(stichproben, len(gueltig) // 2), replace=False))
    fehler = []
    for i in kandidaten:
        t = gueltig[i]
        teil = bauen(t)
        a = np.atleast_1d(np.asarray(voll.loc[t], dtype=float))
        b = np.atleast_1d(np.asarray(teil.loc[t], dtype=float)) if t in teil.index else np.full_like(a, np.nan)
        gleich = np.array_equal(np.isnan(a), np.isnan(b)) and np.allclose(
            np.nan_to_num(a), np.nan_to_num(b), atol=toleranz)
        if not gleich:
            fehler.append(f"{t.date()}: Merkmal aus allen Rohdaten {np.round(a, 4)}, "
                          f"aus den Rohdaten von damals {np.round(b, 4)}")
    return fehler


# --- Was eine Strategie bei sich traegt -----------------------------------------------------------------
# pruefe_lookahead() kuerzt nur 'daten'. Alles, was eine Strategie sonst bei sich hat, bleibt dabei gleich,
# auch wenn es aus der ganzen Historie gebaut wurde. Deshalb fragt der Melder hier nicht "Sieht das wie Daten
# aus?", sondern umgekehrt: "Ist das sicher nur eine Einstellung?" Was das nicht ist, wird gemeldet.
MAX_EINTRAEGE = 20           # mehr Zahlen in einer Liste, einem dict oder einer numpy-Reihe sind keine Einstellung
MAX_ZEITPUNKTE = 3           # mehr Tage auch nicht: Anfang und Ende sind Einstellungen, eine Liste von Tagen nicht
MAX_TEXTE = 250              # mehr Texte in einer Liste oder einem dict auch nicht (etwa ein Jahr Tageswerte)
MAX_TEXT = 1000              # laengerer Text kann eine eingepackte Tabelle sein
MAX_TEILE = 50_000           # mehr schaut sich die Suche nicht an: Dann gilt "nicht durchschaubar"

_PYTHON_ORDNER = {Path(sysconfig.get_paths()[k]) for k in ("stdlib", "platstdlib")}
_PROJEKT_ORDNER = Path(__file__).resolve().parent
# Einzelne Werte sind Einstellungen, keine Daten
_EINFACH = (type(None), bool, numbers.Number, np.generic, np.dtype, enum.Enum, PurePath, dt.date, dt.time,
            dt.timedelta, dt.tzinfo, pd.Period, pd.offsets.BaseOffset, pd.api.extensions.ExtensionDtype,
            type(pd.NaT), type(pd.NA), re.Pattern, range, slice, type(Ellipsis), type(NotImplemented),
            types.GenericAlias, types.UnionType)
# Bausteine von Python, an denen keine Daten haengen (Typ-Angaben, Protokoll, Sperren)
_HARMLOSE_MODULE = {"typing", "abc", "_abc", "logging", "threading", "_thread", "operator", "weakref", "_weakref",
                    "_weakrefset"}
# Ueber diese Bibliotheken liest eigener Code Dateien (siehe dateien_beobachten)
# (contextlib und functools lesen selbst nichts, stehen aber oft zwischen eigenem Code und einem Leser)
_LESER = {"pandas", "numpy", "json", "pickle", "csv", "pathlib", "io", "_io", "codecs", "gzip", "bz2", "lzma",
          "zipfile", "tarfile", "tomllib", "configparser", "joblib", "scipy", "xml", "shelve", "dbm", "sqlalchemy",
          "fsspec", "fastparquet", "openpyxl", "xlrd", "pyxlsb", "odf", "python_calamine", "contextlib", "functools"}


# Ordner von Linux und macOS, in denen niemand ein Merkmal ablegt ...
_LINUX_ORDNER = [Path(o) for o in ("/proc", "/sys", "/dev", "/etc", "/usr/share", "/usr/lib", "/usr/local/share",
                                   "/var/db/timezone")]
# ... ausser diesen: Dort kann jedes Programm schreiben (Speicher im Arbeitsspeicher), also auch ein Merkmal ablegen
_GETEILTE_ORDNER = [Path(o) for o in ("/dev/shm", "/run/shm")]
_WINDOWS = os.name == "nt"


def _system_ordner(betriebssystem: str = os.name, systemroot: str | None = os.environ.get("SystemRoot")) -> list[Path]:
    """Ordner, in denen niemand ein Merkmal ablegt: das System und die Zeitzonen (die liest Python ohne eigenen
    Aufrufer in der Kette, es saehe sonst aus wie ein Zugriff der Regel). Unter Linux und macOS sind das die
    _LINUX_ORDNER, unter Windows der Windows-Ordner. Wie unter Windows ein Pfad von Linux zaehlt
    (/sys/fs/cgroup/cpu.max), regelt _datei_einer_bibliothek()."""
    ordner = [Path(o) for o in zoneinfo.TZPATH]
    if betriebssystem == "posix":
        ordner = [*_LINUX_ORDNER, *ordner]
    elif betriebssystem == "nt" and systemroot:
        ordner.append(Path(systemroot))
    return ordner


_SYSTEM_ORDNER = _system_ordner()
# Tage als Text, in den ueblichen Schreibweisen: 2020-03-09, 2020/03/09, 09.03.2020, 09.03.20, 03/09/2020,
# 9. Maerz 2020, 09 Mar 2020, Mar 9, 2020, Mar 2020, 2020Q1, 2020-W12. Acht Ziffern am Stueck (20200309) zaehlen
# schon als Zahl.
_MONAT = r"(jan|feb|m[a\u00e4]r|mrz|apr|ma[iy]|jun|jul|aug|sep|o[ck]t|nov|de[cz])[a-z\u00e4]*\.?"
_DATUM_TEXT = re.compile(r"\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
                         r"|\d{1,2}\.?[\s-]*" + _MONAT + r"[\s-]*\d{2,4}|" + _MONAT + r"\s*(\d{1,2},?\s*)?\d{4}"
                         r"|\d{4}[-/ ]?(q[1-4]|w\d{1,2}|kw\s*\d{1,2}))", re.IGNORECASE)
_ZAHL_TEXT = re.compile(r"\s*[+-]?(\d+([.,]\d*)?|[.,]\d+)([eE][+-]?\d+)?\s*%?\s*$")


def datenstand(daten: dict[str, pd.DataFrame]) -> str:
    """Fingerabdruck von Kursdaten. Er aendert sich, sobald ein Tag fehlt oder eine einzige Zahl anders ist."""
    h = hashlib.sha256()
    for name in sorted(daten):
        tabelle = daten[name]
        h.update(f"{name}|{len(tabelle)}|{list(tabelle.columns)}|".encode())
        h.update(pd.util.hash_pandas_object(tabelle, index=True).values.tobytes())
    return h.hexdigest()


def _inhalt_als_text(x) -> str:
    """Ein Text, der den INHALT von x genau beschreibt (fuer den Schluessel in Gedaechtnis.hole).
    Tabellen und Reihen gehen als Pruefsumme ueber alle Werte ein. Vorher stand dort ihr gedruckter Text, und
    den kuerzt Python bei langen Reihen mit Punkten ab: Zwei Reihen, die sich nur in der Mitte unterschieden,
    bekamen denselben Schluessel (Fund der kleinen Gegenpruefung, 20.11.2026)."""
    if x is None or isinstance(x, (bool, int, float, str)):
        return json.dumps(x)
    if isinstance(x, np.generic):
        return _inhalt_als_text(x.item()) if not isinstance(x, (np.datetime64, np.timedelta64)) else f"numpy:{x!r}"
    if isinstance(x, (pd.Series, pd.DataFrame, pd.Index)):
        h = hashlib.sha256(pd.util.hash_pandas_object(x, index=True).values.tobytes())
        h.update(repr((type(x).__name__, x.shape, [str(c) for c in getattr(x, "columns", [])],
                       str(getattr(x, "name", None)))).encode())
        return f"pandas:{h.hexdigest()}"
    if isinstance(x, np.ndarray):
        if x.dtype == object:
            return f"numpy:{x.shape}:{_inhalt_als_text(x.tolist())}"
        return f"numpy:{x.dtype}:{x.shape}:{hashlib.sha256(np.ascontiguousarray(x).tobytes()).hexdigest()}"
    if isinstance(x, cabc.Mapping):
        return "{" + ",".join(sorted(f"{_inhalt_als_text(k)}:{_inhalt_als_text(w)}" for k, w in x.items())) + "}"
    if isinstance(x, (list, tuple)):
        return ("[" if isinstance(x, list) else "(") + ",".join(_inhalt_als_text(w) for w in x) + "]"
    if isinstance(x, (set, frozenset)):
        return "set(" + ",".join(sorted(_inhalt_als_text(w) for w in x)) + ")"
    if isinstance(x, (dt.date, dt.time, dt.timedelta, PurePath, enum.Enum, bytes, range, pd.Period)):
        return f"{type(x).__name__}:{x!r}"
    if is_dataclass(x) and not isinstance(x, type):          # z. B. ein KostenModell: Name und alle Felder
        return f"{type(x).__qualname__}:" + _inhalt_als_text({f.name: getattr(x, f.name) for f in fields(x)})
    raise TypeError(f"Gedaechtnis.hole: Aus {type(x).__name__} im Zusatz laesst sich kein verlaesslicher Schluessel "
                    "bilden. Erlaubt sind Zahlen, Texte, Tage, Listen und dicts davon, Tabellen und Reihen.")


class Gedaechtnis:
    """Zwischenspeicher fuer Strategien, die lange rechnen: merkt sich ein Ergebnis je DATENSTAND.

    Den Schluessel rechnet hole() selbst aus dem Inhalt der Daten (datenstand). Kuerzt der Blick-in-die-
    Zukunft-Check die Kurse, ist das ein anderer Datenstand, und es wird neu gerechnet. Der Check bleibt also
    scharf. Deshalb ist das der einzige Zwischenspeicher, den fertige_daten() durchlaesst. Ein selbst gebautes
    dict oder lru_cache kann nach etwas anderem sortiert sein (zum Beispiel nur nach dem Ticker) und liefert
    dann fuer gekuerzte Kurse das Ergebnis aus allen Kursen. Der Check saehe keinen Unterschied."""

    def __init__(self, hoechstens: int = 12):
        self.hoechstens = hoechstens             # so viele Datenstaende bleiben liegen, dann wird geleert
        self._inhalt: dict = {}

    def hole(self, daten: dict[str, pd.DataFrame], zusatz, rechnen: Callable[[], object]):
        """Das Ergebnis fuer genau diese Daten und diesen Zusatz (z. B. die Parameter). Fehlt es, liefert
        rechnen() es - eine Funktion ohne Eingaben - und es wird gemerkt.
        Zurueck kommt immer eine KOPIE. Sonst koennte die Strategie das gemerkte Ergebnis an Ort und Stelle
        aendern (gewichte *= 0.5), und der naechste Aufruf mit denselben Daten bekaeme etwas anderes."""
        schluessel = (datenstand(daten), _inhalt_als_text(zusatz))
        if schluessel not in self._inhalt:
            if len(self._inhalt) >= self.hoechstens:
                self._inhalt.clear()
            self._inhalt[schluessel] = rechnen()
        try:
            return copy.deepcopy(self._inhalt[schluessel])
        except Exception as ex:                              # z. B. ein Erzeuger oder eine offene Datei im Ergebnis
            raise TypeError("Gedaechtnis.hole: Das Ergebnis laesst sich nicht kopieren. Merken laesst sich nur, "
                            f"was sich kopieren laesst (Tabellen, Zahlen, Listen und dicts davon): {ex}") from ex

    def clear(self) -> None:
        self._inhalt.clear()

    def __len__(self) -> int:
        return len(self._inhalt)


def _aus_bibliothek(modulname: str | None) -> bool:
    """Gehoert ein Modul zu Python selbst oder zu einem installierten Paket (numpy, pandas, sklearn ...)?
    Alles andere ist eigener Code: die Dateien dieses Projekts, Tests, ein Skript, die Konsole."""
    if not modulname or modulname == "__main__":
        return False
    datei = getattr(sys.modules.get(modulname), "__file__", None)
    if not datei:                                            # eingebaut (math, sys) oder zur Laufzeit erzeugt
        return modulname.split(".")[0] in sys.stdlib_module_names
    pfad = Path(datei)
    if "site-packages" in pfad.parts or "dist-packages" in pfad.parts:
        return True
    if any(pfad.is_relative_to(ordner) for ordner in _PYTHON_ORDNER):
        return True
    # Python aus einem Archiv (python313.zip): am Namen erkennen - ausser die Datei liegt im Projekt
    return modulname.split(".")[0] in sys.stdlib_module_names and not pfad.is_relative_to(_PROJEKT_ORDNER)


def _gelesene_namen(code: types.CodeType) -> set[str]:
    """Alle Namen, die ein Stueck Code anspricht, auch in Funktionen, die darin stehen."""
    namen = set(code.co_names)
    for k in code.co_consts:
        if isinstance(k, types.CodeType):
            namen |= _gelesene_namen(k)
    return namen


def _mitgebracht(funktion: types.FunctionType) -> list[tuple[str, object]]:
    """Alles, was eine eigene Funktion bei sich traegt oder beim Rechnen anspricht, jeweils mit Namen:
    Variablen aus der Funktion, die sie gebaut hat (closure), Vorgabewerte, angehaengte Eigenschaften und
    die Variablen ihres Moduls, die ihr Code beim Namen nennt (auch die eigener Module: v.KOSTEN)."""
    code, teile = funktion.__code__, []
    for name, zelle in zip(code.co_freevars, funktion.__closure__ or ()):
        try:
            teile.append((f"Variable '{name}'", zelle.cell_contents))
        except ValueError:                                   # leere Zelle
            pass
    teile += [("Vorgabewert", w) for w in funktion.__defaults__ or ()]
    teile += [(f"Vorgabewert '{k}'", w) for k, w in (funktion.__kwdefaults__ or {}).items()]
    teile += [(f"Eigenschaft '{k}'", w) for k, w in vars(funktion).items()]
    welt, namen = funktion.__globals__, sorted(_gelesene_namen(code))
    # Die eigenen Module, die der Code anspricht. Auch die in Unterordnern (paket.modul.MERKMAL) und die, die
    # erst in der Funktion importiert werden: Vorher fand die Suche nur Module, deren Name ohne Punkt in
    # sys.modules steht, und ein Merkmal in alternativ/irgendwas.py blieb unsichtbar (Fund vom 20.11.2026).
    raeume, offen = [welt], [welt]

    def merke(modul) -> None:
        if inspect.ismodule(modul) and not _aus_bibliothek(modul.__name__) and not any(
                vars(modul) is r for r in raeume):
            raeume.append(vars(modul))
            offen.append(vars(modul))
    for _, wert in teile:                                    # ein Modul als Vorgabewert oder in der closure
        merke(wert)
    for name in namen:
        merke(sys.modules.get(name))                         # "import paket.modul": der Name mit Punkt
    while offen:
        raum = offen.pop()
        # __package__ ist der Ordner eines Moduls: Dort sucht "from . import merkmale" (auch in der Funktion)
        pakete = {p for p in (raum.get("__name__"), raum.get("__package__")) if isinstance(p, str) and p}
        for name in namen:
            merke(raum.get(name))                            # ein Modul als Variable oder als Teil eines Pakets
            for paket in pakete:
                merke(sys.modules.get(f"{paket}.{name}"))    # Untermodul, das (noch) nicht am Paket haengt
    for raum in raeume:
        teile += [(f"Modul-Variable '{name}' ({raum.get('__name__', '?')})", raum[name])
                  for name in namen if name in raum and not name.startswith("__")]
    return teile


def _eigener_zustand(x) -> list[tuple[str, object]]:
    """Was ein eigenes Objekt haelt: seine Eigenschaften, auch die in __slots__, und seine Klasse."""
    teile = [(f"Eigenschaft '{k}'", w) for k, w in getattr(x, "__dict__", {}).items()]
    for klasse in type(x).__mro__:
        schlitze = vars(klasse).get("__slots__", ())
        for name in (schlitze,) if isinstance(schlitze, str) else schlitze:
            if name not in ("__dict__", "__weakref__") and hasattr(x, name):
                teile.append((f"Eigenschaft '{name}'", getattr(x, name)))
    return teile + [("Klasse", type(x))]


def _ist_zeitpunkt(x) -> bool:
    return isinstance(x, (dt.date, np.datetime64, pd.Period)) or (isinstance(x, str) and bool(_DATUM_TEXT.match(x)))


def _ist_zahl(x) -> bool:
    """Zahlen, auch als Text geschrieben ('1.25'). Ja/Nein-Werte zaehlen nicht."""
    if isinstance(x, bool):
        return False
    return isinstance(x, (numbers.Number, np.number)) or (isinstance(x, str) and bool(_ZAHL_TEXT.match(x)))


def _ist_behaelter(x) -> bool:
    return isinstance(x, (cabc.Mapping, cabc.Set, cabc.Sequence)) and not isinstance(
        x, (str, bytes, bytearray, memoryview, range))


def _ist_code(x) -> bool:
    """Funktionen, Klassen und Module: An ihnen wird weitergesucht, sie zaehlen aber nicht als Eintrag."""
    return inspect.isroutine(x) or inspect.isclass(x) or inspect.ismodule(x) or isinstance(
        x, (np.ufunc, functools.partial, staticmethod, classmethod, property))


def _liefert_bibliothek_mit(x) -> bool:
    """Steht genau dieses Objekt in einem Modul der Bibliothek selbst (scipy.stats.norm, typing.Callable)?
    Dann hat es die Bibliothek mitgebracht und niemand hat es aus Kursen oder Zahlen gebaut."""
    for name, modul in list(sys.modules.items()):
        if modul is not None and _aus_bibliothek(name):
            try:
                if any(w is x for w in vars(modul).values()):
                    return True
            except (TypeError, RuntimeError):                # Modul ohne __dict__ oder gerade im Umbau
                continue
    return False


def _behaelter_blaetter(x, grenze: int) -> tuple[dict[str, int], list, bool]:
    """Ein dict, eine Liste, ein Tupel oder ein set auspacken, auch ineinander gesteckt.
    Rueckgabe: (Zaehler, was sonst darin steckt, vollstaendig?). Gezaehlt werden 'zahlen', 'zeitpunkte',
    'ja_nein' (True/False) und 'texte' (Text, der weder Zahl noch Tag ist: Ticker, Namen). Ein Text ueber
    MAX_TEXT Zeichen kommt zu dem, "was sonst darin steckt": Er kann eine eingepackte Tabelle sein.
    Texte und Ja/Nein-Werte zaehlten bis zum 20.11.2026 gar nicht. Ein Signal je Tag als Liste von 3000
    True/False oder von 3000 Woertern galt damit als Einstellung (Fund der kleinen Gegenpruefung)."""
    n = {"zahlen": 0, "zeitpunkte": 0, "ja_nein": 0, "texte": 0}
    gezaehlt, rest, stapel, gesehen = 0, [], [x], {id(x)}
    while stapel:
        b = stapel.pop()
        for w in ([*b.keys(), *b.values()] if isinstance(b, cabc.Mapping) else list(b)):
            gezaehlt += 1
            if gezaehlt > grenze:
                return n, rest, False
            if isinstance(w, (str, bytes)) and len(w) > MAX_TEXT:
                rest.append(w)                               # ein langer Text wird einzeln angeschaut
            elif _ist_zeitpunkt(w):
                n["zeitpunkte"] += 1
            elif isinstance(w, (bool, np.bool_)):
                n["ja_nein"] += 1
            elif _ist_zahl(w):
                n["zahlen"] += 1
            elif isinstance(w, (str, bytes)):
                n["texte"] += 1
            elif _ist_behaelter(w):
                if id(w) not in gesehen:
                    gesehen.add(id(w))
                    stapel.append(w)
            elif w is not None:
                rest.append(w)
    return n, rest, True


def fertige_daten(funktion, hoechstens: int = 5) -> list[str]:
    """Was bringt eine Strategie mit, das mehr ist als eine Einstellung? Rueckgabe: Liste der Fundstellen
    (leer = nichts gefunden), hoechstens so viele wie verlangt.

    Dann kann pruefe_lookahead() sie nicht vollstaendig pruefen (siehe pruefe_bau). Durchgelassen werden:
    einzelne Zahlen, Texte und Tage; kurze Listen und dicts davon (bis MAX_EINTRAEGE Zahlen, bis MAX_EINTRAEGE
    Ja/Nein-Werte, bis MAX_ZEITPUNKTE Tage und bis MAX_TEXTE Texte wie Ticker oder Namen); eigene Funktionen
    und eigene Objekte, wenn an ihnen wieder nur so etwas haengt; ein Gedaechtnis (siehe dort). Gemeldet wird
    alles andere: Tabellen und Reihen von pandas, laengere Reihen von Zahlen, Ja/Nein-Werten oder Texten,
    Listen von Tagen (auch als Text geschrieben), Objekte aus Bibliotheken (zum Beispiel ein gelerntes Modell
    von sklearn), Erzeuger (Generatoren) und Zwischenspeicher (lru_cache).

    Gesucht wird in dem, was die Funktion bei sich traegt (closure, Vorgabewerte, Eigenschaften, bei Objekten
    auch __slots__ und die Klasse), und in den Variablen ihres Moduls, die ihr Code beim Namen nennt. Das
    geht ueber eigene Hilfsfunktionen und eigene Module hinweg, auch in Unterordnern. Funktionen aus
    Bibliotheken gelten als Code. Haengt so eine Funktion an einem Objekt (merkmal.get, tage.__contains__),
    wird an diesem Objekt weitergesucht.
    Am besten NACH einem Aufruf der Strategie fragen: Dann ist auch sichtbar, was sie sich beim Rechnen merkt.
    Der Melder unterscheidet nicht zwischen der Eigenschaft x.index und einer Variablen index im selben
    Modul: Traegt die Variable Daten, meldet er sie, auch wenn die Funktion nur x.index benutzt.

    Was der Melder NICHT sieht:
      - ein kleines gelerntes Modell aus wenigen Zahlen: 5 Koeffizienten sehen aus wie 5 Gewichte,
      - was die Strategie erst beim Rechnen holt: aus einer Datenbank oder dem Internet. Dateien, die sie
        beim Rechnen liest, findet dateien_beobachten(),
      - was jemand absichtlich versteckt. Das Netz ist fuer Versehen gebaut, nicht gegen Tricks."""
    funde: list[str] = []
    gesehen: dict[int, object] = {}                          # das Objekt festhalten: Python vergibt ids neu
    offen = collections.deque([("Strategie", funktion)])

    def weiter(pfad: str, teile) -> None:
        offen.extend((f"{pfad} > {name}", w) for name, w in teile)

    while offen and len(funde) < hoechstens:
        pfad, x = offen.popleft()
        if isinstance(x, (str, bytes, bytearray, memoryview)):
            if len(x) > MAX_TEXT:
                funde.append(f"{pfad}: Text mit {len(x)} Zeichen (kann eine eingepackte Tabelle sein)")
            continue
        if isinstance(x, (*_EINFACH, Gedaechtnis)) or inspect.ismodule(x) or id(x) in gesehen:
            continue
        gesehen[id(x)] = x
        if len(gesehen) > MAX_TEILE:
            funde.append(f"mehr als {MAX_TEILE} Teile: Das laesst sich nicht mehr durchschauen")
            break
        if isinstance(x, (pd.Series, pd.DataFrame, pd.Index)):
            if len(x) > 0:
                funde.append(f"{pfad}: {type(x).__name__} von pandas mit {len(x)} Zeilen")
        elif isinstance(x, np.ndarray):
            if x.size > MAX_EINTRAEGE:
                funde.append(f"{pfad}: Zahlenreihe von numpy mit {x.size} Werten (mehr als {MAX_EINTRAEGE})")
            elif x.dtype.kind == "M" and x.size > MAX_ZEITPUNKTE:
                funde.append(f"{pfad}: Reihe von numpy mit {x.size} Zeitpunkten (mehr als {MAX_ZEITPUNKTE}: Eine "
                             f"Liste von Tagen ist keine Einstellung)")
            elif x.dtype == object or x.dtype.kind in "US":
                weiter(pfad, [("Inhalt", x.tolist())])       # wie eine Liste zaehlen: Tage, Texte, Objekte
        elif _ist_behaelter(x):
            n, rest, ganz = _behaelter_blaetter(x, MAX_TEILE)
            objekte = sum(1 for w in rest if not _ist_code(w))
            art = f"{type(x).__name__} mit {len(x)} Eintraegen"
            if not ganz:
                funde.append(f"{pfad}: {art}, zu gross zum Durchsuchen")
            elif n["zeitpunkte"] > MAX_ZEITPUNKTE:
                funde.append(f"{pfad}: {art}, darin {n['zeitpunkte']} Zeitpunkte (mehr als {MAX_ZEITPUNKTE}: Eine "
                             f"Liste von Tagen ist keine Einstellung)")
            elif n["zahlen"] + objekte > MAX_EINTRAEGE:
                funde.append(f"{pfad}: {art}, darin {n['zahlen'] + objekte} Zahlen oder Objekte "
                             f"(mehr als {MAX_EINTRAEGE})")
            elif n["ja_nein"] > MAX_EINTRAEGE:
                funde.append(f"{pfad}: {art}, darin {n['ja_nein']} Ja/Nein-Werte (mehr als {MAX_EINTRAEGE}: Das "
                             f"kann ein Signal je Tag sein)")
            elif n["texte"] > MAX_TEXTE:
                funde.append(f"{pfad}: {art}, darin {n['texte']} Texte (mehr als {MAX_TEXTE}: Das kann ein "
                             f"Merkmal je Tag sein)")
            else:
                weiter(pfad, (("Inhalt", w) for w in rest))
        elif isinstance(x, cabc.Iterator) or inspect.isgenerator(x) or inspect.iscoroutine(x):
            funde.append(f"{pfad}: {type(x).__name__} (ein Erzeuger: Was er noch liefert, sieht man ihm nicht an)")
        elif isinstance(x, functools.partial):
            weiter(pfad, [("Funktion", x.func), *(("fester Wert", w) for w in x.args),
                          *((f"fester Wert '{k}'", w) for k, w in x.keywords.items())])
        elif isinstance(x, functools._lru_cache_wrapper):
            kern = inspect.unwrap(x)
            if not _aus_bibliothek(getattr(kern, "__module__", None)):
                funde.append(f"{pfad}: Zwischenspeicher (lru_cache um {getattr(kern, '__name__', '?')}). Er merkt "
                             f"sich Ergebnisse frueherer Aufrufe, der Check wird damit blind. Erlaubt ist nur "
                             f"validierung.Gedaechtnis")
        elif isinstance(x, (staticmethod, classmethod)):
            weiter(pfad, [("Funktion", x.__func__)])
        elif isinstance(x, property):
            weiter(pfad, [("Funktion", f) for f in (x.fget, x.fset, x.fdel) if f is not None])
        elif isinstance(x, functools.cached_property):
            weiter(pfad, [("Funktion", x.func)])
        elif isinstance(x, types.MethodType):
            weiter(pfad, [("Objekt der Methode", x.__self__), ("Funktion", x.__func__)])
        elif isinstance(x, types.FunctionType):
            if not _aus_bibliothek(x.__globals__.get("__name__", x.__module__)):
                weiter(pfad, _mitgebracht(x))
        elif isinstance(x, type):
            if not _aus_bibliothek(x.__module__):            # eigene Klasse: alles, was an ihr haengt
                # Namen wie __doc__ oder __dataclass_fields__ legt Python selbst an: Dort zaehlen nur Funktionen
                weiter(pfad, [(f"Klassen-Eigenschaft '{k}'", w) for klasse in x.__mro__
                              if not _aus_bibliothek(klasse.__module__) for k, w in vars(klasse).items()
                              if _ist_code(w) or not (k.startswith("__") and k.endswith("__"))])
        elif inspect.isroutine(x) or isinstance(x, np.ufunc):
            # Funktion aus einer Bibliothek oder von Python: Code. Haengt sie an einem Objekt (vorab geholt wie
            # nachschlagen = merkmal.get oder ist_guter_tag = tage.__contains__), dann zaehlt dieses Objekt
            selbst = getattr(x, "__self__", None)
            if selbst is not None:
                weiter(pfad, [("Objekt der Methode", selbst)])
        elif isinstance(x, types.SimpleNamespace):
            weiter(pfad, [(f"Eigenschaft '{k}'", w) for k, w in vars(x).items()])
        elif not _aus_bibliothek(type(x).__module__):
            weiter(pfad, _eigener_zustand(x))
        elif type(x).__module__.split(".")[0] not in _HARMLOSE_MODULE and not _liefert_bibliothek_mit(x):
            funde.append(f"{pfad}: Objekt aus einer Bibliothek ({type(x).__module__}.{type(x).__qualname__}). "
                         f"Es kann ein gelerntes Modell oder eine Tabelle sein")
    return funde


def traegt_fertige_daten(funktion) -> bool:
    """Bringt eine Strategie-Funktion mehr mit als Einstellungen? Kurzform von fertige_daten()."""
    return bool(fertige_daten(funktion, hoechstens=1))


_BEOBACHTER: list[list[str]] = []    # die Listen der gerade offenen Bloecke von dateien_beobachten()
_HAKEN: list[bool] = []              # [] = noch nicht versucht, [True] = der Haken haengt, [False] = geht nicht


def _datei_einer_bibliothek(datei: str) -> bool:
    """Liegt die Datei in Python selbst, in einem installierten Paket oder im System (/proc, /sys ...)?
    Solche Dateien liest eine Bibliothek fuer sich selbst, niemand hat dort ein Merkmal abgelegt.
    Nicht dazu gehoert /dev/shm: Dort kann jedes Programm schreiben (auch joblib.Memory), also auch ein Merkmal.

    Unter Windows fragen Bibliotheken auch nach Dateien von Linux: pandas ab 3.1 versucht beim ersten read_csv,
    /sys/fs/cgroup/cpu.max zu oeffnen. Die Datei fehlt dort, Python meldet den Versuch aber trotzdem. Bis zum
    22.11.2026 zaehlte er auf dem Laptop als Lesen der Regel (Fund vom Laptop, ein Test scheiterte nur dort).
    Seitdem gilt so ein Pfad unter Windows als System, wenn dort nichts liegt. Liegt dort etwas, zaehlt er weiter:
    /dev/merkmal.csv ist unter Windows C:\\dev\\merkmal.csv, und C:\\dev ist ein ueblicher Ordner fuer Code."""
    pfad = Path(datei)
    if "site-packages" in pfad.parts or "dist-packages" in pfad.parts:
        return True
    if any(pfad.is_relative_to(ordner) for ordner in _PYTHON_ORDNER):
        return True                                          # auch ein Python, das selbst in /dev/shm liegt
    if any(pfad.is_relative_to(ordner) for ordner in _GETEILTE_ORDNER):
        return False
    if any(pfad.is_relative_to(ordner) for ordner in _SYSTEM_ORDNER):
        return True
    return _WINDOWS and any(pfad.is_relative_to(o) for o in _LINUX_ORDNER) and not os.path.lexists(datei)


def _eigener_code_liest(rahmen) -> bool:
    """Die Kette der Aufrufer hochgehen: Hat EIGENER Code geoeffnet, direkt oder ueber einen Leser?"""
    while rahmen is not None:
        modul = rahmen.f_globals.get("__name__", "")
        if not _aus_bibliothek(modul):
            return True
        if modul.split(".")[0] not in _LESER:
            return False                                     # eine Bibliothek liest fuer sich selbst
        rahmen = rahmen.f_back
    return False


def _datei_haken(ereignis: str, args: tuple) -> None:
    """Python ruft diesen Haken bei jedem Oeffnen einer Datei (sys.addaudithook), egal ueber welchen Weg:
    open, io.open, os.open, numpy, joblib. Ausserhalb eines Blocks von dateien_beobachten() tut er nichts."""
    if not _BEOBACHTER or ereignis not in ("open", "sqlite3.connect"):
        return
    try:
        datei = args[0]
        if not isinstance(datei, (str, bytes, os.PathLike)):
            return                                           # eine Nummer: Die Datei war schon offen
        if ereignis == "open":
            art = args[2] if len(args) > 2 and isinstance(args[2], int) else 0
            if art & 3 == os.O_WRONLY or art & os.O_TRUNC:
                return                                       # nur schreiben, oder der alte Inhalt wird geloescht
        text = os.fsdecode(datei)
        if text == ":memory:" or _datei_einer_bibliothek(text):
            return
        if _eigener_code_liest(sys._getframe(1)):
            for liste in _BEOBACHTER:
                liste.append(text)
    except Exception:                                        # ein Haken darf das Oeffnen nie stoeren
        pass


def _abmelden(liste: list) -> None:
    for i, offen in enumerate(_BEOBACHTER):
        if offen is liste:                                   # dieselbe Liste, nicht nur eine mit gleichem Inhalt
            del _BEOBACHTER[i]
            return


def _haken_setzen() -> bool:
    """Den Haken einmal je Programmlauf bei Python anmelden. Er laesst sich nicht wieder abmelden und kostet
    ausserhalb eines Blocks fast nichts. Rueckgabe False: Python laesst hier keinen zu."""
    if not _HAKEN:
        probe: list[str] = []
        try:
            sys.addaudithook(_datei_haken)
            _BEOBACHTER.append(probe)
            with open(__file__, "rb"):                       # diese Datei liest eigener Code: Der Haken muss sie sehen
                pass
        except Exception:
            pass
        finally:
            _abmelden(probe)
        _HAKEN.append(bool(probe))
    return _HAKEN[0]


@contextlib.contextmanager
def dateien_beobachten():
    """Merkt sich, welche Dateien eigener Code in diesem Block zum Lesen oeffnet.

    Wofuer: Eine Strategie, die beim Rechnen eine Datei liest (pd.read_csv("merkmal.csv")), traegt nichts
    bei sich. fertige_daten() findet sie nicht, und pruefe_lookahead() auch nicht: Die Datei bleibt gleich,
    wenn die Kurse gekuerzt werden. Gezaehlt wird, was eigener Code selbst oeffnet (open, os.open) oder ueber
    einen Leser liest: pandas, numpy, json, pickle, csv, pathlib, joblib, scipy und einige mehr (_LESER).
    "Lesen" heisst: Der alte Inhalt ist danach lesbar, also auch die Arten r+ und a+ und eine SQLite-Datei.
    Nicht gezaehlt wird, was eine Bibliothek fuer sich selbst liest (sklearn liest beim ersten Aufruf zum
    Beispiel Versionsnummern), und nichts aus den Ordnern von Python, der Pakete und des Systems.
    Nicht gesehen werden andere Datenbanken, das Internet, Leser, die an Python vorbei arbeiten (parquet ueber
    pyarrow, HDF5), und Bibliotheken, die nicht in _LESER stehen.

    Seit dem 20.11.2026 haengt der Beobachter an einem Haken von Python (sys.addaudithook). Vorher ersetzte
    er nur builtins.open, und np.loadtxt, np.genfromtxt, np.memmap, os.open und joblib.load gingen an ihm
    vorbei (Fund der kleinen Gegenpruefung). Laesst Python keinen Haken zu, gilt der alte Weg."""
    gelesen: list[str] = []
    if _haken_setzen():
        _BEOBACHTER.append(gelesen)
        try:
            yield gelesen
        finally:
            _abmelden(gelesen)
        return
    echt = builtins.open                                     # der alte Weg: nur was ueber open() laeuft

    def beobachtet(*args, **kwargs):
        datei = args[0] if args else kwargs.get("file")
        mode = args[1] if len(args) > 1 else kwargs.get("mode", "r")
        if (isinstance(datei, (str, bytes, os.PathLike)) and not set(str(mode)) & set("wax+")
                and not _datei_einer_bibliothek(os.fsdecode(datei)) and _eigener_code_liest(sys._getframe(1))):
            gelesen.append(os.fsdecode(datei))
        return echt(*args, **kwargs)

    builtins.open = io.open = beobachtet
    try:
        yield gelesen
    finally:
        builtins.open = io.open = echt


# ===========================================================================
# 16  Out-of-Sample Testing
# ===========================================================================
def teile_holdout(daten: dict[str, pd.DataFrame], anteil: float = 0.2):
    """Letzte 'anteil' der Zeit wegschliessen. Rueckgabe: (entwicklungs_daten, holdout_start).
    Alles Forschen (12, 13, 15, 19) passiert NUR mit entwicklungs_daten."""
    index = next(iter(daten.values())).index
    start = index[int(len(index) * (1 - anteil))]
    entwicklung = {t: df.loc[df.index < start] for t, df in daten.items()}
    return entwicklung, start


ERSETZEN_VERSUCHE = 5            # so oft wird das Ersetzen einer Datei versucht ...
ERSETZEN_PAUSE = 0.4             # ... mit so vielen Sekunden Pause dazwischen


def schreibe_sicher(pfad: str | Path, text: str) -> None:
    """Datei so schreiben, dass nie eine halbe Datei zurueckbleibt: erst in eine Nachbardatei,
    dann in einem Schritt umbenennen. Bricht das Programm mittendrin ab, bleibt die alte Datei heil.

    Unter Windows scheitert das Umbenennen, solange ein anderes Programm die Datei festhaelt (Virenscanner,
    OneDrive, ein Editor). Kurze Sperren gehen von selbst vorbei, deshalb wird es ein paar Mal versucht.
    Klappt es dann immer noch nicht, kommt eine Meldung, die sagt, was zu tun ist."""
    pfad = Path(pfad)
    neu = pfad.with_name(pfad.name + ".neu")
    neu.write_text(text, encoding="utf-8")
    for versuch in range(ERSETZEN_VERSUCHE):
        try:
            os.replace(neu, pfad)
            return
        except PermissionError as fehler:
            grund = fehler
            if versuch < ERSETZEN_VERSUCHE - 1:
                time.sleep(ERSETZEN_PAUSE)
    raise PermissionError(
        f"{pfad.name} laesst sich nicht ersetzen. Vermutlich haelt ein anderes Programm die Datei offen "
        f"(Editor, Excel, Virenscanner, OneDrive). Bitte dort schliessen und den Lauf wiederholen. "
        f"Die alte Datei ist unveraendert, der neue Inhalt liegt in {neu.name}.") from grund


def _fuer_json(wert):
    """Zahlen so umwandeln, dass sie in eine JSON-Datei passen: ja/nein bleibt ja/nein, ganze
    Zahlen bleiben ganz, Kommazahlen werden auf vier Stellen gerundet."""
    if isinstance(wert, (bool, np.bool_)):
        return bool(wert)
    if isinstance(wert, (int, np.integer)):
        return int(wert)
    if isinstance(wert, (float, np.floating)):
        return round(float(wert), 4)
    return wert


SPUR_SKALA = 10000               # die groesste Wochenbewegung einer Spur wird als diese Zahl gespeichert


def wochen_spur(renditen: pd.Series) -> dict:
    """Fingerabdruck dessen, was eine Regel TUT: ihre Wochenrenditen, kompakt zum Speichern.

    renditen: am besten die Tagesrenditen VOR Kosten (Simulation.brutto). Dann zeigt die Spur nur, wann die
    Regel wie stark im Markt war, und nicht, wie teuer das Handeln ist.
    Rueckgabe zum Beispiel {"ab": "2006-01-06", "wochen": "1200,-3400,0"}: der erste Freitag und je Woche die
    Rendite als ganze Zahl, gemessen an der groessten Wochenbewegung der Spur (die steht als +/-10000 da).
    Die Spur haengt damit nicht davon ab, WIE VIEL Geld die Regel einsetzt: Dieselbe Regel mit einem
    Hundertstel des Einsatzes hat dieselbe Spur. (Bis zum 20.11.2026 standen hier ganze Basispunkte nach
    Kosten. Bei sehr kleinem Einsatz blieben fast nur die festen Gebuehren uebrig, und dieselbe Regel sah
    wie eine andere Wette aus.)
    Zwei Regeln mit fast gleicher Spur sind dieselbe Wette, egal wie sie heissen (siehe gleichlauf).
    Der Tresor merkt sich die Spuren zu jedem Blick in den Holdout."""
    r = renditen.dropna()
    if r.empty:
        return {"ab": None, "wochen": ""}
    wochen = (1 + r).resample("W-FRI").prod() - 1
    groesste = float(wochen.abs().max())
    faktor = SPUR_SKALA / groesste if groesste > 0 else 0.0
    return {"ab": str(wochen.index[0].date()), "wochen": ",".join(str(int(round(x * faktor))) for x in wochen)}


def _spur_als_reihe(spur: dict | None) -> pd.Series | None:
    """Die gespeicherte Spur als Zahlenreihe - OHNE die Wochen bis einschliesslich der ersten Bewegung.
    Bis dahin hat die Regel noch nichts getan: Sie brauchte Anlauf (ein Durchschnitt ueber 200 Tage gibt
    200 Tage lang nichts) oder sie war draussen. Mitgezaehlt, liesse dieser Anlauf dieselbe Regel wie eine
    andere Wette aussehen, sobald ihre Kurse nur spaeter anfangen. Auch die Woche der ersten Bewegung faellt
    weg: Die Regel steigt dort oft mitten in der Woche ein und hat dann nur einen Teil der Woche erlebt."""
    try:
        werte = [int(x) for x in str(spur["wochen"]).split(",") if x.strip()]
        reihe = pd.Series(werte, index=pd.date_range(spur["ab"], periods=len(werte), freq="W-FRI"), dtype=float)
    except (KeyError, TypeError, ValueError):
        return None
    bewegt = reihe.to_numpy() != 0
    return reihe.iloc[int(bewegt.argmax()) + 1:] if bewegt.any() else reihe.iloc[:0]


GLEICHLAUF_MIN_WOCHEN = 104      # unter zwei gemeinsamen Jahren sagt der Vergleich zweier Spuren nichts


def gleichlauf(a: dict | None, b: dict | None, min_wochen: int = GLEICHLAUF_MIN_WOCHEN) -> float | None:
    """Wie gleich laufen zwei Spuren (wochen_spur)? Korrelation der Wochenrenditen im gemeinsamen Zeitraum:
    1.0 = dieselbe Wette, 0 = kein Zusammenhang. Verglichen wird erst ab der ersten Bewegung JEDER Spur
    (siehe _spur_als_reihe). Bewegt sich im gemeinsamen Zeitraum nur EINE der beiden, tun sie dort sichtbar
    Verschiedenes: 0.0. None = nicht vergleichbar: Eine Spur fehlt oder ist unlesbar, es gibt weniger als
    min_wochen gemeinsame Wochen, oder beide bewegen sich dort nie."""
    ra, rb = _spur_als_reihe(a), _spur_als_reihe(b)
    if ra is None or rb is None:
        return None
    gemeinsam = ra.index.intersection(rb.index)
    if len(gemeinsam) < min_wochen:
        return None
    x, y = ra.loc[gemeinsam], rb.loc[gemeinsam]
    still_x, still_y = x.std() == 0, y.std() == 0
    if still_x and still_y:
        return None
    if still_x or still_y:
        return 0.0
    return float(x.corr(y))


class HoldoutTresor:
    """Merkt sich in einer Datei, wie oft der Holdout schon angeschaut wurde.

    Der Holdout ist nur beim ERSTEN Blick ein ehrlicher Test. Wer danach die
    Strategie aendert und wieder schaut, optimiert auf den Holdout - dann ist er
    wertlos. Der Tresor verhindert das nicht technisch, macht es aber sichtbar."""

    def __init__(self, pfad: str | Path = "holdout_tresor.json"):
        self.pfad = Path(pfad)

    def _lesen(self) -> list[dict]:
        if self.pfad.exists():
            return json.loads(self.pfad.read_text(encoding="utf-8"))
        return []

    def bisherige_blicke(self) -> list[dict]:
        return self._lesen()

    def oeffnen(self, strategie_name: str, params: dict, holdout_start, ergebnis: dict,
                spuren: dict | None = None, maerkte: list | None = None) -> list[str]:
        """Eintrag schreiben. Rueckgabe: Warnungen (leer = erster, ehrlicher Blick).
        spuren: was die Regel auf den Entwicklungsdaten tut, je Variante ihres Gitters eine wochen_spur
        (Schluessel: die Parameter als Text). Daran erkennt man spaeter dieselbe Regel unter einem anderen
        Namen - auch dann, wenn der Walk-Forward inzwischen eine andere Variante waehlt.
        maerkte: was die Regel handelt. Laesst sich eine spaetere Regel nicht vergleichen (ihre Kurse fangen
        zu spaet an), bleibt der Holdout fuer denselben Markt lieber zu."""
        eintraege = self._lesen()
        fingerabdruck = hashlib.sha256(
            json.dumps([strategie_name, params], sort_keys=True, default=str).encode()).hexdigest()[:12]
        warnungen = []
        gleiche = [e for e in eintraege if e["fingerabdruck"] == fingerabdruck]
        if gleiche:
            warnungen.append(f"Genau diese Strategie wurde schon am {gleiche[0]['zeit']} auf dem Holdout "
                             f"getestet. Das Ergebnis ist dasselbe - schau nicht so oft hin.")
        elif eintraege:
            warnungen.append(f"Der Holdout wurde schon {len(eintraege)}x angeschaut (andere Strategien/Parameter). "
                             f"Er ist nicht mehr unberuehrt. Ehrlich waere: neue Daten abwarten (Paper Trading).")
        eintraege.append({
            "zeit": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "strategie": strategie_name, "params": params, "fingerabdruck": fingerabdruck,
            "holdout_start": str(holdout_start)[:10],
            "ergebnis": {k: _fuer_json(w) for k, w in ergebnis.items()},
            **({"spuren": spuren} if spuren is not None else {}),
            **({"maerkte": list(maerkte)} if maerkte is not None else {}),
        })
        schreibe_sicher(self.pfad, json.dumps(eintraege, indent=2, ensure_ascii=False))
        return warnungen

    def nachtragen(self, strategie_name: str, ergebnis: dict, tuer: str, params: dict | None = None,
                   holdout_start=None, spuren: dict | None = None, maerkte: list | None = None) -> bool:
        """Das Ergebnis in den ERSTEN Eintrag dieser Regel schreiben, der ueber diese Tuer ging. So laesst
        sich ein Blick zuerst als 'begonnen' eintragen und das Ergebnis danach ergaenzen: Dann gibt es nie
        ein Ergebnis ohne Eintrag. params, holdout_start, spuren und maerkte: womit am Ende wirklich
        gerechnet wurde (zwischen 'begonnen' und dem Ergebnis kann ein Gesamt-Lauf liegen, der eine andere
        Variante gewaehlt hat). Rueckgabe: ob ein Eintrag gefunden wurde."""
        eintraege = self._lesen()
        for e in eintraege:
            if e["strategie"] == strategie_name and e.get("ergebnis", {}).get("tuer") == tuer:
                e["ergebnis"] = {k: _fuer_json(w) for k, w in ergebnis.items()}
                if params is not None:
                    e["params"] = params
                if holdout_start is not None:
                    e["holdout_start"] = str(holdout_start)[:10]
                if spuren is not None:
                    e.pop("spur", None)              # ein alter Eintrag mit nur EINER Spur wird damit vollstaendig
                    e["spuren"] = spuren
                if maerkte is not None:
                    e["maerkte"] = list(maerkte)
                schreibe_sicher(self.pfad, json.dumps(eintraege, indent=2, ensure_ascii=False))
                return True
        return False

    def nachbauen(self, strategie_name: str, params: dict, ergebnis: dict, spuren: dict, maerkte: list,
                  variante_unsicher: bool = False) -> None:
        """Einen Blick wieder eintragen, den der Tresor nicht mehr kennt (Datei verloren oder beim Umzug nicht
        mitgenommen), den die Freigabe-Liste aber noch belegt. Das Ergebnis kommt aus der Liste, die Spuren
        werden aus der Regel von heute neu gerechnet. Der Eintrag ist als 'nachgebaut' gekennzeichnet.
        variante_unsicher: Es ist nicht mehr bekannt, welche Variante damals im Holdout geprueft wurde."""
        eintraege = self._lesen()
        fingerabdruck = hashlib.sha256(
            json.dumps([strategie_name, params], sort_keys=True, default=str).encode()).hexdigest()[:12]
        eintraege.append({
            "zeit": str(ergebnis.get("am", "?")), "strategie": strategie_name, "params": params,
            "fingerabdruck": fingerabdruck, "holdout_start": str(ergebnis.get("start", ""))[:10],
            "ergebnis": {k: _fuer_json(w) for k, w in ergebnis.items()},
            "spuren": spuren, "maerkte": list(maerkte),
            "nachgebaut": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
            **({"variante_unsicher": True} if variante_unsicher else {}),
        })
        schreibe_sicher(self.pfad, json.dumps(eintraege, indent=2, ensure_ascii=False))


HOLDOUT_NUR_EINE_TUER = (
    "Der Holdout wird mit echten Daten nur noch ueber EINE Tuer geoeffnet:\n"
    '    python regeln_pruefen.py --holdout "Regelname"\n'
    "und nur fuer Regeln, die alle fuenf Pruefungen bestanden haben. Jeder fruehere Blick macht\n"
    "den Holdout als ehrlichen Schlusstest wertlos. Hier bleibt er deshalb zu.")


def holdout_tuer_pruefen(demo: bool = False) -> None:
    """Fuer die aelteren Pruefprogramme mit eigenem --holdout: Mit kuenstlichen Daten (demo) darf
    der Schalter weiter als Funktionstest laufen, mit echten Daten wird abgebrochen."""
    if not demo:
        raise SystemExit(HOLDOUT_NUR_EINE_TUER)


def jahres_renditen(renditen: pd.Series) -> dict[str, float]:
    """Tagesrenditen -> Ergebnis je Kalenderjahr, ohne das erste und das letzte Jahr der Reihe (die sind
    meist nicht vollstaendig). Dient dem Versuchsbuch als Fingerabdruck einer Variante: Vergangene, volle
    Jahre aendern sich durch neue Kurstage nicht mehr."""
    r = renditen.dropna()
    if r.empty:
        return {}
    je_jahr = (1 + r).groupby(r.index.year).prod() - 1
    return {str(int(j)): round(float(w), 4) for j, w in je_jahr.iloc[1:-1].items()}


class Versuchsbuch:
    """Merkt sich JEDE jemals getestete Variante (Regel + Parameter) mit ihrem Jahres-Sharpe.

    Wozu: Die Deflated Sharpe (19) hebt die Huerde mit der Zahl ALLER Versuche. Zaehlt man nur
    die Varianten des aktuellen Laufs, laesst sich die Huerde senken: einfach nur einen Teil
    pruefen oder alte Versuche vergessen. Das Buch vergisst nichts - auch nicht Varianten von
    Regeln, die es inzwischen nicht mehr gibt. Bitte nie loeschen.
    pfad=None: Buch nur im Speicher (fuer Demo-Laeufe und Tests, es wird nichts geschrieben).

    Neben dem Buch liegt immer eine Sicherung (..._sicherung.json) mit demselben Inhalt. Beim Laden
    werden IMMER beide gelesen und zusammengefuehrt: Was in einer der beiden steht, bleibt im Buch.
    So kann eine zurueckgespielte alte Kopie die vollstaendige Sicherung nicht ueberschreiben.
    self.hinweis sagt, wenn Buch und Sicherung nicht zusammenpassten.

    Umbau erkennen: Zu jeder Variante stehen auch ihre Jahresergebnisse im Buch. Rechnet dieselbe
    Variante (gleicher Name, gleiche Parameter) in vergangenen Jahren ploetzlich deutlich anders, wurde
    die Regel umgebaut (anderer Code, andere Daten, anderer Markt). Dann bleibt der alte Stand als
    eigener Versuch stehen (Schluessel '... | Stand 1') und der neue kommt dazu. self.umgebaut nennt sie."""

    JAHR_TOLERANZ = 0.01         # so viel (1 Prozentpunkt) darf ein vergangenes Jahr abweichen: neue Kurse, Rundung
    ANTEIL_ANDERS = 0.2          # weicht mehr als dieser Anteil der gemeinsamen Jahre ab (mindestens 2): umgebaut

    def __init__(self, pfad: str | Path | None = None):
        self.pfad = Path(pfad) if pfad else None
        self.varianten: dict[str, dict] = {}
        self.hinweis = ""
        self.umgebaut: list[str] = []
        if not self.pfad:
            return
        gelesen, fehler = {}, {}
        for datei in (self.pfad, self.sicherung):
            if datei.exists():
                try:
                    gelesen[datei] = self._lesen(datei)
                except ValueError as e:
                    fehler[datei] = e
        if not gelesen:
            if fehler:
                zustand = "; ".join(f"{d.name} ist beschaedigt ({fehler[d]})" if d in fehler else f"{d.name} fehlt"
                                    for d in (self.pfad, self.sicherung))
                raise ValueError(
                    f"Das Versuchsbuch ist nicht lesbar: {zustand}. Ohne das Buch waere die Huerde von Pruefung 5 "
                    f"zu niedrig, deshalb wird nicht weitergerechnet. Hast du eine Kopie, spiele sie zurueck. "
                    f"Sonst: {' UND '.join(d.name for d in fehler)} umbenennen (nicht loeschen, z. B. ein "
                    f"'kaputt_' davorsetzen) und den Lauf neu starten. Dann beginnt ein neues Buch. Solange darin "
                    f"Varianten fehlen, die schon einmal gezaehlt wurden, gibt der Gesamt-Lauf nichts frei.")
            return                                   # gar keine Datei: leeres, neues Buch
        buch, sicherung = gelesen.get(self.pfad), gelesen.get(self.sicherung)
        self.varianten = self._zusammenfuehren(buch or {}, sicherung or {})
        if buch is None:
            self.hinweis = (f"{self.pfad.name} {'war beschaedigt' if self.pfad in fehler else 'fehlte'}: aus "
                            f"{self.sicherung.name} wiederhergestellt ({len(self.varianten)} Varianten).")
        elif sicherung is not None and set(sicherung) - set(buch):
            self.hinweis = (f"In {self.sicherung.name} standen {len(set(sicherung) - set(buch))} Varianten, die in "
                            f"{self.pfad.name} fehlten (alte Kopie zurueckgespielt?). Sie sind wieder im Buch: "
                            f"Es vergisst nichts ({len(self.varianten)} Varianten).")

    @property
    def sicherung(self) -> Path:
        return self.pfad.with_name(self.pfad.stem + "_sicherung" + self.pfad.suffix)

    @staticmethod
    def _lesen(pfad: Path) -> dict[str, dict]:
        """Datei lesen und die Form pruefen: {"varianten": {Schluessel: {"sharpe": Zahl, ...}}}."""
        try:
            varianten = json.loads(pfad.read_text(encoding="utf-8-sig"))["varianten"]
        except (ValueError, KeyError, TypeError) as e:
            raise ValueError(f"nicht lesbar: {type(e).__name__}") from e
        if not isinstance(varianten, dict):
            raise ValueError("'varianten' ist keine Tabelle")
        for k, e in varianten.items():
            if not isinstance(e, dict) or isinstance(e.get("sharpe"), bool) \
                    or not isinstance(e.get("sharpe"), (int, float)):
                raise ValueError(f"Eintrag '{k}' hat keinen Sharpe")
        return varianten

    @staticmethod
    def _zusammenfuehren(buch: dict[str, dict], sicherung: dict[str, dict]) -> dict[str, dict]:
        """Vereinigung beider Dateien. Steht ein Schluessel in beiden, zaehlt der neuere Stand ('zuletzt'),
        bei Gleichstand der aus dem Buch."""
        alle = dict(buch)
        for k, e in sicherung.items():
            if k not in alle or str(e.get("zuletzt", "")) > str(alle[k].get("zuletzt", "")):
                alle[k] = e
        return alle

    @staticmethod
    def schluessel(regel: str, params: dict) -> str:
        return f"{regel} | {json.dumps(params, sort_keys=True, default=str)}"

    @classmethod
    def _anders(cls, alt: dict | None, neu: dict | None) -> str:
        """Rechnet die Variante in vergangenen Jahren anders als beim letzten Mal? Rueckgabe: ein Satz dazu,
        oder '' (derselbe Stand, oder nicht vergleichbar, weil einer der beiden keine Jahre hat)."""
        if not alt or not neu:
            return ""
        gemeinsam = sorted(set(alt) & set(neu))
        if not gemeinsam:
            return "kein gemeinsames Jahr mit dem alten Stand (ganz andere Daten)"
        anders = [j for j in gemeinsam if abs(float(alt[j]) - float(neu[j])) > cls.JAHR_TOLERANZ]
        if len(anders) >= 2 and len(anders) > cls.ANTEIL_ANDERS * len(gemeinsam):
            return f"{len(anders)} von {len(gemeinsam)} vergangenen Jahren rechnen anders als beim letzten Mal"
        return ""

    def eintragen(self, regel: str, params: dict, sharpe_jahr: float, jahre: dict[str, float] | None = None) -> None:
        """Variante neu aufnehmen oder ihren Sharpe auf den neuesten Stand bringen.
        jahre: ihr Ergebnis je vergangenem Kalenderjahr (siehe jahres_renditen). Weicht es deutlich vom
        alten Stand ab, wurde die Regel umgebaut: Der alte Stand bleibt als eigener Versuch im Buch."""
        heute = dt.date.today().isoformat()
        k = self.schluessel(regel, params)
        alt = self.varianten.get(k)
        neu = {"regel": regel, "sharpe": round(float(sharpe_jahr), 4), "erstmals": heute, "zuletzt": heute}
        if jahre:
            neu["jahre"] = {str(j): round(float(w), 4) for j, w in jahre.items()}
        if alt is not None:
            grund = self._anders(alt.get("jahre"), neu.get("jahre"))
            if grund:
                n = 1
                while f"{k} | Stand {n}" in self.varianten:
                    n += 1
                self.varianten[f"{k} | Stand {n}"] = {**alt, "regel": f"{alt.get('regel', regel)} (Stand {n})",
                                                      "abgeloest": heute}
                self.umgebaut.append(f"{k}: {grund} (alter Sharpe {alt['sharpe']:+.2f}, neuer "
                                     f"{neu['sharpe']:+.2f}). Der alte Stand zaehlt als eigener Versuch weiter.")
            else:
                neu["erstmals"] = alt.get("erstmals", heute)
                # Fuer jedes vergangene Jahr bleibt der ZUERST gemerkte Wert der Massstab, neue Jahre kommen
                # dazu. Sonst liesse sich eine Regel in kleinen Schritten umbauen, ohne dass es je auffaellt.
                if "jahre" in alt or "jahre" in neu:
                    neu["jahre"] = {**neu.get("jahre", {}), **alt.get("jahre", {})}
        self.varianten[k] = neu

    def sharpes(self) -> list[float]:
        return [e["sharpe"] for e in self.varianten.values()]

    def regeln(self) -> list[str]:
        """Zu jeder Variante der Name ihrer Regel, in derselben Reihenfolge wie sharpes().
        Ein abgeloester Stand nach einem Umbau zaehlt als eigene Regel ('Name (Stand 1)').
        (Aeltere Eintraege ohne das Feld 'regel': der Teil des Schluessels vor den Parametern.)"""
        return [e.get("regel", k.rsplit(" | {", 1)[0]) for k, e in self.varianten.items()]

    def __len__(self) -> int:
        return len(self.varianten)

    def speichern(self) -> None:
        """Buch und Sicherung schreiben (beide so, dass nie eine halbe Datei zurueckbleibt)."""
        if self.pfad:
            text = json.dumps({"varianten": self.varianten}, indent=1, ensure_ascii=False)
            schreibe_sicher(self.pfad, text)
            schreibe_sicher(self.sicherung, text)


class VersuchsStand:
    """Das Gedaechtnis NEBEN dem Versuchsbuch, in einer eigenen kleinen Datei (pruefung5_stand.json):
      - welche Varianten je im Buch standen (ihre Schluessel),
      - wie viele es schon einmal waren,
      - wie hoch die Huerde von Pruefung 5 schon einmal war.

    Wozu: (1) Gehen Buch und Sicherung verloren, fehlen Versuche, und die Huerde waere zu niedrig. Der
    Stand merkt das an den fehlenden Schluesseln. Die Luecke laesst sich nicht mit irgendwelchen anderen
    Varianten 'auffuellen': Gesperrt bleibt, bis genau die fehlenden wieder da sind (Kopie zurueckgespielt
    oder neu gerechnet) oder bis du bewusst neu anfaengst (Datei umbenennen). (2) Die Huerde darf durch
    zusaetzliche Versuche nie sinken: Gerechnet wird mindestens mit ihrem bisherigen Hoechstwert.

    JEDER Lauf mit echten Daten schreibt den Stand fort, auch ein Teil-Lauf. Der Name beginnt mit Absicht
    nicht mit 'versuchsbuch': Wer das Buch loescht, loescht den Stand nicht gleich mit.
    pfad=None: nur im Speicher (Demo-Laeufe, Tests)."""

    def __init__(self, pfad: str | Path | None = None, anzahl_vorher: int = 0, huerde_vorher: float = 0.0):
        self.pfad = Path(pfad) if pfad else None
        self.schluessel: set[str] = set()
        self.anzahl = int(anzahl_vorher or 0)        # aus aelteren Laeufen (stand frueher in der Freigabe-Liste)
        self.huerde = float(huerde_vorher or 0.0)
        self.beschaedigt = ""
        if self.pfad and self.pfad.exists():
            try:
                inhalt = json.loads(self.pfad.read_text(encoding="utf-8-sig"))
                schluessel, anzahl, huerde = inhalt["schluessel"], inhalt["anzahl"], inhalt["huerde"]
                if not isinstance(schluessel, list) or not all(isinstance(k, str) for k in schluessel) \
                        or isinstance(anzahl, bool) or not isinstance(anzahl, int) \
                        or isinstance(huerde, bool) or not isinstance(huerde, (int, float)) or huerde != huerde:
                    raise ValueError("falsche Form")
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.beschaedigt = f"{self.pfad.name} ist nicht lesbar ({type(e).__name__})"
                return
            self.schluessel = set(schluessel)
            self.anzahl = max(self.anzahl, anzahl, len(self.schluessel))
            self.huerde = max(self.huerde, float(huerde))

    def fehlend(self, buch: Versuchsbuch) -> list[str]:
        """Schluessel, die schon einmal im Buch standen und jetzt fehlen."""
        return sorted(self.schluessel - set(buch.varianten))

    def luecke(self, buch: Versuchsbuch) -> str:
        """'' = das Buch ist vollstaendig. Sonst ein Satz, was fehlt (dann darf nichts freigegeben werden)."""
        if self.beschaedigt:
            return f"{self.beschaedigt}. Ob im Versuchsbuch etwas fehlt, laesst sich deshalb nicht sagen."
        fehlt = self.fehlend(buch)
        if fehlt:
            beispiel = fehlt[0] if len(fehlt[0]) <= 70 else fehlt[0][:67] + "..."
            return (f"Im Versuchsbuch fehlen {len(fehlt)} Varianten, die schon einmal gezaehlt wurden "
                    f"(zum Beispiel: {beispiel}).")
        if len(buch) < self.anzahl:
            return (f"Das Versuchsbuch enthaelt nur {len(buch)} Varianten, es waren aber schon einmal "
                    f"{self.anzahl}.")
        return ""

    def fortschreiben(self, buch: Versuchsbuch, huerde: float) -> None:
        """Nach jedem Lauf: neue Schluessel merken, Hoechstwerte anheben, speichern. Vergessen wird nichts:
        Fehlende Schluessel bleiben stehen, damit die Sperre haelt. Ein beschaedigter Stand wird NICHT
        ueberschrieben (sonst waere die Sperre still weg): Das entscheidest du."""
        if self.beschaedigt:
            return
        self.schluessel |= set(buch.varianten)
        self.anzahl = max(self.anzahl, len(buch), len(self.schluessel))
        if huerde == huerde:                         # nicht NaN
            self.huerde = max(self.huerde, float(huerde))
        if self.pfad:
            schreibe_sicher(self.pfad, json.dumps(
                {"anzahl": self.anzahl, "huerde": round(self.huerde, 4), "zuletzt": dt.date.today().isoformat(),
                 "schluessel": sorted(self.schluessel)}, indent=1, ensure_ascii=False))


# ===========================================================================
# 12  Walk-Forward Optimization
# ===========================================================================
def parameter_gitter(**werte) -> list[dict]:
    """parameter_gitter(sma=[100, 200], x=[1, 2]) -> alle 4 Kombinationen als dicts."""
    namen = list(werte)
    kombis = [{}]
    for n in namen:
        kombis = [{**k, n: v} for k in kombis for v in werte[n]]
    return kombis


@dataclass
class Uebertragung:
    """Antwort auf: Haelt eine Regel AUSSERHALB der Jahre, in denen ihr Parameter gewaehlt wurde?"""
    training: float              # Mittel der Trainings-Sharpes des jeweils gewaehlten Parameters
    test: float                  # Jahres-Sharpe ALLER Testjahre am Stueck
    bestanden: bool
    text: str                    # kurze Begruendung fuer den Bericht


@dataclass
class WalkForwardErgebnis:
    tabelle: pd.DataFrame                  # eine Zeile pro Fenster
    oos_renditen: pd.Series                # alle Testfenster aneinandergehaengt
    renditen_je_param: dict                # vollstaendige Renditen je Parameter (fuer 19)
    anzahl_versuche: int
    fenster: list = field(default_factory=list)   # je Testfenster: (gewaehlter Parameter, erster Tag, letzter Tag)

    @property
    def effizienz(self) -> float:
        """OOS-Sharpe / In-Sample-Sharpe. Unter ca. 0,5: starke Ueberanpassung.

        ACHTUNG, bekannte Schwaechen (deshalb gibt es uebertragung()):
          - Ist der Trainings-Sharpe fast null, wird durch fast null geteilt: Es kommen riesige
            Werte heraus (z. B. 5,16), obwohl die Regel im Training gar nichts konnte.
          - Gemittelt werden die Sharpes EINZELNER Testjahre. Bei Regeln, die selten investiert
            sind, ist so ein Jahreswert 0 oder zufaellig riesig - das Mittel sagt dann wenig."""
        is_s = self.tabelle["Sharpe_Training"].mean()
        return float(self.tabelle["Sharpe_Test"].mean() / is_s) if is_s > 0 else float("nan")

    def uebertragung(self, mindest_training: float = 0.25, anteil: float = 0.5) -> Uebertragung:
        """Die robuste Fassung der Walk-Forward-Pruefung (ersetzt 'effizienz >= 0,5').

        training = Mittel der Trainings-Sharpes des jeweils gewaehlten Parameters (wie bisher)
        test     = Jahres-Sharpe der ANEINANDERGEHAENGTEN Testjahre (eine Zahl ueber alles)
        Bestanden nur, wenn BEIDES stimmt:
          1. training >= mindest_training: Im Training gab es ueberhaupt einen Vorteil.
             (Ohne Vorteil im Training gibt es nichts, das sich uebertragen koennte.)
          2. test >= anteil * training: Davon bleibt in den Testjahren mindestens die Haelfte.
        Nur sinnvoll mit dem Standard-Ziel von walk_forward (ziel=sharpe)."""
        training = float(self.tabelle["Sharpe_Training"].mean())
        test = sharpe(self.oos_renditen)
        if not training >= mindest_training:             # faengt auch nan ab
            return Uebertragung(training, test, False,
                                f"im Training kein nennenswerter Vorteil (unter {mindest_training:.2f})")
        if test >= anteil * training:
            return Uebertragung(training, test, True,
                                f"haelt: {test / training:.0%} des Trainings-Sharpe bleiben uebrig")
        return Uebertragung(training, test, False,
                            f"haelt nicht: nur {test / training:.0%} des Trainings-Sharpe bleiben uebrig"
                            if test > 0 else "haelt nicht: in den Testjahren kein Gewinn")

    @property
    def parameter_stabil(self) -> bool:
        """Wurde in den meisten Fenstern derselbe Parameter gewaehlt?"""
        haeufigster = self.tabelle["bester_Param"].value_counts().iloc[0]
        return haeufigster / len(self.tabelle) >= 0.5


def walk_forward(bewerte: Callable[[dict], pd.Series], gitter: list[dict],
                 index: pd.DatetimeIndex, training_jahre: float = 4, test_jahre: float = 1,
                 vorlauf_tage: int = 0, verankert: bool = False,
                 ziel: Callable[[pd.Series], float] = sharpe) -> WalkForwardErgebnis:
    """Optimieren auf Training, pruefen auf dem direkt folgenden Test-Zeitraum, weiterschieben.

    bewerte(params) -> Tagesrenditen ueber die GANZE Zeit (Strategie ist kausal, siehe
    pruefe_lookahead). Wir rechnen jeden Parameter EINMAL und schneiden dann Fenster heraus.
    vorlauf_tage: am Anfang ueberspringen (z. B. 200 Tage, bis der SMA existiert).
    verankert=True: Training beginnt immer am Anfang (waechst), sonst rollendes Fenster.

    |---- Training ----|- Test -|
         |---- Training ----|- Test -|
              |---- Training ----|- Test -|      -> Testteile zusammen = ehrliche OOS-Kurve
    """
    cache = {json.dumps(p, sort_keys=True): bewerte(p) for p in gitter}
    tr, te = int(training_jahre * TAGE_PRO_JAHR), int(test_jahre * TAGE_PRO_JAHR)
    zeilen, oos, fenster = [], [], []
    start = vorlauf_tage
    while start + tr + te <= len(index):
        t_von = vorlauf_tage if verankert else start
        train = index[t_von:start + tr]
        test = index[start + tr:start + tr + te]
        werte = {k: ziel(r.loc[train[0]:train[-1]]) for k, r in cache.items()}
        bester = max(werte, key=werte.get)
        r_test = cache[bester].loc[test[0]:test[-1]]
        oos.append(r_test)
        fenster.append((bester, test[0], test[-1]))
        zeilen.append({
            "Training": f"{train[0].date()} bis {train[-1].date()}",
            "Test": f"{test[0].date()} bis {test[-1].date()}",
            "bester_Param": bester,
            "Sharpe_Training": werte[bester],
            "Sharpe_Test": ziel(r_test),
        })
        start += te
    if not zeilen:
        raise ValueError("Zu wenig Daten fuer ein einziges Training+Test-Fenster. "
                         "training_jahre/test_jahre verkleinern.")
    return WalkForwardErgebnis(pd.DataFrame(zeilen), pd.concat(oos), cache, len(gitter), fenster)


def _gehalten_am(entschieden: pd.DataFrame, index: pd.DatetimeIndex) -> pd.DataFrame:
    """Was an jedem Tag aus 'index' gehalten wird: die letzte Entscheidung VOR diesem Tag (abends entschieden,
    am naechsten Tag gehalten). 'entschieden' sind gefuellte Zielgewichte auf dem EIGENEN Kalender der Regel.
    Der darf anders sein als 'index': Eine Entscheidung an einem Tag, der in 'index' fehlt (zum Beispiel ein
    Feiertag des Marktes), gilt ab dem naechsten Tag aus 'index'. Mit reindex() ginge sie verloren.
    Vor der ersten Entscheidung: keine Zahl (NaN), wie nach shift(1)."""
    stelle = entschieden.index.searchsorted(index, side="left") - 1
    werte = entschieden.to_numpy(dtype=float)[np.clip(stelle, 0, None)]
    werte[stelle < 0] = np.nan
    return pd.DataFrame(werte, index=index, columns=entschieden.columns)


def gewichte_der_testjahre(wf: WalkForwardErgebnis, gewichte_fuer: Callable[[dict], pd.DataFrame],
                           index: pd.DatetimeIndex) -> pd.DataFrame:
    """Die Zielgewichte so, wie der Walk-Forward sie wirklich gehandelt haette: in jedem Testfenster
    die Gewichte des Parameters, der im Training davor gewonnen hat.

    gewichte_fuer(params) -> Zielgewichte ueber die ganze Zeit. index: derselbe Kalender wie beim
    Walk-Forward. Rueckgabe: Zielgewichte vom Tag VOR dem ersten Testtag bis zum letzten Testtag.
    (Ein Gewicht wird abends entschieden und gilt am naechsten Tag. Der Tag davor wird gebraucht,
    damit die Position am ersten Testtag stimmt.)

    Wozu: Kosten-Stresstest (14) und Zufallstest (19) lassen sich damit auf GENAU der Spur rechnen,
    die die anderen Pruefungen messen und die spaeter gehandelt wird - inklusive der Kosten, wenn
    zwischen zwei Testjahren der Parameter wechselt."""
    gehalten, cache = [], {}
    for schluessel, von, bis in wf.fenster:
        if schluessel not in cache:              # abends entschieden -> am naechsten Tag gehalten
            cache[schluessel] = _gehalten_am(gewichte_fuellen(gewichte_fuer(json.loads(schluessel))), index)
        gehalten.append(cache[schluessel].loc[von:bis])
    gehalten = pd.concat(gehalten)
    erster, letzter = index.get_loc(gehalten.index[0]), index.get_loc(gehalten.index[-1])
    spur = gehalten.reindex(index[max(erster - 1, 0):letzter + 1])
    # zurueck zu "am Abend entschieden"; am letzten Tag bleibt alles, wie es ist (kein erfundener Verkauf).
    # Luecken gibt es hier keine mehr: Sie sind oben je Variante gefuellt, mit DEREN letzter Entscheidung.
    return gewichte_fuellen(spur.shift(-1))


# ===========================================================================
# 13  Monte-Carlo Trade Simulator
# ===========================================================================
def _block_stichprobe(n: int, laenge: int, block: int, rng) -> np.ndarray:
    """Indizes fuer einen Block-Bootstrap: zufaellige Bloecke aus der Historie aneinanderreihen.
    Bloecke statt Einzeltage, damit ruhige und hektische Phasen zusammenbleiben."""
    starts = rng.integers(0, n - block + 1, size=math.ceil(laenge / block))
    return (starts[:, None] + np.arange(block)[None, :]).ravel()[:laenge]


def monte_carlo(renditen: pd.Series, durchlaeufe: int = 2000, jahre: float | None = None,
                block: int = 20, seed: int = 0) -> pd.DataFrame:
    """Wuerfelt aus den echten Tagesrenditen viele moegliche andere Verlaeufe.
    Rueckgabe: eine Zeile pro Durchlauf mit CAGR, MaxDD, Endwert (Startwert 1)."""
    r = renditen.dropna().values
    laenge = int((jahre or len(r) / TAGE_PRO_JAHR) * TAGE_PRO_JAHR)
    rng = np.random.default_rng(seed)
    ergebnisse = np.empty((durchlaeufe, 3))
    for i in range(durchlaeufe):
        pfad = np.cumprod(1 + r[_block_stichprobe(len(r), laenge, block, rng)])
        maxdd = (pfad / np.maximum.accumulate(pfad) - 1).min()
        ergebnisse[i] = (pfad[-1] ** (TAGE_PRO_JAHR / laenge) - 1, maxdd, pfad[-1])
    return pd.DataFrame(ergebnisse, columns=["CAGR", "MaxDD", "Endwert"])


def monte_carlo_bericht(mc: pd.DataFrame, dd_grenze: float = 0.20) -> dict:
    """Die wichtigsten Antworten aus der Monte-Carlo-Wolke.
    dd_grenze: z. B. dd_sperre aus RisikoEinstellungen -> wie oft wuerde sie ausloesen?"""
    return {
        "CAGR Median": mc["CAGR"].median(),
        "CAGR schlechteste 5 %": mc["CAGR"].quantile(0.05),
        "MaxDD Median": mc["MaxDD"].median(),
        "MaxDD schlechteste 5 %": mc["MaxDD"].quantile(0.05),
        "MaxDD schlechteste 1 %": mc["MaxDD"].quantile(0.01),
        "Wahrscheinlichkeit Verlust": (mc["Endwert"] < 1).mean(),
        f"Wahrscheinlichkeit Drawdown > {dd_grenze:.0%}": (mc["MaxDD"] < -dd_grenze).mean(),
    }


# ===========================================================================
# 19  Statistical Significance Analyzer
# ===========================================================================
@dataclass
class Signifikanz:
    sharpe_jahr: float
    p_wert: float          # Wahrscheinlichkeit, so ein Ergebnis OHNE echten Vorteil zu sehen
    beschreibung: str

    @property
    def signifikant(self) -> bool:
        return self.p_wert < 0.05


def _sharpe_standardfehler(r: np.ndarray, sr: float) -> float:
    """Standardfehler des (Tages-)Sharpe nach Lo (2002) / Mertens (2002).
    Beruecksichtigt Schiefe und dicke Enden - beides typisch fuer Renditen."""
    schiefe = pd.Series(r).skew()
    woelbung = pd.Series(r).kurt() + 3          # pandas liefert "Exzess"-Kurtosis
    return math.sqrt(max(1e-12, (1 - schiefe * sr + (woelbung - 1) / 4 * sr ** 2) / (len(r) - 1)))


def sharpe_test(renditen: pd.Series, sharpe_schwelle_jahr: float = 0.0) -> Signifikanz:
    """Probabilistic Sharpe Ratio: Ist der Sharpe wirklich groesser als die Schwelle?"""
    r = renditen.dropna().values
    sr = r.mean() / r.std(ddof=1) if r.std() > 0 else 0.0
    sr0 = sharpe_schwelle_jahr / math.sqrt(TAGE_PRO_JAHR)
    z = (sr - sr0) / _sharpe_standardfehler(r, sr)
    p = 1 - _N.cdf(z)
    return Signifikanz(sr * math.sqrt(TAGE_PRO_JAHR), p,
                       f"Sharpe {sr * math.sqrt(TAGE_PRO_JAHR):.2f} ueber {len(r) / TAGE_PRO_JAHR:.1f} Jahre")


def huerde_mit_hoechststand(sharpes_aller_versuche: list[float], gruppen: list | None = None,
                           mindest_huerde: float = 0.0) -> float:
    """Die Huerde von Pruefung 5, mit der wirklich gerechnet wird: erwartetes_maximum(), aber nie niedriger
    als mindest_huerde (ihr bisheriger Hoechstwert, siehe VersuchsStand). Ist die berechnete Huerde keine
    Zahl (NaN, z. B. durch einen verdorbenen Eintrag im Buch), bleibt sie NaN: Dann besteht nichts."""
    huerde = erwartetes_maximum(sharpes_aller_versuche, gruppen)
    if huerde != huerde:
        return huerde
    return max(huerde, float(mindest_huerde or 0.0))


def deflated_sharpe(renditen: pd.Series, sharpes_aller_versuche: list[float],
                    gruppen: list | None = None, mindest_huerde: float = 0.0) -> Signifikanz:
    """Deflated Sharpe Ratio (Bailey & Lopez de Prado, 2014).

    Problem: Wer 50 Varianten testet und die beste nimmt, findet IMMER etwas Gutes -
    auch bei reinem Zufall. Die DSR hebt deshalb die Huerde an: Erwartet wird der
    Sharpe, den der beste von N Zufallsversuchen haette. Erst darueber zaehlt es.
    sharpes_aller_versuche: Jahres-Sharpes ALLER getesteten Varianten (auch der schlechten!).
    gruppen: optional je Variante der Name ihrer Regel, siehe erwartetes_maximum().
    mindest_huerde: so hoch war die Huerde schon einmal; darunter wird nie gerechnet."""
    n = len(sharpes_aller_versuche)
    huerde = huerde_mit_hoechststand(sharpes_aller_versuche, gruppen, mindest_huerde)
    if n <= 1 and huerde == 0.0:
        return sharpe_test(renditen)
    ergebnis = sharpe_test(renditen, huerde)
    ergebnis.beschreibung += f", Huerde wegen {n} Versuchen: Sharpe {huerde:.2f}"
    return ergebnis


def erwartetes_maximum(sharpes_aller_versuche: list[float], gruppen: list | None = None) -> float:
    """Die Huerde der Deflated Sharpe als Jahres-Sharpe: So gut ist der BESTE von N Versuchen
    im Schnitt, wenn KEINER einen echten Vorteil hat. Haengt ab von der Zahl der Versuche und
    davon, wie weit ihre Sharpes auseinanderliegen. Bei 0 oder 1 Versuch: 0.

    Die Streuung wird auf drei Arten gemessen, und es zaehlt die GROESSTE. So ist die Huerde nie
    niedriger als nach der einfachen Formel, und zwei Wege, sie zu verwaessern, sind zu (viele nie
    investierte Varianten; ein grosses Gitter fast gleicher Varianten). SINKEN kann sie trotzdem, wenn
    neue Regeln mit mittelmaessigem Sharpe dazukommen: Dann schrumpfen alle drei Masse. Davor schuetzt
    erst der Hoechststand (huerde_mit_hoechststand, VersuchsStand): Pruefung 5 rechnet nie mit weniger
    als ihrem bisherigen Hoechstwert.
      1. ueber alle Varianten (die Formel von Bailey & Lopez de Prado),
      2. nur ueber Varianten, die je investiert waren. Wer nie investiert war, hat Sharpe genau 0.
         Viele solche Nullen wuerden die Streuung sonst kleinrechnen. Als Versuch zaehlen sie mit.
      3. mit gruppen (je Variante der Name ihrer Regel): ZWISCHEN den Regeln (Mittelwert je Regel).
         Sonst kann ein grosses Gitter fast gleicher Varianten EINER Regel die Streuung verwaessern."""
    x = np.asarray(sharpes_aller_versuche, dtype=float)
    n = len(x)
    if n <= 1:
        return 0.0
    gehandelt = x != 0.0
    streuung = float(np.std(x, ddof=1))
    if gehandelt.sum() > 1:
        streuung = max(streuung, float(np.std(x[gehandelt], ddof=1)))
        if gruppen is not None:
            je_regel = pd.Series(x[gehandelt]).groupby(np.asarray(gruppen, dtype=object)[gehandelt]).mean()
            if len(je_regel) > 1:
                streuung = max(streuung, float(je_regel.std(ddof=1)))
    gamma = 0.5772156649                                      # Euler-Mascheroni-Konstante
    return streuung * ((1 - gamma) * _N.inv_cdf(1 - 1 / n) + gamma * _N.inv_cdf(1 - 1 / (n * math.e)))


def mindest_sharpe(renditen: pd.Series, huerde_jahr: float, p: float = 0.05) -> float:
    """Umkehrung von sharpe_test: Welchen Jahres-Sharpe braeuchten Renditen mit dieser Laenge,
    Schiefe und diesen Ausreissern mindestens, damit der p-Wert gegen die Huerde unter p faellt?
    Nur zur Information ('wie weit ist die Regel von Pruefung 5 entfernt?')."""
    r = renditen.dropna().values
    if len(r) < 3:
        return float("nan")
    sr0 = huerde_jahr / math.sqrt(TAGE_PRO_JAHR)
    z = _N.inv_cdf(1 - p)
    sr = sr0
    for _ in range(50):                    # Fixpunkt: der Standardfehler haengt selbst leicht von sr ab
        sr = sr0 + z * _sharpe_standardfehler(r, sr)
    return sr * math.sqrt(TAGE_PRO_JAHR)


def zufallstest(daten: dict[str, pd.DataFrame], gewichte: pd.DataFrame,
                kosten: KostenModell | None = None, durchlaeufe: int = 500,
                seed: int = 0) -> Signifikanz:
    """Zufalls-Timing-Test: Gleiche Strategie, aber die Signale zeitlich zufaellig verschoben.

    Investitionsquote, Anzahl Trades und Haltedauer bleiben gleich, nur das TIMING ist
    Zufall. Ist die echte Strategie nicht klar besser als die meisten Zufallsversionen,
    steckt der Gewinn im Markt (z. B. 'Aktien steigen meistens'), nicht im Timing.

    Verschoben wird um JEDE moegliche Zahl von Tagen (1 bis n-1), auch um wenige. Bis zum 20.11.2026
    fehlten die kleinen und die ganz grossen Verschiebungen (nur 10 % bis 90 % der Laenge). Genau die
    sind der echten Spur am aehnlichsten und oft gleich gut. Ohne sie sah die echte Spur zu oft wie
    ein Ausreisser aus: Bei lange gehaltenen Signalen kam p < 0,05 fast doppelt so oft wie erlaubt."""
    rng = np.random.default_rng(seed)
    echt = sharpe(simuliere(daten, gewichte, kosten).renditen)
    n = len(gewichte)
    gefuellt = gewichte_fuellen(gewichte)            # erst fuellen, dann verschieben: sonst wandern Luecken mit
    besser_oder_gleich = 0
    for _ in range(durchlaeufe):
        verschiebung = int(rng.integers(1, n)) if n > 1 else 0
        zufall = pd.DataFrame(np.roll(gefuellt.values, verschiebung, axis=0),
                              index=gewichte.index, columns=gewichte.columns)
        if sharpe(simuliere(daten, zufall, kosten).renditen) >= echt:
            besser_oder_gleich += 1
    p = (besser_oder_gleich + 1) / (durchlaeufe + 1)
    return Signifikanz(echt, p, f"{besser_oder_gleich} von {durchlaeufe} Zufalls-Timings waren gleich gut oder besser")


def vorteil_gegen(a: pd.Series, b: pd.Series, durchlaeufe: int = 2000, block: int = 20,
                  seed: int = 0) -> Signifikanz:
    """Ist Strategie a wirklich besser als Benchmark b (Sharpe-Differenz)?
    Gepaarter Block-Bootstrap: dieselben Tage fuer beide ziehen, Differenz messen."""
    df = pd.concat([a, b], axis=1).dropna()
    x, y = df.iloc[:, 0].values, df.iloc[:, 1].values
    def _sr(v):
        s = v.std()
        return v.mean() / s * math.sqrt(TAGE_PRO_JAHR) if s > 0 else 0.0
    echt = _sr(x) - _sr(y)
    rng = np.random.default_rng(seed)
    diffs = np.empty(durchlaeufe)
    for i in range(durchlaeufe):
        idx = _block_stichprobe(len(x), len(x), block, rng)
        diffs[i] = _sr(x[idx]) - _sr(y[idx])
    p = float((diffs <= 0).mean())
    return Signifikanz(echt, p, f"Sharpe-Unterschied {echt:+.2f}")


# ===========================================================================
# 15  Strategy Benchmarking
# ===========================================================================
def benchmark_tabelle(kandidaten: dict[str, pd.Series], kosten_je: dict[str, float] | None = None) -> pd.DataFrame:
    """Kennzahlen aller Kandidaten nebeneinander, gleicher Zeitraum fuer alle."""
    gemeinsam = pd.concat(kandidaten, axis=1).dropna()
    zeilen = {name: kennzahlen(gemeinsam[name]) for name in kandidaten}
    t = pd.DataFrame(zeilen).T
    if kosten_je:
        t["Kosten/Jahr"] = pd.Series(kosten_je)
    return t


# 14 (Teil 2)
def kosten_stresstest(strategie: Callable, daten: dict[str, pd.DataFrame], params: dict,
                      kosten: KostenModell, faktoren=(0, 1, 2, 3)) -> pd.DataFrame:
    """Wie aendert sich das Ergebnis, wenn alles doppelt oder dreimal so teuer ist?
    Bricht der Vorteil schon bei 2x zusammen, ist er zu duenn fuer die echte Welt."""
    g = strategie(daten, params)
    zeilen = {}
    for f in faktoren:
        sim = simuliere(daten, g, kosten.mal(f))
        zeilen[f"Kosten x{f}"] = {**kennzahlen(sim.renditen), "Kosten/Jahr": sim.kosten_pro_jahr}
    return pd.DataFrame(zeilen).T


# ===========================================================================
# 20  Strategy Decay Detector
# ===========================================================================
def _cusum_schwelle(k: float, fehlalarm_tage: float) -> float:
    """Schwelle h, sodass ohne echten Verfall im Schnitt erst nach 'fehlalarm_tage' ein
    Fehlalarm kommt (Naeherung von Siegmund fuer den CUSUM-Test)."""
    lo, hi = 0.01, 1e4
    for _ in range(200):
        h = (lo + hi) / 2
        x = 2 * k * h
        # math.exp laeuft ueber, sobald x groesser als etwa 709 ist. Das geschah bei einem Jahres-Sharpe der
        # Vorlage ueber etwa 2,25 schon im ersten Schritt. So weit oben ist die Schwelle ohnehin zu hoch.
        arl0 = math.inf if x > 700 else (math.exp(x) - x - 1) / (2 * k * k)
        lo, hi = (h, hi) if arl0 < fehlalarm_tage else (lo, h)
    return (lo + hi) / 2


@dataclass
class VerfallErgebnis:
    status: str                    # "ok", "beobachten", "abschalten" oder "nicht_pruefbar"
    gruende: list[str]
    rollender_sharpe: pd.Series
    cusum: pd.Series
    schwelle: float
    erwartete_erkennung_tage: float

    def __str__(self):
        return f"{self.status.upper().replace('_', ' ')}: " + ("; ".join(self.gruende) or "keine Auffaelligkeit")


def verfall_pruefen(live_renditen: pd.Series, backtest_renditen: pd.Series,
                    fenster: int = 126, fehlalarm_jahre: float = 10,
                    max_dd_grenze: float | None = None) -> VerfallErgebnis:
    """Laesst die Strategie nach? Vergleicht neue Renditen (Paper/Live oder spaeterer Zeitraum)
    mit dem, was der Backtest versprochen hat.

    Drei Signale:
      1. CUSUM: summiert, wie stark die Renditen Tag fuer Tag hinter der Erwartung bleiben.
         Ueber der Schwelle -> 'abschalten'. Halbe Schwelle -> 'beobachten'.
      2. Rollender Sharpe ueber 'fenster' Tage unter 0 -> 'beobachten'.
      3. Drawdown groesser als max_dd_grenze (z. B. schlechteste 1 % aus Monte-Carlo) -> 'abschalten'.

    Hat die Vorlage (backtest_renditen) selbst keinen positiven Mittelwert, entfaellt nur Signal 1 (CUSUM):
    Ohne versprochenen Vorteil laesst sich nicht messen, ob einer verloren ging. Signal 2 und 3 haengen nicht
    an der Vorlage und gelten weiter. Schlaegt keines von beiden an, ist das Ergebnis 'nicht_pruefbar'.
    Frueher hiess eine solche Vorlage sofort 'abschalten'. Das sagte aber nichts ueber die neuen Renditen und
    loeste im Abendlauf den Notaus aus (heute waere es die Kaufsperre).
    """
    mu, sigma = backtest_renditen.mean(), backtest_renditen.std()
    r = live_renditen.dropna()
    gruende = []
    status = "ok"
    pruefbar = bool(mu > 0 and sigma > 0)                # nein auch bei leerer Vorlage (dann sind beide NaN)
    rollend = r.rolling(fenster).mean() / r.rolling(fenster).std() * math.sqrt(TAGE_PRO_JAHR)
    if pruefbar:
        k = mu / sigma / 2          # halber Weg zwischen "Vorteil wie im Backtest" und "kein Vorteil"
        h = _cusum_schwelle(k, fehlalarm_jahre * TAGE_PRO_JAHR)
        x = 2 * k * h
        erkennung = (math.exp(-x) + x - 1) / (2 * k * k)    # mittlere Tage bis Alarm, wenn Vorteil = 0
        z = (mu - r) / sigma - k
        summe, werte = 0.0, []
        for wert in z.values:
            summe = max(0.0, summe + wert)
            werte.append(summe)
        cusum = pd.Series(werte, index=r.index)
    else:
        status, h, erkennung = "nicht_pruefbar", float("nan"), float("nan")
        cusum = pd.Series(dtype=float)
        gruende.append("Die Vorlage hat im Vergleichszeitraum keinen positiven Mittelwert. Ob ein Vorteil "
                       "verloren ging, laesst sich so nicht messen")

    if len(cusum) and cusum.iloc[-1] > h:
        status = "abschalten"
        gruende.append(f"CUSUM {cusum.iloc[-1]:.1f} ueber Schwelle {h:.1f}: Renditen bleiben "
                       f"dauerhaft hinter dem Backtest zurueck")
    elif len(cusum) and cusum.iloc[-1] > h / 2:
        status = "beobachten"
        gruende.append(f"CUSUM {cusum.iloc[-1]:.1f} ueber halber Schwelle {h / 2:.1f}")
    if len(rollend.dropna()) and rollend.iloc[-1] < 0:
        if status in ("ok", "nicht_pruefbar"):
            status = "beobachten"
        gruende.append(f"Sharpe der letzten {fenster} Tage: {rollend.iloc[-1]:.2f}")
    if max_dd_grenze is not None and len(r):
        eq = (1 + r).cumprod()
        dd = (eq / eq.cummax() - 1).iloc[-1]
        if dd < -abs(max_dd_grenze):
            status = "abschalten"
            gruende.append(f"Aktueller Drawdown {dd:.1%} schlimmer als im Backtest plausibel "
                           f"({-abs(max_dd_grenze):.1%})")
    return VerfallErgebnis(status, gruende, rollend, cusum, h, erkennung)


def verfall_an_risiko_melden(ergebnis: VerfallErgebnis, risiko) -> None:
    """Verbindung zu risiko.py: Bei 'abschalten' gilt die Kaufsperre (Baustein 10, KAUFSPERRE.txt): Es wird
    nichts Neues gekauft, Schliessen und Stops setzen geht weiter. Bis zum 22.11.2026 loeste der Alarm den Notaus
    aus, der auch das Schliessen verbot. Awa hat entschieden, dass ein Alarm nur Kaeufe sperrt: Der Alarm schlaegt
    auch ohne echten Verfall oft an (etwa 40 % ueber fuenf Jahre).
    'nicht_pruefbar' und 'beobachten' loesen nichts aus."""
    if ergebnis.status == "abschalten":
        risiko.kaufsperre_ausloesen("Strategy Decay: " + "; ".join(ergebnis.gruende))


# ===========================================================================
# Beispiel-Strategien (fuer Tests und validierung_starten.py)
# ===========================================================================
def sma_strategie(daten: dict[str, pd.DataFrame], params: dict) -> pd.DataFrame:
    """Gleiche Regel wie erster_backtest.py, fuer mehrere Werte: ueber dem SMA -> investiert.
    Das Konto wird gleichmaessig auf alle Werte verteilt (je 1/Anzahl)."""
    close = pd.DataFrame({t: d["Close"] for t, d in daten.items()})
    sma = close.rolling(params["sma"]).mean()
    return (close > sma).astype(float) / close.shape[1]


def halten_strategie(daten: dict[str, pd.DataFrame], params: dict | None = None) -> pd.DataFrame:
    """Benchmark: alles gleichmaessig kaufen und liegen lassen."""
    close = pd.DataFrame({t: d["Close"] for t, d in daten.items()})
    return pd.DataFrame(1.0 / close.shape[1], index=close.index, columns=close.columns)
