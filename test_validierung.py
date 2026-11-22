"""
Tests fuer validierung.py und vorhersagen.py - je Baustein mindestens ein Test.
Start:  python -m unittest test_validierung.py -v
Wichtig: Hier wird auch geprueft, dass die Pruefungen ECHTE Fehler finden
(z. B. eine Strategie, die absichtlich in die Zukunft schaut).
"""
import csv
import datetime as dt
import functools
import importlib
import importlib.metadata
import json
import math
import os
import sqlite3
import sys
import tempfile
import textwrap
import unittest
import zoneinfo
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import validierung as v
import vorhersagen as vh
from vorhersagen import VorhersageGedaechtnis


def kurse(tage=1500, drift=0.0003, vola=0.01, seed=1, ticker=("A", "B")):
    rng = np.random.default_rng(seed)
    index = pd.bdate_range("2010-01-01", periods=tage)
    daten = {}
    for t in ticker:
        close = 100 * np.exp(np.cumsum(rng.normal(drift, vola, tage)))
        opn = close * np.exp(rng.normal(0, 0.003, tage))
        daten[t] = pd.DataFrame({"Open": opn, "High": np.maximum(opn, close) * 1.002,
                                 "Low": np.minimum(opn, close) * 0.998, "Close": close}, index=index)
    return daten


def schummel_strategie(daten, params):
    """Kauft, wenn der Kurs MORGEN steigt - unmoeglich in echt (Look-ahead)."""
    close = pd.DataFrame({t: d["Close"] for t, d in daten.items()})
    return (close.shift(-1) > close).astype(float) / close.shape[1]


def luecken_strategie(daten, params):
    """SMA-Regel, der an jedem fuenften Tag ein Merkmal fehlt: Dort steht eine Luecke (NaN) statt 0 oder 1.
    Die Luecken haengen nur am Datum, die Regel bleibt also kausal."""
    g = v.sma_strategie(daten, params)
    tage = g.index.dayofyear + g.index.year          # fest je Kalendertag, egal wie lang die Daten sind
    g[(tage % 5 == 0) & (np.arange(len(g)) > params["sma"])] = np.nan
    return g


def haelt_im_rueckblick_strategie(daten, params):
    """Im Rueckblick: am ersten Tag kaufen, danach nur Luecken (also halten). Am LETZTEN Tag, den sie
    sieht, sagt sie aber 'verkaufen'. Der Backtest haelt durch, abends wuerde sie jeden Tag verkaufen."""
    index = daten["A"].index
    g = pd.DataFrame({"A": np.nan}, index=index)
    g.iloc[0] = 1.0
    g.iloc[-1] = 0.0
    return g


def signal_von_morgen_strategie(daten, params):
    """Der haeufigste Fehler: Das Signal ist um einen Tag nach vorn gezogen. Mit allen Daten steht am Tag t
    schon das Signal von t+1, mit den Daten bis t steht dort eine Luecke."""
    return v.sma_strategie(daten, params).shift(-1)


def verkauft_zu_spaet_im_rueckblick_strategie(daten, params):
    """Kauft am ersten Tag, danach nur Luecken. Am VORLETZTEN Tag, den sie sieht, sagt sie 'verkaufen'.
    Am letzten Tag steht in beiden Rechnungen eine Luecke, verschieden ist nur die Entscheidung davor."""
    g = pd.DataFrame({"A": np.nan}, index=daten["A"].index)
    g.iloc[0] = 1.0
    g.iloc[-2] = 0.0
    return g


def monats_strategie(daten, params):
    """Kausal mit langen Luecken: entscheidet nur am ersten Handelstag jedes Monats, sonst Luecke."""
    g = v.sma_strategie(daten, params)
    monat = pd.Series(g.index.to_period("M"), index=g.index)
    g.loc[(monat == monat.shift()).to_numpy()] = np.nan
    return g


# Fuer TestMelder: ein vorab gebautes Merkmal, das im MODUL liegt und nicht in der Funktion
_TAGE_IM_MODUL = [f"2020-01-{t:02d}" for t in range(1, 29)]
_TICKER_IM_MODUL = [f"T{i:03d}" for i in range(60)]          # reiner Text: eine Einstellung


def _hilfe_liest_die_tage(tag) -> float:
    return float(str(tag)[:10] in _TAGE_IM_MODUL)


def strategie_ueber_modul_variable(daten, params):
    """Nennt _TAGE_IM_MODUL nicht selbst. Sie ruft eine Hilfsfunktion, die es tut."""
    index = daten["A"].index
    return pd.DataFrame({"A": [_hilfe_liest_die_tage(t) for t in index]}, index=index)


def strategie_mit_ticker_liste(daten, params):
    return pd.DataFrame({t: 0.0 for t in _TICKER_IM_MODUL if t in daten}, index=daten["A"].index)


@functools.lru_cache(maxsize=None)
def _gemerkt_je_ticker(ticker: str) -> float:
    return 1.0


def strategie_mit_lru_cache(daten, params):
    return pd.DataFrame({"A": _gemerkt_je_ticker("A")}, index=daten["A"].index)


class TestReplay(unittest.TestCase):          # 11
    def test_ehrliche_strategie_besteht(self):
        self.assertEqual(v.pruefe_lookahead(v.sma_strategie, kurse(), {"sma": 50}), [])

    def test_schummel_strategie_wird_erwischt(self):
        self.assertTrue(v.pruefe_lookahead(schummel_strategie, kurse(), {}))

    def test_stichproben_enthalten_ganze_handelswochen(self):
        tage = v.stichproben_tage(4000, 200, seed=3)
        self.assertEqual(len(tage), 200)
        self.assertEqual(len(set(tage)), 200)
        self.assertGreaterEqual(min(tage), 1000)                 # das erste Viertel ist fast nur Anlauf
        self.assertLess(max(tage), 3999)                         # der letzte Tag sieht ohnehin alle Daten
        am_stueck = sum(all(t + k in tage for k in range(v.BLOCK_TAGE)) for t in tage)
        self.assertGreaterEqual(am_stueck, 200 // 15)            # je 15 Stichproben eine Woche am Stueck
        self.assertNotEqual(tage, v.stichproben_tage(4000, 200, seed=4))     # anderer Startwert, andere Tage
        self.assertEqual(tage, v.stichproben_tage(4000, 200, seed=3))        # gleicher Startwert, gleiche Tage
        # Kleine Faelle: nie mehr Tage als es gibt, nie ein Fehler
        self.assertEqual(v.stichproben_tage(1, 15), [])
        self.assertEqual(v.stichproben_tage(0, 15), [])
        self.assertEqual(v.stichproben_tage(3, 15), [0, 1])
        self.assertEqual(len(v.stichproben_tage(40, 200)), 29)   # Positionen 10 bis 38
        self.assertEqual(len(v.stichproben_tage(4000, 4)), 4)    # teure Regel: nur Einzeltage

    def test_wochenwerte_zurueckgelegt_werden_mit_vielen_stichproben_gefunden(self):
        """Fund der zweiten Gegenpruefung: Wochen-Schlusskurse, mit bfill auf die Tage davor gelegt.
        Montag kennt dann schon den Freitag. Das aendert das Gewicht nur an wenigen Tagen."""
        daten = kurse(tage=3000, ticker=("A",))

        def wochenwert(daten, params):
            c = daten["A"]["Close"]
            woche = c.resample("W-FRI").last().reindex(c.index, method="bfill")     # der Fehler
            return pd.DataFrame({"A": (woche > c.rolling(50).mean()).astype(float)}, index=c.index)
        voll = wochenwert(daten, {})
        anders = 0                                               # wie oft waere das Gewicht ehrlich anders?
        for i in range(2000, 2200):
            t = voll.index[i]
            anders += float(wochenwert(v.daten_bis(daten, t), {}).loc[t, "A"]) != float(voll.loc[t, "A"])
        self.assertGreater(anders, 0)
        self.assertLess(anders, 40)                              # selten: wenige Stichproben uebersehen das oft
        fund = v.pruefe_lookahead(wochenwert, daten, {}, stichproben=200, seed=1)
        self.assertTrue(fund)
        self.assertEqual(fund.verglichen, 200)

    def test_pruefe_bau_findet_ein_merkmal_das_die_zukunft_kennt(self):
        roh = kurse(ticker=("A",))["A"]["Close"]

        def ehrlich(t):                              # Mittel der letzten 20 Tage: nur Vergangenheit
            return (roh if t is None else roh.loc[:t]).rolling(20).mean()

        def schummel(t):                             # zentriertes Mittel: braucht die naechsten 10 Tage
            return (roh if t is None else roh.loc[:t]).rolling(21, center=True).mean().reindex(roh.index)
        self.assertEqual(v.pruefe_bau(ehrlich), [])
        fehler = v.pruefe_bau(schummel)
        self.assertEqual(len(fehler), 8)             # jede der acht Stichproben weicht ab
        self.assertIn("Rohdaten von damals", fehler[0])
        # Ein Merkmal fast ohne Werte ist kein "OK": Dann gibt es nichts, was man pruefen koennte
        self.assertTrue(v.pruefe_bau(lambda t: pd.Series(np.nan, index=roh.index)))

    def test_traegt_fertige_daten_erkennt_mitgebrachte_zeitreihen(self):
        reihe = kurse(ticker=("A",))["A"]["Close"]

        def bauer(mitgebracht):
            def strategie(daten, params):
                return mitgebracht
            return strategie

        def mit_vorgabe(daten, params, fertig=reihe):
            return fertig

        class Modell:                                # z. B. ein fertig trainiertes Modell
            def __init__(self):
                self.gewichte = np.zeros(200)

            def __call__(self, daten, params):
                return self.gewichte

        for name, f in {"Reihe in der Funktion": bauer(reihe), "dict mit Reihen": bauer({"alle": reihe}),
                        "Funktion in der Funktion": bauer(bauer([reihe])), "Vorgabewert": mit_vorgabe,
                        "partial": functools.partial(v.sma_strategie, fertig=reihe.to_frame()),
                        "Objekt mit Zahlenreihe": Modell(), "Methode eines Objekts": Modell().__call__,
                        "Objekt in der Funktion": bauer(Modell())}.items():
            self.assertTrue(v.traegt_fertige_daten(f), name)
        for name, f in {"rechnet nur aus daten": v.sma_strategie, "Einstellungen": bauer({"ticker": "GLD", "n": 3}),
                        "kurze Liste von Gewichten": bauer(np.array([0.5, 0.3, 0.2])),
                        "leere Tabelle": bauer(reihe.iloc[:0]),
                        "Funktion ohne Daten": bauer(v.sma_strategie)}.items():
            self.assertFalse(v.traegt_fertige_daten(f), name)


class TestMelder(unittest.TestCase):
    """11, Fund der zweiten Gegenpruefung: Der Melder kannte nur Tabellen von pandas und lange numpy-Reihen.
    Dasselbe Merkmal in anderer Verpackung kam durch. Jetzt gilt umgekehrt: Was nicht sicher nur eine
    Einstellung ist, wird gemeldet."""

    @staticmethod
    def bauer(mitgebracht):
        def strategie(daten, params):
            return mitgebracht
        return strategie

    def setUp(self):
        self.reihe = kurse(ticker=("A",))["A"]["Close"]
        self.tage = list(self.reihe.index[:300])

    def test_jede_verpackung_aus_dem_fund_wird_gemeldet(self):
        reihe, tage = self.reihe, self.tage

        class Schlitz:                               # Objekt ohne __dict__
            __slots__ = ("s",)

            def __init__(self, s):
                self.s = s

            def __call__(self, daten, params):
                return self.s

        class AnDerKlasse:                           # das Merkmal haengt an der Klasse, nicht am Objekt
            s = reihe

            def __call__(self, daten, params):
                return self.s

        def erzeuger():
            while True:
                yield reihe
        faelle = {
            "dict Datum -> Zahl": self.bauer(reihe.to_dict()),
            "set von Tagen": self.bauer(set(tage)),
            "Liste von (Tag, Zahl)": self.bauer(list(zip(tage, reihe.tolist()))),
            "Liste von Tagen als Text": self.bauer([str(t.date()) for t in tage[:10]]),
            "Liste von Zahlen": self.bauer(reihe.tolist()[:40]),
            "Zahlen als Text": self.bauer([f"{x:.4f}" for x in reihe.tolist()[:40]]),
            "viele kurze Listen ineinander": self.bauer([[float(i), i + 0.5] for i in range(12)]),
            "Objekt mit __slots__": Schlitz(reihe),
            "Eigenschaft der Klasse": AnDerKlasse(),
            "5 dicts tief": self.bauer({"a": {"b": {"c": {"d": {"e": reihe}}}}}),
            "Erzeuger": self.bauer(erzeuger()),
            "Zwischenspeicher lru_cache": strategie_mit_lru_cache,
            "Variable des Moduls ueber eine Hilfsfunktion": strategie_ueber_modul_variable,
            "Zahlenreihe von numpy mit 30 Werten": self.bauer(np.arange(30.0)),
            "Zufallsgenerator von numpy": self.bauer(np.random.default_rng(0)),
            "langer Text": self.bauer("2020-01-01;1.5\n" * 200),
        }
        try:
            from sklearn.linear_model import LogisticRegression
            faelle["Modell von sklearn"] = self.bauer(LogisticRegression())
        except ImportError:                          # ohne sklearn bleibt der Fall weg
            pass
        for name, f in faelle.items():
            funde = v.fertige_daten(f)
            self.assertTrue(funde, name)
            self.assertTrue(v.traegt_fertige_daten(f), name)
            self.assertTrue(funde[0].startswith("Strategie"), funde[0])

    def test_die_fundstelle_nennt_weg_und_grund(self):
        fund = v.fertige_daten(self.bauer(set(self.tage)))[0]
        self.assertEqual(fund, "Strategie > Variable 'mitgebracht': set mit 300 Eintraegen, darin 300 Zeitpunkte "
                               "(mehr als 3: Eine Liste von Tagen ist keine Einstellung)")
        fund = v.fertige_daten(strategie_ueber_modul_variable)[0]
        self.assertIn("Modul-Variable '_hilfe_liest_die_tage' (test_validierung) > Modul-Variable "
                      "'_TAGE_IM_MODUL' (test_validierung): list mit 28 Eintraegen, darin 28 Zeitpunkte", fund)
        self.assertIn("lru_cache um _gemerkt_je_ticker", v.fertige_daten(strategie_mit_lru_cache)[0])

    def test_einstellungen_werden_nicht_gemeldet(self):
        import logging
        from typing import Callable

        class Regler:                                # eigenes Objekt mit lauter einzelnen Werten
            stufe = 3

            def __init__(self):
                self.kosten, self.name, self.start = v.KostenModell(), "Regler", pd.Timestamp("2015-01-01")

            def __call__(self, daten, params):
                return None

        protokoll = logging.getLogger("argos-test")

        def mit_protokoll(daten, params, melden: Callable = protokoll.info):
            return None
        faelle = {
            "rechnet nur aus daten": v.sma_strategie,
            "Parameter": self.bauer({"ticker": "GLD", "sma": 200, "stop": 3.0, "ab": "2015-01-01",
                                     "bis": "2020-12-31"}),
            "20 Zahlen": self.bauer(list(range(20))),
            "drei Tage": self.bauer([pd.Timestamp("2020-01-01"), dt.date(2021, 1, 1), "2022-01-01"]),
            "60 Ticker": self.bauer(_TICKER_IM_MODUL),
            "60 Ticker aus dem Modul": strategie_mit_ticker_liste,
            "dict Ticker -> Bereich": self.bauer({f"T{i}": "Aktien" for i in range(40)}),
            "kurze Gewichte": self.bauer(np.array([0.5, 0.3, 0.2])),
            "eigenes Objekt mit Einstellungen": Regler(),
            "Protokoll und Typ-Angabe": mit_protokoll,
            "Funktion einer Bibliothek": self.bauer(np.mean),
            "partial mit Zahl": functools.partial(v.sma_strategie, extra=5),
            "leere Tabelle": self.bauer(self.reihe.iloc[:0]),
        }
        for name, f in faelle.items():
            self.assertEqual(v.fertige_daten(f), [], name)

    def test_grenzen_genau(self):
        self.assertEqual(v.MAX_EINTRAEGE, 20)
        self.assertEqual(v.MAX_ZEITPUNKTE, 3)
        self.assertFalse(v.traegt_fertige_daten(self.bauer([0.5] * 20)))
        self.assertTrue(v.traegt_fertige_daten(self.bauer([0.5] * 21)))
        self.assertFalse(v.traegt_fertige_daten(self.bauer(np.zeros(20))))
        self.assertTrue(v.traegt_fertige_daten(self.bauer(np.zeros(21))))
        self.assertFalse(v.traegt_fertige_daten(self.bauer(self.tage[:3])))
        self.assertTrue(v.traegt_fertige_daten(self.bauer(self.tage[:4])))
        # Verteilt auf zwei Listen in einer Liste zaehlt es zusammen
        self.assertTrue(v.traegt_fertige_daten(self.bauer([[0.5] * 11, [0.5] * 10])))

    def test_ein_kleines_modell_sieht_aus_wie_einstellungen(self):
        # Ehrlich festgehalten: Fuenf gelernte Koeffizienten kann niemand von fuenf Gewichten unterscheiden.
        # So ein Modell muss in der Strategie aus 'daten' gelernt werden - dann sieht es pruefe_lookahead.
        self.assertFalse(v.traegt_fertige_daten(self.bauer(np.array([0.11, -0.42, 0.07, 0.31, -0.05]))))

    def test_lange_reihen_von_ja_nein_werten_und_texten_werden_gemeldet(self):
        # Fund der kleinen Gegenpruefung (20.11.2026): Texte und Ja/Nein-Werte zaehlten gar nicht. Ein Signal je
        # Tag als Liste von True/False oder von Woertern ("kaufen", "raus") galt als Einstellung und kam durch.
        tage = self.tage
        kaufen = [bool(i % 3) for i in range(len(tage))]
        woerter = ["kaufen" if k else "raus" for k in kaufen]
        faelle = {
            "Liste von Ja/Nein": (kaufen, "darin 300 Ja/Nein-Werte (mehr als 20"),
            "Liste von Woertern": (woerter, "darin 300 Texte (mehr als 250"),
            "dict Tag als Text -> Wort": ({str(t.date()): w for t, w in zip(tage, woerter)},
                                          "darin 300 Zeitpunkte (mehr als 3"),
            "numpy-Reihe von Ja/Nein": (np.array(kaufen), "numpy mit 300 Werten"),
            "numpy-Reihe von vier Tagen": (np.array(tage[:4], dtype="datetime64[D]"),
                                           "numpy mit 4 Zeitpunkten (mehr als 3"),
            "numpy-Reihe von Tagen als Text": (np.array([str(t.date()) for t in tage[:4]]),
                                               "darin 4 Zeitpunkte (mehr als 3"),
            "langer Text in einem dict": ({"GLD": "2020-01-01;1.5\n" * 200}, "Text mit 3000 Zeichen"),
            "langer Text in einer Liste": (["2020-01-01;1.5\n" * 200], "Text mit 3000 Zeichen"),
        }
        for name, (mitgebracht, grund) in faelle.items():
            funde = v.fertige_daten(self.bauer(mitgebracht))
            self.assertEqual(len(funde), 1, name)
            self.assertIn(grund, funde[0], name)
        # Die Grenzen genau: 20 Ja/Nein-Werte und 250 Texte sind noch Einstellungen
        self.assertEqual(v.MAX_TEXTE, 250)
        self.assertFalse(v.traegt_fertige_daten(self.bauer([True, False] * 10)))
        self.assertTrue(v.traegt_fertige_daten(self.bauer([True, False] * 10 + [True])))
        self.assertFalse(v.traegt_fertige_daten(self.bauer([f"T{i}" for i in range(250)])))
        self.assertTrue(v.traegt_fertige_daten(self.bauer([f"T{i}" for i in range(251)])))
        # Zahlen und Tage zaehlen getrennt: 20 Gewichte und 3 Tage zusammen sind noch Einstellungen
        self.assertFalse(v.traegt_fertige_daten(self.bauer({"gewichte": [0.05] * 20, "tage": tage[:3]})))

    def test_tage_als_text_in_vielen_schreibweisen(self):
        # Fund der kleinen Gegenpruefung: Nur "2020-03-09" galt als Tag. Dieselbe Liste in deutscher Schreibweise
        # zaehlte als Text und kam durch. Ab dem vierten Tag ist es keine Einstellung mehr.
        schreibweisen = [
            ["2020-03-09", "2020-03-10", "2020-03-11", "2020-03-12"],
            ["2020/03/09", "2020/03/10", "2020/03/11", "2020/03/12"],
            ["09.03.2020", "10.03.2020", "11.03.2020", "12.03.2020"],
            ["9.3.20", "10.3.20", "11.3.20", "12.3.20"],
            ["03/09/2020", "03/10/2020", "03/11/2020", "03/12/2020"],
            ["9. M\u00e4rz 2020", "10. Mai 2020", "1. Dezember 2020", "3. Okt. 2021"],
            ["09 Mar 2020", "10 May 2020", "01 Dec 2020", "03 Oct 2021"],
            ["Mar 9, 2020", "May 10, 2020", "Dec 1, 2020", "Oct 3, 2021"],
            ["Jan 2020", "Feb 2020", "Mrz 2020", "April 2020"],
            ["2020Q1", "2020Q2", "2020Q3", "2020Q4"],
            ["2020-W11", "2020-W12", "2020-W13", "2020-W14"],
            ["2020-03-09T00:00:00", "2020-03-10 16:30", "2020-03-11T00:00:00+01:00", "2020-03-12 08:00"],
        ]
        for texte in schreibweisen:
            self.assertTrue(v.traegt_fertige_daten(self.bauer(texte)), texte)
            self.assertFalse(v.traegt_fertige_daten(self.bauer(texte[:3])), texte)
        # Was nur so aehnlich aussieht, bleibt Text: Ticker, Versionsnummern, Adressen, ein Monat ohne Jahr
        self.assertEqual(v.fertige_daten(self.bauer(
            ["GLD", "BRK.B", "MAR", "DEC", "NOV", "T10", "1.2.3", "192.168.1.1", "Juni", "Q1", "W12", "Mai"])), [])

    def test_vorab_geholte_methode_fuehrt_zum_objekt(self):
        # Fund der kleinen Gegenpruefung: nachschlagen = merkmal.get ist fuer Python eine "eingebaute Funktion".
        # Der Melder hielt sie fuer Code und sah das dict dahinter nicht.
        merkmal = self.reihe.iloc[:300].to_dict()
        gute_tage, liste = set(self.tage), self.reihe.tolist()[:40]
        faelle = {"dict.get": self.bauer(merkmal.get), "set.__contains__": self.bauer(gute_tage.__contains__),
                  "list.__getitem__": self.bauer(liste.__getitem__),
                  "Methode einer Reihe von pandas": self.bauer(self.reihe.get),
                  "als fester Wert in einem partial": functools.partial(v.sma_strategie, nachschlagen=merkmal.get)}
        for name, f in faelle.items():
            funde = v.fertige_daten(f)
            self.assertEqual(len(funde), 1, name)
            self.assertIn("> Objekt der Methode: ", funde[0], name)
        # Funktionen, an denen nichts haengt, bleiben Code
        harmlos = {"len": len, "math.sqrt": math.sqrt, "np.mean": np.mean, "Methode eines kurzen Textes": "gld".upper,
                   "Methode eines kleinen dict": {"sma": 200}.get}
        for name, mitgebracht in harmlos.items():
            self.assertEqual(v.fertige_daten(self.bauer(mitgebracht)), [], name)

    def test_merkmal_in_einem_unterordner_wird_gefunden(self):
        # Fund der kleinen Gegenpruefung: Die Suche fand nur Module, die ohne Punkt im Namen geladen sind. Ein
        # Merkmal in paket/merkmale.py blieb unsichtbar, ebenso ein Import, der erst in der Funktion steht.
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        paket = Path(ordner.name) / "argos_probe"
        paket.mkdir()
        (paket / "__init__.py").write_text("")
        (paket / "merkmale.py").write_text("MERKMAL = None\nGRENZE = 0.5\n")
        for name in ("spaet", "nah", "direkt"):
            (paket / f"{name}.py").write_text("MERKMAL = None\n")
        (paket / "regeln.py").write_text(textwrap.dedent("""
            import argos_probe.merkmale


            def ueber_untermodul(daten, params):
                return argos_probe.merkmale.MERKMAL


            def nur_eine_einstellung(daten, params):
                return argos_probe.merkmale.GRENZE


            def import_in_der_funktion(daten, params):
                from argos_probe import spaet
                return spaet.MERKMAL


            def import_mit_punkt(daten, params):
                from . import nah
                return nah.MERKMAL


            def import_des_namens(daten, params):
                from .direkt import MERKMAL
                return MERKMAL
        """))
        sys.path.insert(0, ordner.name)
        self.addCleanup(sys.path.remove, ordner.name)
        self.addCleanup(lambda: [sys.modules.pop(m) for m in list(sys.modules) if m.split(".")[0] == "argos_probe"])
        importlib.invalidate_caches()
        probe = importlib.import_module("argos_probe.regeln")
        sys.modules["argos_probe.merkmale"].MERKMAL = self.reihe
        funde = v.fertige_daten(probe.ueber_untermodul)
        self.assertEqual(len(funde), 1)
        self.assertIn("Modul-Variable 'MERKMAL' (argos_probe.merkmale): Series von pandas mit 1500 Zeilen", funde[0])
        self.assertEqual(v.fertige_daten(probe.nur_eine_einstellung), [])
        for f, modul in ((probe.import_in_der_funktion, "spaet"), (probe.import_mit_punkt, "nah"),
                         (probe.import_des_namens, "direkt")):
            self.assertNotIn(f"argos_probe.{modul}", sys.modules)
            self.assertEqual(v.fertige_daten(f), [], modul)      # vor dem ersten Aufruf ist das Modul nicht geladen
            f(None, {})
            sys.modules[f"argos_probe.{modul}"].MERKMAL = self.reihe
            funde = v.fertige_daten(f)                           # deshalb fragt die Pruefung NACH den Aufrufen
            self.assertEqual(len(funde), 1, modul)
            self.assertIn(f"Modul-Variable 'MERKMAL' (argos_probe.{modul}): Series von pandas", funde[0])

    def test_gedaechtnis_rechnet_fuer_gekuerzte_daten_neu(self):
        daten = kurse(tage=400)
        self.assertEqual(v.datenstand(daten), v.datenstand({t: d.copy() for t, d in daten.items()}))
        gekuerzt = {t: d.iloc[:-1] for t, d in daten.items()}
        self.assertNotEqual(v.datenstand(daten), v.datenstand(gekuerzt))
        anders = {t: d.copy() for t, d in daten.items()}
        anders["A"].iloc[200, anders["A"].columns.get_loc("Close")] += 0.01       # eine einzige Zahl
        self.assertNotEqual(v.datenstand(daten), v.datenstand(anders))

        speicher, gerechnet = v.Gedaechtnis(hoechstens=2), []

        def strategie(daten, params):                # "teure" Rechnung, je Datenstand nur einmal
            def rechnen():
                gerechnet.append(len(daten["A"]))
                return v.sma_strategie(daten, params)
            return speicher.hole(daten, params, rechnen)
        g = strategie(daten, {"sma": 50})
        strategie(daten, {"sma": 50})
        self.assertEqual((gerechnet, len(speicher)), ([400], 1))             # zweiter Aufruf: aus dem Gedaechtnis
        strategie(daten, {"sma": 20})
        self.assertEqual(gerechnet, [400, 400])                              # andere Parameter: neu gerechnet
        self.assertTrue(strategie(gekuerzt, {"sma": 50}).index.equals(gekuerzt["A"].index))
        self.assertEqual(gerechnet, [400, 400, 399])                         # gekuerzte Kurse: neu gerechnet
        self.assertEqual(len(speicher), 1)                                   # ... und vorher geleert (hoechstens 2)
        pd.testing.assert_frame_equal(g, v.sma_strategie(daten, {"sma": 50}))
        # Deshalb bleibt der Blick-in-die-Zukunft-Check scharf, und der Melder laesst das Gedaechtnis durch
        self.assertEqual(v.pruefe_lookahead(strategie, daten, {"sma": 50}, stichproben=10), [])
        self.assertEqual(v.fertige_daten(strategie), [])

    def test_gedaechtnis_schluessel_aus_dem_inhalt_und_ergebnis_als_kopie(self):
        # Funde der kleinen Gegenpruefung. 1: Der Schluessel kam aus dem gedruckten Text des Zusatzes, und den
        # kuerzt Python bei langen Reihen ab ("..."). Zwei Reihen, die sich nur in der Mitte unterschieden,
        # bekamen dasselbe Ergebnis. 2: Zurueck kam das gemerkte Objekt selbst, keine Kopie.
        daten, speicher, gerechnet = kurse(tage=300), v.Gedaechtnis(), []

        def hole(zusatz):
            def rechnen():
                gerechnet.append(1)
                return pd.DataFrame({"A": np.ones(300)}, index=daten["A"].index)
            return speicher.hole(daten, zusatz, rechnen)
        reihe = pd.Series(np.arange(3000.0))
        andere = reihe.copy()
        andere.iloc[1500] += 1.0                                             # nur in der Mitte anders
        self.assertEqual(repr(reihe), repr(andere))                          # gedruckt sehen beide gleich aus
        hole({"gewichte": reihe})
        hole({"gewichte": andere})
        self.assertEqual(len(gerechnet), 2)
        hole({"gewichte": reihe.copy()})                                     # gleicher Inhalt: aus dem Gedaechtnis
        self.assertEqual(len(gerechnet), 2)
        feld = np.arange(3000.0)
        anderes_feld = feld.copy()
        anderes_feld[1500] += 1.0
        hole(feld)
        hole(anderes_feld)
        self.assertEqual(len(gerechnet), 4)
        # Die Reihenfolge in einem dict und die Art der Zahl (numpy oder Python) aendern den Schluessel nicht
        hole({"sma": 50, "stop": 2.0})
        hole({"stop": np.float64(2.0), "sma": np.int64(50)})
        self.assertEqual(len(gerechnet), 5)
        # Ein Objekt mit festen Feldern (hier die Kosten) zaehlt nach seinem Inhalt
        hole(v.KostenModell())
        hole(v.KostenModell())
        hole(v.KostenModell().mal(2))
        self.assertEqual(len(gerechnet), 7)
        # Wer das Ergebnis an Ort und Stelle aendert, aendert nicht, was gemerkt ist
        g = hole({"sma": 50, "stop": 2.0})
        g *= 0.0
        self.assertEqual(float(hole({"sma": 50, "stop": 2.0})["A"].sum()), 300.0)
        self.assertEqual(len(gerechnet), 7)
        # Woraus sich kein verlaesslicher Schluessel bilden laesst, das wird abgelehnt statt geraten
        with self.assertRaisesRegex(TypeError, "kein verlaesslicher Schluessel"):
            hole({"filter": lambda x: x})
        with self.assertRaisesRegex(TypeError, "laesst sich nicht kopieren"):
            speicher.hole(daten, "erzeuger", lambda: (i for i in range(3)))

    def test_selbst_gebauter_zwischenspeicher_wird_nach_dem_aufruf_gemeldet(self):
        daten, gemerkt = kurse(tage=400), {}

        def strategie(daten, params):                # merkt sich das Ergebnis nur je Ticker: falsch sortiert
            if "A" not in gemerkt:
                gemerkt["A"] = v.sma_strategie(daten, params)
            return gemerkt["A"].reindex(daten["A"].index)
        self.assertEqual(v.fertige_daten(strategie), [])                     # vor dem ersten Aufruf ist er leer
        strategie(daten, {"sma": 50})
        self.assertIn("Variable 'gemerkt' > Inhalt: DataFrame von pandas mit 400 Zeilen",
                      v.fertige_daten(strategie)[0])

    def test_dateien_beobachten_sieht_was_eigener_code_liest(self):
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "merkmal.csv"
            pd.DataFrame({"x": [1.0, 2.0]}).to_csv(datei)
            echt = open
            with v.dateien_beobachten() as gelesen:
                pd.read_csv(datei)                                   # ueber pandas
                datei.read_text()                                    # ueber pathlib
                with open(datei) as f:                               # direkt
                    f.read()
                with open(Path(ordner) / "neu.txt", "w") as f:       # schreiben zaehlt nicht
                    f.write("x")
                importlib.metadata.version("numpy")                  # eine Bibliothek liest fuer sich selbst
            self.assertEqual(gelesen, [str(datei)] * 3)
            self.assertIs(open, echt)                                # danach ist alles wie vorher
            with self.assertRaises(ValueError):
                with v.dateien_beobachten():
                    raise ValueError("Abbruch mittendrin")
            self.assertIs(open, echt)

    def test_dateien_beobachten_sieht_jeden_weg_zu_einer_datei(self):
        # Fund der kleinen Gegenpruefung: Der Beobachter ersetzte nur open(). np.loadtxt, np.genfromtxt, np.memmap
        # und os.open gingen an ihm vorbei. Eine Regel, die so ihr Merkmal las, lief durch alle Schritte.
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as ordner:
            text, binaer, npy, basis = (Path(ordner) / n for n in ("m.csv", "m.bin", "m.npy", "m.db"))
            text.write_text("1.0\n2.0\n")
            np.arange(4.0).tofile(binaer)
            np.save(npy, np.arange(4.0))
            sqlite3.connect(basis).close()

            def ueber_os_open(datei):
                os.close(os.open(datei, os.O_RDONLY))

            def lesen_und_schreiben(datei):
                with open(datei, "r+") as f:
                    f.read()

            def ueber_sqlite(datei):
                sqlite3.connect(datei).close()
            wege = {"np.loadtxt": (np.loadtxt, text), "np.genfromtxt": (np.genfromtxt, text),
                    "np.fromfile": (np.fromfile, binaer), "np.load": (np.load, npy),
                    "np.memmap": (lambda d: float(np.memmap(d, dtype="float64", mode="r").sum()), binaer),
                    "os.open": (ueber_os_open, text), "open mit r+": (lesen_und_schreiben, text),
                    "sqlite3.connect": (ueber_sqlite, basis)}
            for name, (lesen, datei) in wege.items():
                with v.dateien_beobachten() as gelesen:
                    lesen(datei)
                self.assertEqual({Path(g).name for g in gelesen}, {datei.name}, name)
            # Was NICHT zaehlt: schreiben, die eigenen Dateien von Python und der Pakete, Zeitzonen, ein Import
            with v.dateien_beobachten() as gelesen:
                for art in ("w", "a", "x"):
                    with open(Path(ordner) / f"neu_{art}.txt", art) as f:
                        f.write("x")
                os.close(os.open(Path(ordner) / "neu_os.txt", os.O_WRONLY | os.O_CREAT))
                np.save(Path(ordner) / "neu.npy", np.arange(3.0))
                pd.DataFrame({"x": [1.0]}).to_csv(Path(ordner) / "neu.csv")
                try:
                    zoneinfo.ZoneInfo.no_cache("Europe/Lisbon")          # Python liest die Datei der Zeitzone
                except zoneinfo.ZoneInfoNotFoundError:                   # Rechner ohne Zeitzonen-Daten
                    pass
                importlib.import_module("colorsys")
                importlib.metadata.version("numpy")
                sqlite3.connect(":memory:").close()
            self.assertEqual(gelesen, [])

    def test_dateien_beobachten_verschachtelt_und_ohne_haken(self):
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "merkmal.csv"
            datei.write_text("1.0\n")
            with v.dateien_beobachten() as aussen:
                datei.read_text()
                with v.dateien_beobachten() as innen:
                    datei.read_text()
                datei.read_text()
            datei.read_text()                                        # ausserhalb eines Blocks zaehlt nichts
            self.assertEqual((aussen, innen), ([str(datei)] * 3, [str(datei)]))
            # Laesst Python keinen Haken zu, gilt der alte Weg: open() wird fuer die Dauer des Blocks ersetzt
            haken, echt = list(v._HAKEN), open
            self.addCleanup(lambda: v._HAKEN.__setitem__(slice(None), haken))
            v._HAKEN[:] = [False]
            with v.dateien_beobachten() as gelesen:
                self.assertIsNot(open, echt)
                pd.read_csv(datei, header=None)
                datei.read_text()
                with open(datei) as f:
                    f.read()
                with open(Path(ordner) / "neu.txt", "w") as f:
                    f.write("x")
            self.assertEqual(gelesen, [str(datei)] * 3)
            self.assertIs(open, echt)

    def test_dateien_beobachten_zaehlt_systemdateien_auf_jedem_rechner_nicht(self):
        # Fund vom Laptop (22.11.2026): pandas ab 3.1 sucht beim ersten read_csv nach /sys/fs/cgroup/cpu.max.
        # Unter Windows fehlt die Datei, Python meldet den Versuch trotzdem, und dort zaehlte er als Lesen der Regel.
        # So fragt pandas: open() ohne vorher nachzusehen, ob es die Datei gibt
        pfade = ("/sys/fs/cgroup/cpu.max", "/sys/fs/cgroup/cpu/cpu.cfs_quota_us",
                 "/sys/fs/cgroup/cpu/cpu.cfs_period_us", "/proc/cpuinfo")
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "merkmal.csv"
            datei.write_text("1.0\n")
            with v.dateien_beobachten() as gelesen:
                for pfad in pfade:
                    try:
                        with open(pfad, encoding="utf-8") as f:
                            f.read()
                    except (OSError, ValueError):
                        pass
                datei.read_text()                                    # das eigene Merkmal zaehlt weiter
            self.assertEqual(gelesen, [str(datei)])
        # Wie unter Windows: Ein Pfad von Linux gilt dort als System, wenn nichts da liegt (ein Versuch wie oben).
        # Liegt dort etwas, zaehlt er weiter (/dev/merkmal.csv ist unter Windows C:\dev\merkmal.csv)
        da = [p for p in ("/proc/self/status", "/etc/hosts", "/dev/null") if os.path.lexists(p)]
        for windows in (True, False):
            system = v._system_ordner("nt" if windows else "posix", "C:\\Windows")
            with mock.patch.object(v, "_WINDOWS", windows), mock.patch.object(v, "_SYSTEM_ORDNER", system):
                self.assertTrue(v._datei_einer_bibliothek("/sys/fs/cgroup/gibt_es_nicht_7f3a"), windows)
                self.assertFalse(v._datei_einer_bibliothek("/dev/shm/merkmal.csv"), windows)   # dort schreibt jeder
                self.assertTrue(v._datei_einer_bibliothek("/dev/shm/venv/lib/site-packages/scipy/x.npz"), windows)
                self.assertFalse(v._datei_einer_bibliothek(str(Path(tempfile.gettempdir()) / "merkmal.csv")), windows)
                for pfad in da:                                      # unter Windows gibt es meist keinen
                    self.assertEqual(v._datei_einer_bibliothek(pfad), not windows, (pfad, windows))
        self.assertIn(Path("C:\\Windows"), v._system_ordner("nt", "C:\\Windows"))
        self.assertNotIn(Path("/sys"), v._system_ordner("nt", "C:\\Windows"))
        self.assertIn(Path("/sys"), v._system_ordner("posix", "C:\\Windows"))
        self.assertNotIn(Path("C:\\Windows"), v._system_ordner("posix", "C:\\Windows"))

    @unittest.skipUnless(os.name == "nt", "nur unter Windows")
    def test_windows_pfad_ohne_laufwerk_zaehlt_wenn_dort_etwas_liegt(self):
        # Unter Windows ist /dev/merkmal.csv die Datei \dev\merkmal.csv auf dem aktuellen Laufwerk. Liegt dort etwas,
        # zaehlt das Lesen. Liegt dort nichts (ein Versuch wie bei pandas und /sys/fs/cgroup), zaehlt es nicht.
        # Nachgestellt mit einem Ordner auf Zeit, ohne Laufwerk geschrieben, als waere er ein Ordner von Linux
        with tempfile.TemporaryDirectory() as ordner:
            ordner = Path(ordner)
            if ordner.drive.lower() != Path.cwd().drive.lower():
                self.skipTest("Der Ordner auf Zeit liegt auf einem anderen Laufwerk")
            ohne = Path("\\") / ordner.relative_to(ordner.anchor)
            (ordner / "merkmal.csv").write_text("x\n1.0\n", encoding="utf-8")
            with mock.patch.object(v, "_LINUX_ORDNER", [ohne]):
                self.assertFalse(v._datei_einer_bibliothek(str(ohne / "merkmal.csv")))
                self.assertTrue(v._datei_einer_bibliothek(str(ohne / "fehlt.csv")))
                with v.dateien_beobachten() as gelesen:
                    with open(str(ohne / "merkmal.csv"), encoding="utf-8") as f:
                        f.read()
                    try:
                        open(str(ohne / "fehlt.csv"), encoding="utf-8").close()
                    except OSError:
                        pass
                self.assertEqual(gelesen, [str(ohne / "merkmal.csv")])

    @unittest.skipUnless(os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK), "kein /dev/shm")
    def test_dateien_beobachten_sieht_merkmal_im_geteilten_speicher(self):
        # Fund der Gegenpruefung (22.11.2026): /dev/shm zaehlte als System. Dort kann aber jedes Programm schreiben,
        # auch joblib.Memory: Ein Merkmal, das dort liegt, blieb unsichtbar
        with tempfile.TemporaryDirectory(dir="/dev/shm") as ordner:
            datei = Path(ordner) / "merkmal.csv"
            pd.DataFrame({"x": [1.0, 2.0]}).to_csv(datei)
            with v.dateien_beobachten() as gelesen:
                pd.read_csv(datei)
            self.assertEqual(gelesen, [str(datei)])


class TestWochenSpur(unittest.TestCase):
    """16: Woran der Tresor dieselbe Regel unter einem anderen Namen erkennt."""

    def setUp(self):
        self.d = kurse(tage=1500, ticker=("A",))

    def spur(self, gewichte, daten=None):
        """Die Spur, wie die Tuer sie bildet: aus den Tagesrenditen VOR Kosten."""
        return v.wochen_spur(v.simuliere(daten or self.d, gewichte, v.KostenModell()).brutto)

    def vorher(self, gewichte, daten=None):
        """So stand die Spur bis zur dritten Gegenpruefung im Tresor: nach Kosten, in ganzen Basispunkten."""
        r = v.simuliere(daten or self.d, gewichte, v.KostenModell()).renditen
        return ((1 + r).resample("W-FRI").prod() - 1).mul(1e4).round()

    @staticmethod
    def gleichlauf_vorher(a, b):
        gemeinsam = a.index.intersection(b.index)
        return float(a.loc[gemeinsam].corr(b.loc[gemeinsam]))

    def test_spur_ist_kurz_und_laesst_sich_wieder_lesen(self):
        r = v.simuliere(self.d, v.sma_strategie(self.d, {"sma": 200}), v.KostenModell()).brutto
        spur = v.wochen_spur(r)
        self.assertEqual(spur["ab"], "2010-01-01")               # der erste Freitag
        wochen = [int(x) for x in spur["wochen"].split(",")]
        self.assertEqual(len(wochen), 301)                       # 1500 Handelstage ab einem Freitag: 301 Wochen
        erwartet = (1 + r).resample("W-FRI").prod() - 1
        self.assertEqual(max(abs(x) for x in wochen), v.SPUR_SKALA)      # die groesste Woche steht als 10000 da
        self.assertNotEqual(wochen[250], 0)
        self.assertEqual(wochen[250], int(round(erwartet.iloc[250] * v.SPUR_SKALA / erwartet.abs().max())))
        self.assertLess(len(json.dumps(spur)), 2500)             # eine Zeile im Tresor, keine 1500
        nichts = v.wochen_spur(r * 0.0)                          # bewegt sich nie: lauter Nullen, kein Absturz
        self.assertEqual(set(nichts["wochen"].split(",")), {"0"})

    def test_einsatz_aendert_die_spur_nicht(self):
        """Fund der dritten Gegenpruefung: Dieselbe Regel mit einem Zweihundertstel des Einsatzes galt als andere
        Wette. Nach Kosten und in ganzen Basispunkten blieben bei kleinem Einsatz fast nur die festen Gebuehren."""
        g = v.sma_strategie(self.d, {"sma": 200})
        self.assertLess(self.gleichlauf_vorher(self.vorher(g), self.vorher(g * 0.005)), 0.95)    # so war es vorher
        self.assertGreater(v.gleichlauf(self.spur(g), self.spur(g * 0.005)), 0.999)
        self.assertGreater(v.gleichlauf(self.spur(g), self.spur(g * 0.0001)), 0.999)

    def test_anlauf_am_anfang_zaehlt_nicht(self):
        """Fund der dritten Gegenpruefung: Dieselbe Regel auf Kursen, die spaeter anfangen, galt als andere
        Wette. Ihre ersten 200 Tage (noch kein Durchschnitt, also kein Handel) zaehlten als Nullen mit."""
        g = v.sma_strategie(self.d, {"sma": 200})
        for spaeter in (300, 500, 700):
            d = {"A": self.d["A"].iloc[spaeter:]}
            g_spaet = v.sma_strategie(d, {"sma": 200})
            if spaeter < 700:                        # bei 700 lag der Anlauf zufaellig in einer Zeit ohne Handel
                self.assertLess(self.gleichlauf_vorher(self.vorher(g), self.vorher(g_spaet, d)), 0.95, spaeter)
            self.assertAlmostEqual(v.gleichlauf(self.spur(g), self.spur(g_spaet, d)), 1.0, places=6, msg=spaeter)
        # Bleiben nach dem Anlauf weniger als 104 gemeinsame Wochen, laesst sich nichts sagen
        d = {"A": self.d["A"].iloc[900:]}
        self.assertIsNone(v.gleichlauf(self.spur(g), self.spur(v.sma_strategie(d, {"sma": 200}), d)))

    def test_bewegt_sich_nur_eine_seite_ist_es_eine_andere_wette(self):
        basis = self.spur(v.sma_strategie(self.d, {"sma": 200}))
        einmal = {"ab": basis["ab"], "wochen": ",".join(["7"] + ["0"] * 300)}        # eine Bewegung, dann nie wieder
        self.assertEqual(v.gleichlauf(basis, einmal), 0.0)
        self.assertEqual(v.gleichlauf(einmal, basis), 0.0)
        self.assertIsNone(v.gleichlauf(einmal, einmal))          # beide still: nichts zu vergleichen

    def test_gleichlauf_erkennt_dieselbe_wette(self):
        basis = self.spur(v.sma_strategie(self.d, {"sma": 200}))
        self.assertAlmostEqual(v.gleichlauf(basis, basis), 1.0)
        fast = v.gleichlauf(basis, self.spur(v.sma_strategie(self.d, {"sma": 198})))
        anders = v.gleichlauf(basis, self.spur(v.sma_strategie(self.d, {"sma": 50})))
        gegenteil = v.gleichlauf(basis, self.spur(1.0 - v.sma_strategie(self.d, {"sma": 200})))
        self.assertGreater(fast, 0.95)
        self.assertLess(anders, 0.95)
        self.assertLess(gegenteil, 0.3)

    def test_gleichlauf_sagt_ehrlich_wenn_nichts_zu_vergleichen_ist(self):
        basis = self.spur(v.sma_strategie(self.d, {"sma": 200}))
        nie = self.spur(v.sma_strategie(self.d, {"sma": 200}) * 0.0)        # immer Cash: bewegt sich nie
        kurz = v.wochen_spur(v.simuliere(self.d, v.sma_strategie(self.d, {"sma": 200}),
                                         v.KostenModell()).brutto.iloc[-300:])
        for name, andere in {"fehlt": None, "leer": v.wochen_spur(pd.Series(dtype=float)), "nie investiert": nie,
                             "unlesbar": {"ab": "2010-01-01", "wochen": "a,b"}, "ohne Anfang": {"wochen": "1,2"},
                             "zu wenig gemeinsame Wochen": kurz}.items():
            self.assertIsNone(v.gleichlauf(basis, andere), name)
            self.assertIsNone(v.gleichlauf(andere, basis), name)


class TestHandelszeitpunkt(unittest.TestCase):          # 11
    def test_handel_erst_am_naechsten_tag(self):
        d = kurse(ticker=("A",))
        g = pd.DataFrame({"A": 1.0}, index=d["A"].index)
        sim = v.simuliere(d, g, v.KEINE_KOSTEN, ausfuehrung="close")
        erwartet = d["A"]["Close"].pct_change().fillna(0)
        # Signal am Schluss von Tag 0 -> Kauf zum Schluss Tag 0 -> erste Rendite an Tag 1
        self.assertEqual(sim.renditen.iloc[0], 0)
        np.testing.assert_allclose(sim.renditen.values[1:], erwartet.values[1:])

    def test_ausfuehrung_zur_eroeffnung(self):
        d = kurse(ticker=("A",))
        g = pd.DataFrame({"A": 1.0}, index=d["A"].index)
        sim = v.simuliere(d, g, v.KEINE_KOSTEN)          # Einstieg Tag 1 zur Eroeffnung
        a = d["A"]
        self.assertAlmostEqual(sim.renditen.iloc[1], a["Close"].iloc[1] / a["Open"].iloc[1] - 1)
        self.assertAlmostEqual(sim.renditen.iloc[2], a["Close"].iloc[2] / a["Close"].iloc[1] - 1)


class TestLuecken(unittest.TestCase):
    """Fund der zweiten Gegenpruefung: Eine Luecke (NaN) in den Gewichten hiess in simuliere() 'verkaufen',
    in gewichte_der_testjahre() und im Abendlauf aber 'halten'. Pruefung 2 und 4 massen deshalb eine andere
    Spur als 1, 3 und 5. Jetzt gilt ueberall: halten (validierung.gewichte_fuellen)."""

    def test_luecke_heisst_halten_und_vor_der_ersten_entscheidung_nichts_kaufen(self):
        g = pd.DataFrame({"A": [np.nan, np.nan, 1.0, np.nan, np.nan, 0.5, np.nan, 0.0, np.nan],
                          "B": [np.nan, 0.2, np.nan, np.nan, np.nan, np.nan, np.nan, np.nan, np.nan]})
        gefuellt = v.gewichte_fuellen(g)
        self.assertEqual(list(gefuellt["A"]), [0.0, 0.0, 1.0, 1.0, 1.0, 0.5, 0.5, 0.0, 0.0])
        self.assertEqual(list(gefuellt["B"]), [0.0, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2, 0.2])
        self.assertTrue(g.isna().any().any())                    # das Original bleibt, wie es war

    def test_simuliere_haelt_durch_eine_luecke(self):
        d = kurse(ticker=("A",))
        index = d["A"].index
        ohne = pd.DataFrame({"A": 1.0}, index=index)
        ohne.iloc[900:] = 0.0                                    # am Tag 900 entscheidet die Regel: raus
        mit = ohne.copy()
        mit.iloc[100:400] = np.nan                               # 300 Tage ohne neue Entscheidung
        a, b = v.simuliere(d, ohne, v.KostenModell()), v.simuliere(d, mit, v.KostenModell())
        pd.testing.assert_series_equal(a.renditen, b.renditen)
        self.assertEqual(b.trades, 2)                            # ein Kauf, ein Verkauf: Die Luecke kostet nichts
        self.assertFalse(b.gewichte.isna().any().any())
        # Vor der ersten Entscheidung wird nichts gekauft
        spaet = ohne.copy()
        spaet.iloc[:50] = np.nan
        self.assertEqual(float(v.simuliere(d, spaet, v.KEINE_KOSTEN).renditen.iloc[:51].abs().sum()), 0.0)

    def spur_bei_luecken_pruefen(self, vorlauf: int) -> int:
        """Walk-Forward und Spur der Testjahre fuer eine Regel mit Luecken vergleichen. Rueckgabe: So viele
        Testfenster hatten am Tag DAVOR eine Luecke in der gewaehlten Variante. Genau dort zeigt sich, ob die
        Spur die letzte Entscheidung DIESER Variante haelt (und nicht die der Variante vom Jahr davor)."""
        d = kurse(tage=252 * 7, ticker=("A",), seed=5)
        index = d["A"].index
        gitter = v.parameter_gitter(sma=[20, 60, 150])
        merker = {}

        def gewichte(p):
            return merker.setdefault(p["sma"], luecken_strategie(d, p))
        self.assertGreater(int(gewichte({"sma": 20}).isna().sum().sum()), 200)     # sonst prueft der Test nichts
        wf = v.walk_forward(lambda p: v.simuliere(d, gewichte(p), v.KEINE_KOSTEN).renditen, gitter, index,
                            training_jahre=2, test_jahre=1, vorlauf_tage=vorlauf)
        spur = v.gewichte_der_testjahre(wf, gewichte, index)
        self.assertFalse(spur.isna().any().any())
        von, bis = wf.oos_renditen.index[0], wf.oos_renditen.index[-1]
        # Die Spur (Pruefung 2 und 4) ergibt dieselben Renditen wie der Walk-Forward (Pruefung 1, 3 und 5).
        # Ausnahme wie immer: der erste Tag jedes Testfensters (siehe TestWalkForward).
        r = v.simuliere(d, spur, v.KEINE_KOSTEN).renditen.loc[von:bis]
        mitten = ~r.index.isin([a for _, a, _ in wf.fenster])
        np.testing.assert_allclose(r[mitten].values, wf.oos_renditen[mitten].values, atol=1e-12,
                                   err_msg=f"Vorlauf {vorlauf}")
        # An einem Lueckentag gilt in der Spur die letzte Entscheidung DIESER Variante
        gehalten = spur.shift(1)
        luecke_davor = 0
        for schluessel, a, b in wf.fenster:
            roh = gewichte(json.loads(schluessel))
            soll = v.gewichte_fuellen(roh).shift(1).loc[a:b]
            pd.testing.assert_frame_equal(gehalten.loc[a:b], soll, obj=f"Vorlauf {vorlauf}, Fenster ab {a.date()}")
            luecke_davor += int(pd.isna(roh.loc[index[index.get_loc(a) - 1], "A"]))
        return luecke_davor

    def test_alle_pruefungen_messen_bei_luecken_dieselbe_spur(self):
        """Mit elf verschiedenen Vorlaeufen: So verschieben sich die Testfenster gegen die Lueckentage. Die
        dritte Gegenpruefung hat gezeigt, dass ein einzelner Vorlauf (160) den wichtigsten Fall nie traf: eine
        Luecke am Tag direkt vor einem Testfenster. Ohne ihn blieb der Test gruen, auch wenn die Spur dort die
        Entscheidung der FALSCHEN Variante hielt."""
        luecken_davor = [self.spur_bei_luecken_pruefen(vorlauf) for vorlauf in range(160, 171)]
        self.assertEqual(luecken_davor[0], 0)                    # der alte Test (Vorlauf 160) traf den Fall nie
        self.assertGreaterEqual(sum(n > 0 for n in luecken_davor), 3)    # jetzt kommt er mehrmals vor

    def test_check_vergleicht_was_am_tag_wirklich_gilt(self):
        d = kurse(tage=400, ticker=("A",))
        # Kausal mit Luecken: kein Fehlalarm
        self.assertEqual(v.pruefe_lookahead(luecken_strategie, d, {"sma": 20}, stichproben=40), [])
        # Im Rueckblick halten, am letzten Tag verkaufen: Frueher galt NaN beim Vergleich als 0, und der
        # Check sah keinen Unterschied. Jetzt ist eine Luecke etwas anderes als eine 0.
        fehler = v.pruefe_lookahead(haelt_im_rueckblick_strategie, d, {}, stichproben=10)
        self.assertEqual(len(fehler), fehler.verglichen)
        self.assertGreater(fehler.verglichen, 0)
        self.assertIn("mit allen Daten {'A': 'Luecke'}, nur bis zu diesem Tag {'A': 0.0}", fehler[0])

    def test_vorgezogenes_signal_faellt_an_jedem_stichprobentag_auf(self):
        """Fund der dritten Gegenpruefung: Ein paar Stunden lang verglich der Check nur noch, was an einem Tag
        GILT (Luecke = halten). Ein um einen Tag vorgezogenes Signal fiel damit nur noch an den Tagen auf, an
        denen das Signal gerade wechselt: Mit den Daten bis t steht am Tag t eine Luecke, und die wurde mit
        dem Wert von gestern gefuellt. Der Helfer der Gegenpruefung hat dazu gemessen (hier nicht nachgerechnet):
        Bei 80 Stichproben rutschte so eine Regel in 29 von 200 Kursreihen durch die ganze Pruefung, zehnmal
        bis zur Freigabe."""
        d, p = kurse(tage=1500, ticker=("A",)), {"sma": 200}
        voll = v.gewichte_fuellen(signal_von_morgen_strategie(d, p))
        tage = v.stichproben_tage(len(voll), 15, 0)

        def gilt_bis(t):                             # was am Tag t gilt, gerechnet nur mit den Daten bis t
            return v.gewichte_fuellen(signal_von_morgen_strategie(v.daten_bis(d, voll.index[t]), p)).iloc[-1]
        unsichtbar = [t for t in tage if np.allclose(voll.iloc[t], gilt_bis(t))]
        self.assertGreaterEqual(len(unsichtbar), 12)             # so viele der 15 Tage sah der Vergleich nicht
        fehler = v.pruefe_lookahead(signal_von_morgen_strategie, d, p, stichproben=15)
        self.assertEqual((len(fehler), fehler.verglichen), (15, 15))
        self.assertIn("nur bis zu diesem Tag {'A': 'Luecke'}", fehler[0])

    def test_check_sieht_auch_die_entscheidung_vor_einer_luecke(self):
        d = kurse(tage=400, ticker=("A",))
        fehler = v.pruefe_lookahead(verkauft_zu_spaet_im_rueckblick_strategie, d, {}, stichproben=10)
        self.assertEqual(len(fehler), fehler.verglichen)
        self.assertGreater(fehler.verglichen, 0)
        self.assertTrue(any("die letzte Entscheidung davor ist anders" in f for f in fehler))

    def test_kausale_regel_mit_langen_luecken_gibt_keinen_fehlalarm(self):
        d = kurse(tage=1500, ticker=("A",))
        g = monats_strategie(d, {"sma": 50})
        self.assertGreater(float(g["A"].isna().mean()), 0.9)     # fast nur Luecken
        self.assertEqual(v.pruefe_lookahead(monats_strategie, d, {"sma": 50}, stichproben=60), [])

    def test_zufallstest_verschiebt_die_gefuellte_spur(self):
        d = kurse(tage=600, ticker=("A",), seed=3)
        index = d["A"].index
        voll = v.sma_strategie(d, {"sma": 50})
        mit = voll.copy()
        gleich = voll["A"].eq(voll["A"].shift(1)).values & (np.arange(len(voll)) > 60)
        mit[gleich & (np.arange(len(voll)) % 3 == 0)] = np.nan   # Luecken nur dort, wo sich nichts aendert
        self.assertGreater(int(mit.isna().sum().sum()), 50)
        a, b = v.zufallstest(d, voll, durchlaeufe=30, seed=1), v.zufallstest(d, mit, durchlaeufe=30, seed=1)
        self.assertEqual((a.sharpe_jahr, a.p_wert), (b.sharpe_jahr, b.p_wert))


class TestTageOhneKurs(unittest.TestCase):
    """Fund der dritten Gegenpruefung: Stehen die Gewichte auf einem Kalender mit MEHR Tagen als der Markt hat
    (seine Feiertage, eine Datenluecke, ein Korb mit verschiedenen Kalendern), ging in der Simulation die
    Rendite ueber die Luecke verloren, und die Spur der Testjahre vergass Entscheidungen von solchen Tagen."""

    def kleiner_markt(self):
        """Sechs Werktage, am vierten (tage[3]) hat der Markt zu. Ueber die Luecke springt der Kurs von 100 auf 110."""
        tage = pd.bdate_range("2024-01-01", periods=6)
        offen = tage.delete(3)
        kurs = pd.DataFrame({"Open": [100.0, 100.0, 100.0, 110.0, 121.0],
                             "Close": [100.0, 100.0, 100.0, 121.0, 121.0]}, index=offen)
        return tage, {"A": kurs}

    def test_rendite_ueber_einen_tag_ohne_kurs_geht_nicht_verloren(self):
        tage, d = self.kleiner_markt()
        immer = pd.DataFrame({"A": 1.0}, index=tage)             # von Anfang an ganz investiert
        sim = v.simuliere(d, immer, v.KEINE_KOSTEN)
        self.assertEqual(float(sim.renditen.loc[tage[3]]), 0.0)                  # am Tag ohne Kurs passiert nichts
        self.assertAlmostEqual(float(sim.renditen.loc[tage[4]]), 0.21, places=12)    # 100 -> 110 -> 121
        self.assertAlmostEqual(float((1 + sim.renditen).prod()), 1.21, places=12)
        # und genauso viel wie auf dem eigenen Kalender des Marktes
        eigen = v.simuliere(d, immer.reindex(d["A"].index), v.KEINE_KOSTEN)
        self.assertAlmostEqual(float((1 + eigen.renditen).prod()), 1.21, places=12)
        schluss = v.simuliere(d, immer, v.KEINE_KOSTEN, ausfuehrung="close")
        self.assertAlmostEqual(float((1 + schluss.renditen).prod()), 1.21, places=12)

    def test_order_wartet_bis_der_markt_wieder_offen_hat(self):
        tage, d = self.kleiner_markt()
        spaet = pd.DataFrame({"A": [0.0, 0.0, 1.0, 1.0, 1.0, 1.0]}, index=tage)     # entschieden am Abend davor
        nur_gebuehr = v.KostenModell(gebuehr_prozent=0.001, gebuehr_fix=0.0, spread=0.0, slippage=0.0)
        sim = v.simuliere(d, spaet, nur_gebuehr)
        # Gekauft wird zur Eroeffnung nach der Luecke (110), nicht am Tag ohne Kurs zum alten Preis (100):
        # Der Sprung 100 -> 110 gehoert der Regel also NICHT, nur 110 -> 121.
        self.assertEqual(float(sim.gewichte.loc[tage[3], "A"]), 0.0)
        self.assertEqual(float(sim.kosten.loc[tage[3]]), 0.0)
        self.assertAlmostEqual(float(sim.brutto.loc[tage[4]]), 0.10, places=12)
        self.assertAlmostEqual(float(sim.kosten.loc[tage[4]]), 0.001, places=12)   # Gebuehr erst beim echten Kauf
        self.assertEqual(sim.trades, 1)
        # Eine Entscheidung AM Tag ohne Kurs gilt ab dem naechsten Tag mit Kurs
        am_feiertag = pd.DataFrame({"A": [0.0, 0.0, 0.0, 1.0, np.nan, np.nan]}, index=tage)
        sim = v.simuliere(d, am_feiertag, v.KEINE_KOSTEN)
        self.assertAlmostEqual(float(sim.renditen.loc[tage[4]]), 0.10, places=12)

    def test_zeile_mit_nur_einem_der_beiden_kurse_ist_ein_tag_ohne_kurs(self):
        """Fund der kleinen Gegenpruefung (20.11.2026): Fehlte in einer Zeile nur die Eroeffnung, ging die
        Bewegung dieses Tages verloren. Fehlte nur der Schluss, zaehlte die Bewegung ueber Nacht doppelt."""
        tage = pd.bdate_range("2024-01-01", periods=6)
        eroeffnung, schluss, letzter = [], [], 100.0 / 1.05
        for _ in tage:                               # ueber Nacht +5 %, tagsueber +10 %
            eroeffnung.append(letzter * 1.05)
            schluss.append(eroeffnung[-1] * 1.10)
            letzter = schluss[-1]
        voll = pd.DataFrame({"Open": eroeffnung, "Close": schluss}, index=tage)
        immer = pd.DataFrame({"A": 1.0}, index=tage)
        # Was ein Halter wirklich verdient: ab der ersten Eroeffnung bzw. ab dem ersten Schluss nach der Entscheidung
        richtig = {"open": schluss[-1] / eroeffnung[1], "close": schluss[-1] / schluss[0]}
        for spalte in ("Open", "Close"):
            halb = voll.copy()
            halb.loc[tage[3], spalte] = np.nan
            for modus in ("open", "close"):
                sim = v.simuliere({"A": halb}, immer, v.KEINE_KOSTEN, ausfuehrung=modus)
                self.assertAlmostEqual(float((1 + sim.renditen).prod()), richtig[modus], places=9,
                                       msg=f"{spalte} fehlt, Modus {modus}")
                self.assertEqual(float(sim.renditen.loc[tage[3]]), 0.0)
                ganz = v.simuliere({"A": voll.drop(tage[3])}, immer, v.KEINE_KOSTEN, ausfuehrung=modus)
                self.assertTrue(np.array_equal(sim.renditen.values, ganz.renditen.values))   # wie ganz ohne Kurs
        # An so einem Tag wird auch nicht gehandelt: Die Order wartet auf den naechsten Tag mit beiden Kursen
        halb = voll.copy()
        halb.loc[tage[3], "Open"] = np.nan
        spaet = pd.DataFrame({"A": [0.0, 0.0, 1.0, 1.0, 1.0, 1.0]}, index=tage)     # Kauf waere zur Eroeffnung tage[3]
        sim = v.simuliere({"A": halb}, spaet, v.KEINE_KOSTEN)
        self.assertEqual(list(sim.gewichte["A"]), [0.0, 0.0, 0.0, 0.0, 1.0, 1.0])
        self.assertAlmostEqual(float((1 + sim.renditen).prod()), 1.10 * 1.05 * 1.10, places=9)

    def test_handel_zum_schluss_wartet_wenn_am_tag_der_entscheidung_kein_kurs_da_ist(self):
        """Fund der kleinen Gegenpruefung (20.11.2026), nur ausfuehrung='close': Eine Entscheidung von einem Tag
        ohne Kurs verdiente schon die Bewegung seit dem letzten Schlusskurs, also Kurse von VOR der Entscheidung."""
        tage, d = self.kleiner_markt()               # Schluss 100, 100, 100, (kein Kurs), 121, 121
        rein = pd.DataFrame({"A": [0.0, 0.0, 0.0, 1.0, 1.0, 1.0]}, index=tage)      # entschieden am Tag ohne Kurs
        sim = v.simuliere(d, rein, v.KEINE_KOSTEN, ausfuehrung="close")
        self.assertEqual(list(sim.gewichte["A"]), [0.0, 0.0, 0.0, 0.0, 0.0, 1.0])   # gekauft erst zum Schluss tage[4]
        self.assertAlmostEqual(float((1 + sim.renditen).prod()), 1.0, places=12)    # der Sprung gehoert ihr nicht
        # Umgekehrt: "raus" am Tag ohne Kurs. Verkauft wird erst zum naechsten Schluss, der Sprung zaehlt also mit
        raus = pd.DataFrame({"A": [1.0, 1.0, 1.0, 0.0, 0.0, 0.0]}, index=tage)
        sim = v.simuliere(d, raus, v.KEINE_KOSTEN, ausfuehrung="close")
        self.assertEqual(list(sim.gewichte["A"]), [0.0, 1.0, 1.0, 1.0, 1.0, 0.0])
        self.assertAlmostEqual(float((1 + sim.renditen).prod()), 1.21, places=12)
        # An einem Tag MIT Kurs entschieden: wie bisher zum Schluss dieses Tages gekauft
        frueh = pd.DataFrame({"A": [0.0, 0.0, 1.0, 1.0, 1.0, 1.0]}, index=tage)
        sim = v.simuliere(d, frueh, v.KEINE_KOSTEN, ausfuehrung="close")
        self.assertAlmostEqual(float((1 + sim.renditen).prod()), 1.21, places=12)
        # Eine Luecke in den Gewichten nach dem Tag ohne Kurs: Die Entscheidung gilt weiter und wird nachgeholt
        luecke = pd.DataFrame({"A": [0.0, 0.0, 0.0, 1.0, np.nan, np.nan]}, index=tage)
        sim = v.simuliere(d, luecke, v.KEINE_KOSTEN, ausfuehrung="close")
        self.assertEqual(list(sim.gewichte["A"]), [0.0, 0.0, 0.0, 0.0, 0.0, 1.0])

    def test_korb_mit_luecke_in_einem_markt(self):
        d = kurse(tage=300, ticker=("A", "B"), seed=4)
        ohne = d["B"].index[[50, 51, 120]]                       # drei Tage fehlen nur bei B
        d["B"] = d["B"].drop(ohne)
        index = d["A"].index
        halb = pd.DataFrame({"A": 0.5, "B": 0.5}, index=index)
        sim = v.simuliere(d, halb, v.KEINE_KOSTEN)
        # B allein auf seinem eigenen Kalender gerechnet: dieselbe Gesamtrendite wie B im Korb
        nur_b_korb = v.simuliere(d, pd.DataFrame({"B": 1.0}, index=index), v.KEINE_KOSTEN).renditen
        nur_b_eigen = v.simuliere(d, pd.DataFrame({"B": 1.0}, index=d["B"].index), v.KEINE_KOSTEN).renditen
        self.assertAlmostEqual(float((1 + nur_b_korb).prod()), float((1 + nur_b_eigen).prod()), places=10)
        self.assertEqual(float(nur_b_korb.loc[ohne].abs().sum()), 0.0)
        self.assertEqual(sim.trades, 2)                          # ein Kauf je Markt, kein Handel um die Luecken

    def test_spur_der_testjahre_kennt_entscheidungen_von_tagen_ohne_kurs(self):
        zufall = np.random.default_rng(3)
        alle = pd.bdate_range("2012-01-02", periods=1900)
        feiertage = alle[zufall.random(len(alle)) < 0.04]        # an 4 % der Werktage hat der Markt zu
        markt = alle.difference(feiertage)
        close = 100 * np.exp(np.cumsum(zufall.normal(0.0003, 0.01, len(markt))))
        opn = close * np.exp(zufall.normal(0, 0.003, len(markt)))
        d = {"A": pd.DataFrame({"Open": opn, "High": np.maximum(opn, close), "Low": np.minimum(opn, close),
                                "Close": close}, index=markt)}

        def regel(daten, params):
            """Entscheidet nur an jedem 'schritt'-ten WERKTAG (auch an Feiertagen des Marktes), sonst Luecke."""
            kalender = alle[alle <= daten["A"].index[-1]]
            c = daten["A"]["Close"].reindex(kalender).ffill()
            g = (c > c.rolling(params["sma"]).mean()).astype(float)
            g[np.arange(len(g)) % params["schritt"] != 0] = np.nan
            return g.to_frame("A")
        for schritt in (1, 3, 10):
            p = {"sma": 50, "schritt": schritt}
            self.assertGreater(int(regel(d, p)["A"].dropna().index.isin(feiertage).sum()), 5)    # Vorbedingung
            wf = v.walk_forward(lambda q: v.simuliere(d, regel(d, q), v.KEINE_KOSTEN).renditen, [p], markt,
                                training_jahre=2, test_jahre=1, vorlauf_tage=60)
            spur = v.gewichte_der_testjahre(wf, lambda q: regel(d, q), markt)
            oos = wf.oos_renditen
            r = v.simuliere(d, spur, v.KEINE_KOSTEN).renditen.loc[oos.index[0]:oos.index[-1]]
            self.assertEqual(float(oos.loc[oos.index.isin(feiertage)].abs().sum()), 0.0)
            mitten = ~r.index.isin([a for _, a, _ in wf.fenster])
            np.testing.assert_allclose(r[mitten].values, oos.reindex(r.index)[mitten].values, atol=1e-12,
                                       err_msg=f"Entscheidung an jedem {schritt}. Werktag")


class TestKosten(unittest.TestCase):          # 14
    def test_ein_kauf_kostet_satz_plus_fixgebuehr(self):
        d = kurse(ticker=("A",))
        g = pd.DataFrame({"A": 1.0}, index=d["A"].index)
        k = v.KostenModell(gebuehr_prozent=0.001, gebuehr_fix=5, spread=0.002, slippage=0.001,
                           konto=10_000)
        sim = v.simuliere(d, g, k)
        self.assertAlmostEqual(sim.kosten.iloc[1], 0.001 + 0.001 + 0.001 + 5 / 10_000)
        self.assertEqual(sim.trades, 1)
        self.assertAlmostEqual(sim.kosten.iloc[2:].sum(), 0)

    def test_hebel_und_leerverkauf_kosten_zinsen(self):
        d = kurse(ticker=("A", "B"))
        g = pd.DataFrame({"A": 1.5, "B": -0.5}, index=d["A"].index)
        k = v.KostenModell(0, 0, 0, 0, finanzierung_pa=0.0252, leihgebuehr_pa=0.0252)
        sim = v.simuliere(d, g, k)
        # Hebel 2.0 -> 1.0 geliehen; 0.5 leerverkauft
        self.assertAlmostEqual(sim.kosten.iloc[5], 1.0 * 0.0001 + 0.5 * 0.0001)

    def test_stresstest_mehr_kosten_weniger_rendite(self):
        t = v.kosten_stresstest(v.sma_strategie, kurse(), {"sma": 20}, v.KostenModell())
        self.assertTrue(t["CAGR"].is_monotonic_decreasing)
        self.assertEqual(t.loc["Kosten x0", "Kosten/Jahr"], 0)


class TestWalkForward(unittest.TestCase):     # 12
    def test_waehlt_den_besten_parameter_im_training(self):
        index = pd.bdate_range("2010-01-01", periods=252 * 6)
        rng = np.random.default_rng(0)
        gut = pd.Series(rng.normal(0.001, 0.01, len(index)), index=index)
        schlecht = pd.Series(rng.normal(-0.001, 0.01, len(index)), index=index)
        wf = v.walk_forward(lambda p: gut if p["x"] == 1 else schlecht, [{"x": 1}, {"x": 2}],
                            index, training_jahre=2, test_jahre=1)
        self.assertEqual(len(wf.tabelle), 4)
        self.assertTrue((wf.tabelle["bester_Param"] == '{"x": 1}').all())
        self.assertEqual(len(wf.oos_renditen), 4 * 252)
        self.assertTrue(wf.parameter_stabil)
        # Test-Zeitraum liegt immer NACH dem Training
        self.assertTrue(wf.oos_renditen.index.min() >= index[2 * 252])

    def test_zu_wenig_daten(self):
        index = pd.bdate_range("2010-01-01", periods=100)
        with self.assertRaises(ValueError):
            v.walk_forward(lambda p: pd.Series(0.0, index=index), [{}], index)

    def test_gewichte_der_testjahre_sind_die_des_jeweils_gewaehlten_parameters(self):
        d = kurse(tage=252 * 7, ticker=("A",), seed=5)       # Seed 5: in jedem Fenster gewinnt ein anderer
        index = d["A"].index
        gitter = v.parameter_gitter(sma=[20, 60, 150])
        merker = {}

        def gewichte(p):
            return merker.setdefault(p["sma"], v.sma_strategie(d, p))
        wf = v.walk_forward(lambda p: v.simuliere(d, gewichte(p), v.KEINE_KOSTEN).renditen, gitter, index,
                            training_jahre=2, test_jahre=1, vorlauf_tage=160)
        self.assertGreater(wf.tabelle["bester_Param"].nunique(), 1)       # sonst prueft der Test nichts
        self.assertEqual(len(wf.fenster), len(wf.tabelle))
        spur = v.gewichte_der_testjahre(wf, gewichte, index)
        von, bis = wf.oos_renditen.index[0], wf.oos_renditen.index[-1]
        self.assertEqual(spur.index[0], index[index.get_loc(von) - 1])    # ein Tag Anlauf davor
        self.assertEqual(spur.index[-1], bis)
        # Gehalten wird an jedem Testtag genau die Position des dort gewaehlten Parameters
        gehalten = spur.shift(1)
        for schluessel, a, b in wf.fenster:
            soll = gewichte(json.loads(schluessel)).shift(1).loc[a:b]
            pd.testing.assert_frame_equal(gehalten.loc[a:b], soll)
        # Ohne Kosten ergibt die Spur dieselben Renditen wie der Walk-Forward. Ausnahme ist der erste Tag
        # jedes Testfensters: Ueber Nacht haelt die Spur noch die Position des ALTEN Parameters (so waere
        # es wirklich gewesen), der Walk-Forward rechnet dort schon mit der des neuen.
        r = v.simuliere(d, spur, v.KEINE_KOSTEN).renditen.loc[von:bis]
        mitten = ~r.index.isin([a for _, a, _ in wf.fenster])
        np.testing.assert_allclose(r[mitten].values, wf.oos_renditen[mitten].values, atol=1e-12)
        self.assertEqual(int((~mitten).sum()), len(wf.fenster))
        # Mit Kosten ist die Spur nie besser: Der Wechsel des Parameters kostet zusaetzlich
        mit = v.simuliere(d, spur, v.KostenModell()).renditen.loc[von:bis]
        self.assertLess(mit.sum(), r.sum())
        # Immer investiert -> die Spur ist an jedem Tag 1, auch am letzten (kein erfundener Verkauf)
        wf1 = v.walk_forward(lambda p: v.simuliere(d, v.halten_strategie(d), v.KEINE_KOSTEN).renditen, [{}],
                             index, training_jahre=2, test_jahre=1)
        self.assertTrue((v.gewichte_der_testjahre(wf1, lambda p: v.halten_strategie(d), index) == 1.0).all().all())


def _wf_ergebnis(training, test_renditen):
    """Kleines Walk-Forward-Ergebnis von Hand: Trainings-Sharpes je Fenster + alle Test-Renditen."""
    index = pd.bdate_range("2012-01-02", periods=len(test_renditen))
    oos = pd.Series(test_renditen, index=index)
    je_fenster = [v.sharpe(oos.iloc[i:i + 252]) for i in range(0, len(oos), 252)][:len(training)]
    tabelle = pd.DataFrame({"bester_Param": "{}", "Sharpe_Training": training, "Sharpe_Test": je_fenster})
    return v.WalkForwardErgebnis(tabelle, oos, {}, 1)


class TestUebertragung(unittest.TestCase):    # 12, robuste Fassung der Walk-Forward-Pruefung
    def setUp(self):
        rng = np.random.default_rng(5)
        self.gut = rng.normal(0.0008, 0.01, 252 * 4)          # Test-Sharpe deutlich ueber 0
        self.null = rng.normal(0.0, 0.01, 252 * 4) - 0.0002   # in den Testjahren kein Gewinn

    def test_vorteil_bleibt_erhalten(self):
        wf = _wf_ergebnis([1.0, 1.2, 0.9, 1.1], self.gut)
        u = wf.uebertragung()
        self.assertAlmostEqual(u.training, 1.05)
        self.assertAlmostEqual(u.test, v.sharpe(wf.oos_renditen))
        self.assertGreater(u.test, 0.5 * u.training)
        self.assertTrue(u.bestanden)
        self.assertIn("haelt:", u.text)

    def test_vorteil_verschwindet_im_test(self):
        u = _wf_ergebnis([1.0, 1.2, 0.9, 1.1], self.null).uebertragung()
        self.assertFalse(u.bestanden)
        self.assertIn("haelt nicht", u.text)

    def test_fast_null_im_training_besteht_nicht_mehr(self):
        # Der alte Fehler: Training fast null -> Quotient riesig -> "bestanden", obwohl die Regel
        # im Training gar nichts konnte.
        wf = _wf_ergebnis([0.05, -0.02, 0.03, 0.02], self.gut)
        self.assertGreater(wf.effizienz, 0.5)                 # alte Kennzahl: sieht glaenzend aus
        u = wf.uebertragung()
        self.assertFalse(u.bestanden)
        self.assertIn("kein nennenswerter Vorteil", u.text)

    def test_negatives_training_besteht_nicht(self):
        wf = _wf_ergebnis([-0.5, -0.2, 0.1, -0.3], self.gut)
        self.assertTrue(np.isnan(wf.effizienz))               # alte Kennzahl: gar keine Zahl
        self.assertFalse(wf.uebertragung().bestanden)

    def test_selten_investiert_zaehlt_als_ganzes(self):
        # Regel, die nur im dritten Testjahr investiert war: Die Jahres-Sharpes sind 0, 0, hoch, 0.
        # Gemessen wird der Sharpe ueber ALLE Testjahre am Stueck, nicht das Mittel der Jahreswerte.
        r = np.zeros(252 * 4)
        r[600:640] = np.random.default_rng(1).normal(0.004, 0.01, 40)
        wf = _wf_ergebnis([0.6, 0.6, 0.6, 0.6], r)
        u = wf.uebertragung()
        self.assertAlmostEqual(u.test, v.sharpe(pd.Series(r)))
        self.assertNotAlmostEqual(u.test, wf.tabelle["Sharpe_Test"].mean(), places=2)

    def test_grenzen_sind_einstellbar(self):
        wf = _wf_ergebnis([0.2, 0.2, 0.2, 0.2], self.gut)
        self.assertFalse(wf.uebertragung().bestanden)                       # unter 0,25
        self.assertTrue(wf.uebertragung(mindest_training=0.1).bestanden)


class TestMonteCarlo(unittest.TestCase):      # 13
    def test_nur_gewinntage_keine_verluste(self):
        r = pd.Series(0.001, index=pd.bdate_range("2010-01-01", periods=500))
        b = v.monte_carlo_bericht(v.monte_carlo(r, durchlaeufe=200))
        self.assertEqual(b["Wahrscheinlichkeit Verlust"], 0)
        self.assertAlmostEqual(b["MaxDD Median"], 0)

    def test_streuung_bei_zufall(self):
        r = pd.Series(np.random.default_rng(3).normal(0, 0.01, 2000))
        r = r - r.mean()                       # exakt kein Vorteil
        b = v.monte_carlo_bericht(v.monte_carlo(r, durchlaeufe=500))
        self.assertGreater(b["Wahrscheinlichkeit Verlust"], 0.3)
        self.assertLess(b["MaxDD schlechteste 5 %"], b["MaxDD Median"])


class TestHoldout(unittest.TestCase):         # 16
    def test_teilen_ohne_ueberlappung(self):
        d = kurse(tage=1000)
        entw, start = v.teile_holdout(d, 0.2)
        self.assertEqual(start, d["A"].index[800])
        self.assertTrue((entw["A"].index < start).all())
        self.assertEqual(len(entw["A"]), 800)

    def test_tresor_warnt_beim_zweiten_blick(self):
        with tempfile.TemporaryDirectory() as ordner:
            t = v.HoldoutTresor(Path(ordner) / "tresor.json")
            self.assertEqual(t.oeffnen("SMA", {"sma": 200}, "2021-01-01", {"Sharpe": 0.5}), [])
            self.assertIn("schon", t.oeffnen("SMA", {"sma": 200}, "2021-01-01", {"Sharpe": 0.5})[0])
            self.assertIn("nicht mehr unberuehrt", t.oeffnen("SMA", {"sma": 100}, "2021-01-01", {})[0])
            self.assertEqual(len(t.bisherige_blicke()), 3)

    def test_tresor_traegt_das_ergebnis_in_den_ersten_eintrag_nach(self):
        """Ein Blick wird zuerst als 'begonnen' vermerkt, das Ergebnis kommt danach in DENSELBEN Eintrag."""
        with tempfile.TemporaryDirectory() as ordner:
            t = v.HoldoutTresor(Path(ordner) / "tresor.json")
            t.oeffnen("SMA", {"sma": 200}, "2021-01-01", {"tuer": "T", "status": "begonnen"})
            t.oeffnen("Andere", {}, "2021-01-01", {"tuer": "T", "status": "begonnen"})
            self.assertTrue(t.nachtragen("SMA", {"tuer": "T", "sharpe": 0.5, "bestanden": True}, "T",
                                         {"sma": 100}, pd.Timestamp("2021-06-01")))
            self.assertFalse(t.nachtragen("Gibt es nicht", {"tuer": "T"}, "T"))
            self.assertFalse(t.nachtragen("SMA", {"tuer": "X"}, "andere Tuer"))
            blicke = t.bisherige_blicke()
            self.assertEqual(len(blicke), 2)
            self.assertEqual(blicke[0]["ergebnis"], {"tuer": "T", "sharpe": 0.5, "bestanden": True})
            self.assertEqual((blicke[0]["params"], blicke[0]["holdout_start"]), ({"sma": 100}, "2021-06-01"))
            self.assertEqual(blicke[1]["ergebnis"], {"tuer": "T", "status": "begonnen"})

    def test_schreibe_sicher_wartet_kurze_sperren_ab_und_meldet_lange_auf_deutsch(self):
        """Fund der zweiten Gegenpruefung: Unter Windows scheitert das Ersetzen einer Datei, solange ein
        anderes Programm sie festhaelt. Das wurde nirgends abgefangen: Es gab nur einen englischen Absturz."""
        from unittest import mock
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "liste.json"
            pfad.write_text("alt", encoding="utf-8")
            echt, versuche = v.os.replace, []

            def gesperrt(wie_oft):
                def ersetzen(quelle, ziel):
                    versuche.append(ziel)
                    if len(versuche) <= wie_oft:
                        raise PermissionError(13, "Der Zugriff wurde verweigert")
                    return echt(quelle, ziel)
                return ersetzen
            with mock.patch.object(v.os, "replace", gesperrt(2)), mock.patch.object(v.time, "sleep") as pause:
                v.schreibe_sicher(pfad, "neu")                   # zwei kurze Sperren, dann klappt es
            self.assertEqual(pfad.read_text(encoding="utf-8"), "neu")
            self.assertEqual((len(versuche), pause.call_count), (3, 2))
            versuche.clear()
            with mock.patch.object(v.os, "replace", gesperrt(99)), mock.patch.object(v.time, "sleep"), \
                    self.assertRaises(PermissionError) as fehler:
                v.schreibe_sicher(pfad, "noch neuer")
            self.assertEqual(len(versuche), v.ERSETZEN_VERSUCHE)
            self.assertIn("liste.json laesst sich nicht ersetzen", str(fehler.exception))
            self.assertIn("Bitte dort schliessen", str(fehler.exception))
            self.assertEqual(pfad.read_text(encoding="utf-8"), "neu")                # die alte Datei ist heil
            self.assertEqual((Path(ordner) / "liste.json.neu").read_text(encoding="utf-8"), "noch neuer")


class TestBenchmark(unittest.TestCase):       # 15
    def test_tabelle_und_vorteil(self):
        index = pd.bdate_range("2010-01-01", periods=2000)
        rng = np.random.default_rng(5)
        markt = rng.normal(0.0002, 0.01, len(index))
        stark = pd.Series(markt + 0.002, index=index)
        t = v.benchmark_tabelle({"stark": stark, "markt": pd.Series(markt, index=index)})
        self.assertGreater(t.loc["stark", "Sharpe"], t.loc["markt", "Sharpe"])
        self.assertTrue(v.vorteil_gegen(stark, pd.Series(markt, index=index)).signifikant)
        self.assertFalse(v.vorteil_gegen(pd.Series(markt, index=index), stark).signifikant)


class TestSharpeUnsicherheit(unittest.TestCase):
    """Fund der zweiten Gegenpruefung (mittel): Die Faustformel nach Lo war fuer den Sharpe je Tag
    gebaut, wurde aber mit dem Jahres-Sharpe gefuettert. Bei grossem Sharpe war der Bereich bis zu
    dreimal zu breit. Hier wird die Formel gegen eine Simulation gehalten."""

    @staticmethod
    def gemessene_breite(sharpe_wahr: float, tage: int, laeufe: int = 4000) -> float:
        """1,96 mal die Streuung des gemessenen Jahres-Sharpe ueber viele kuenstliche Reihen."""
        rng = np.random.default_rng(7)
        r = rng.normal(sharpe_wahr / np.sqrt(v.TAGE_PRO_JAHR) * 0.01, 0.01, size=(laeufe, tage))
        gemessen = r.mean(axis=1) / r.std(axis=1, ddof=1) * np.sqrt(v.TAGE_PRO_JAHR)
        return float(1.96 * gemessen.std(ddof=1))

    def test_formel_passt_zur_simulation_auch_bei_grossem_sharpe(self):
        for sharpe_wahr, tage in ((0.0, 252), (1.0, 252), (2.0, 252), (3.0, 63), (4.0, 1008)):
            with self.subTest(sharpe=sharpe_wahr, tage=tage):
                simuliert = self.gemessene_breite(sharpe_wahr, tage)
                formel = v.sharpe_unsicherheit(sharpe_wahr, tage)
                self.assertAlmostEqual(formel / simuliert, 1.0, delta=0.08)   # alte Formel: bis 2,9

    def test_bekannte_werte(self):
        self.assertAlmostEqual(v.sharpe_unsicherheit(0.0, 252), 1.96, places=6)       # ein Jahr, Sharpe 0
        self.assertAlmostEqual(v.sharpe_unsicherheit(1.0, 4 * 252), 0.98, delta=0.005)  # Beispiel im Docstring
        self.assertAlmostEqual(v.sharpe_unsicherheit(2.0, 2 * 252), 1.39, delta=0.01)   # frueher 2,4
        self.assertAlmostEqual(v.sharpe_unsicherheit(0.5, 63), 3.92, delta=0.01)      # ein Vierteljahr
        self.assertTrue(np.isnan(v.sharpe_unsicherheit(1.0, 0)))

    def test_grosser_sharpe_macht_den_bereich_kaum_breiter(self):
        """Vorher wuchs der Bereich mit dem gemessenen Sharpe stark an (Sharpe 4: fast dreimal so breit)."""
        self.assertLess(v.sharpe_unsicherheit(4.0, 252) / v.sharpe_unsicherheit(0.0, 252), 1.02)


class TestSignifikanz(unittest.TestCase):     # 19
    def test_klarer_vorteil_ist_signifikant(self):
        r = pd.Series(np.random.default_rng(1).normal(0.001, 0.01, 2520))   # Sharpe ca. 1,6
        self.assertLess(v.sharpe_test(r).p_wert, 0.01)

    def test_zufall_ist_nicht_signifikant(self):
        p_werte = [v.sharpe_test(pd.Series(np.random.default_rng(s).normal(0, 0.01, 1000))).p_wert
                   for s in range(40)]
        # bei reinem Zufall: nur etwa 5 % der Laeufe unter 0,05
        self.assertLessEqual(sum(p < 0.05 for p in p_werte), 6)

    def test_viele_versuche_heben_die_huerde(self):
        r = pd.Series(np.random.default_rng(2).normal(0.0004, 0.01, 2520))
        einer = v.sharpe_test(r)
        viele = v.deflated_sharpe(r, list(np.random.default_rng(9).normal(0, 0.5, 100)))
        self.assertGreater(viele.p_wert, einer.p_wert)

    def test_huerde_und_mindest_sharpe_passen_zusammen(self):
        rng = np.random.default_rng(2)
        r = pd.Series(rng.normal(0.0004, 0.01, 2520))
        sharpes = list(rng.normal(0, 0.4, 40))
        huerde = v.erwartetes_maximum(sharpes)
        self.assertIn(f"{huerde:.2f}", v.deflated_sharpe(r, sharpes).beschreibung)
        self.assertEqual(v.erwartetes_maximum([0.7]), 0.0)                 # ein Versuch: keine Huerde
        # Genau beim Mindest-Sharpe liegt der p-Wert auf der Grenze 0,05
        noetig = v.mindest_sharpe(r, huerde)
        self.assertGreater(noetig, huerde)
        r2 = r - r.mean() + noetig / np.sqrt(252) * r.std()
        self.assertAlmostEqual(v.sharpe_test(r2, huerde).p_wert, 0.05, places=3)

    def test_huerde_sinkt_nicht_durch_nie_investierte_varianten(self):
        rng = np.random.default_rng(1)
        echte = list(rng.normal(0.1, 0.33, 30))
        ohne = v.erwartetes_maximum(echte)
        mit_nullen = v.erwartetes_maximum(echte + [0.0] * 60)        # 60 Varianten, die nie gehandelt haben
        self.assertGreater(mit_nullen, ohne)                         # mehr Versuche: Huerde steigt leicht
        self.assertLess(mit_nullen, ohne * 1.3)
        self.assertEqual(v.erwartetes_maximum([0.0] * 50), 0.0)      # nur Nullen: keine Streuung, keine Huerde
        # Nie niedriger als die einfache Formel ueber alle Varianten - auch wenn die Nullen weit weg liegen
        from statistics import NormalDist
        for liste in (echte + [0.0] * 60, [0.5, 0.52, 0.48, 0.0, 0.0, 0.0], [0.4] + [0.0] * 50):
            n, gamma, normal = len(liste), 0.5772156649, NormalDist()
            einfach = float(np.std(liste, ddof=1)) * ((1 - gamma) * normal.inv_cdf(1 - 1 / n)
                                                      + gamma * normal.inv_cdf(1 - 1 / (n * np.e)))
            self.assertGreaterEqual(v.erwartetes_maximum(liste) + 1e-12, einfach)
        self.assertGreater(v.erwartetes_maximum([0.4] + [0.0] * 50), 0.0)

    def test_huerde_sinkt_nicht_durch_ein_grosses_gitter_fast_gleicher_varianten(self):
        rng = np.random.default_rng(2)
        sharpes = list(rng.normal(0.1, 0.33, 30))
        gruppen = [f"Regel {i}" for i in range(30)]
        ohne = v.erwartetes_maximum(sharpes, gruppen)
        self.assertAlmostEqual(ohne, v.erwartetes_maximum(sharpes))  # je Regel eine Variante: kein Unterschied
        gitter = list(rng.normal(0.3, 0.01, 300))                    # EINE neue Regel mit 300 fast gleichen Varianten
        mit = v.erwartetes_maximum(sharpes + gitter, gruppen + ["Neue Regel"] * 300)
        self.assertGreater(mit, ohne * 0.97)
        # Ohne die Gruppen wuerde dasselbe Gitter die Huerde um ein Drittel druecken
        self.assertLess(v.erwartetes_maximum(sharpes + gitter), ohne * 0.75)

    def test_versuchsbuch_merkt_sich_die_regel_je_variante(self):
        b = v.Versuchsbuch()
        b.eintragen("Regel | mit Strich", {"x": 1}, 0.5)
        b.eintragen("Regel | mit Strich", {"x": 2}, 0.4)
        b.eintragen("Andere", {}, 0.0)
        self.assertEqual(b.regeln(), ["Regel | mit Strich", "Regel | mit Strich", "Andere"])
        b.varianten["Alt | {\"x\": 3}"] = {"sharpe": 0.1}             # Eintrag ohne das Feld 'regel'
        self.assertEqual(b.regeln()[-1], "Alt")
        self.assertEqual(len(b.regeln()), len(b.sharpes()))

    def test_versuchsbuch_vergisst_nichts(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "buch.json"
            b = v.Versuchsbuch(pfad)
            b.eintragen("Regel A", {"x": 1, "y": 2}, 0.5)
            b.eintragen("Regel A", {"y": 2, "x": 1}, 0.6)                # dieselbe Variante, neuer Wert
            b.eintragen("Regel B", {}, -0.1)
            self.assertEqual(len(b), 2)
            b.speichern()
            wieder = v.Versuchsbuch(pfad)
            self.assertEqual(sorted(wieder.sharpes()), [-0.1, 0.6])
            self.assertEqual(wieder.hinweis, "")
            self.assertEqual(list(Path(ordner).glob("*.neu")), [])       # keine Zwischendatei bleibt liegen
            # Beschaedigtes oder geloeschtes Buch: Die Sicherung daneben springt ein und sagt das auch
            for kaputt in ("{kaputt", None):
                pfad.write_text(kaputt, encoding="utf-8") if kaputt else pfad.unlink()
                gerettet = v.Versuchsbuch(pfad)
                self.assertEqual(sorted(gerettet.sharpes()), [-0.1, 0.6])
                self.assertIn("wiederhergestellt", gerettet.hinweis)
            # Ohne Sicherung darf ein beschaedigtes Buch die Huerde nicht still senken: lieber anhalten.
            # Das gilt auch fuer Dateien, die lesbar sind, aber die falsche Form haben.
            wieder.sicherung.unlink()
            for kaputt in ("{kaputt", "", '{"varianten": null}', '{"varianten": []}', '{"andere": {}}',
                           '{"varianten": {"x | {}": {}}}', '{"varianten": {"x | {}": {"sharpe": "viel"}}}'):
                pfad.write_text(kaputt, encoding="utf-8")
                with self.assertRaises(ValueError, msg=kaputt) as ex:
                    v.Versuchsbuch(pfad)
                self.assertIn("beschaedigt", str(ex.exception))
            pfad.unlink()
            self.assertEqual(len(v.Versuchsbuch(pfad)), 0)               # gar keine Datei: leeres, neues Buch

    def test_kleineres_buch_ueberschreibt_die_sicherung_nicht(self):
        """Fund der zweiten Gegenpruefung (niedrig): War das Buch lesbar, aber kleiner als die Sicherung
        (alte Kopie zurueckgespielt), galt still das kleine Buch, und der naechste Lauf schrieb es ueber
        die einzige vollstaendige Kopie."""
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "buch.json"
            b = v.Versuchsbuch(pfad)
            for i in range(12):
                b.eintragen(f"Regel {i % 4}", {"x": i}, i / 10)
            b.speichern()
            for klein in ({"varianten": {k: e for k, e in list(b.varianten.items())[:3]}}, {"varianten": {}}):
                pfad.write_text(json.dumps(klein), encoding="utf-8")       # alte Kopie ueber das Buch
                wieder = v.Versuchsbuch(pfad)
                self.assertEqual(len(wieder), 12)                            # frueher: 3 und 0
                self.assertIn("fehlten", wieder.hinweis)
                wieder.speichern()
                self.assertEqual(len(json.loads(wieder.sicherung.read_text(encoding="utf-8"))["varianten"]), 12)
                self.assertEqual(len(json.loads(pfad.read_text(encoding="utf-8"))["varianten"]), 12)
            self.assertEqual(v.Versuchsbuch(pfad).hinweis, "")               # danach passen beide wieder zusammen

    def test_bei_gleichem_schluessel_zaehlt_der_neuere_stand(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "buch.json"
            b = v.Versuchsbuch(pfad)
            b.eintragen("Regel A", {"x": 1}, 0.5)
            b.speichern()
            k = b.schluessel("Regel A", {"x": 1})
            alt = {"varianten": {k: {**b.varianten[k], "sharpe": 0.1, "zuletzt": "2020-01-01"}}}
            pfad.write_text(json.dumps(alt), encoding="utf-8")
            self.assertEqual(v.Versuchsbuch(pfad).sharpes(), [0.5])          # die Sicherung ist neuer
            b.sicherung.write_text(json.dumps(alt), encoding="utf-8")
            b.speichern()
            self.assertEqual(v.Versuchsbuch(pfad).sharpes(), [0.5])

    def test_buch_und_sicherung_kaputt_die_meldung_nennt_beide_dateien(self):
        """Fund (niedrig): Die Meldung nannte nur das Buch. Wer es wie verlangt umbenannte, bekam dieselbe
        Meldung wieder, weil die kaputte Sicherung noch dalag."""
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "versuchsbuch.json"
            sicherung = Path(ordner) / "versuchsbuch_sicherung.json"
            pfad.write_text("{kaputt", encoding="utf-8")
            sicherung.write_text("{auch kaputt", encoding="utf-8")
            with self.assertRaises(ValueError) as ex:
                v.Versuchsbuch(pfad)
            text = str(ex.exception)
            self.assertIn("versuchsbuch.json ist beschaedigt", text)
            self.assertIn("versuchsbuch_sicherung.json ist beschaedigt", text)
            self.assertIn("versuchsbuch.json UND versuchsbuch_sicherung.json umbenennen", text)
            pfad.rename(Path(ordner) / "kaputt_versuchsbuch.json")           # nur das Buch umbenannt
            with self.assertRaises(ValueError) as ex:
                v.Versuchsbuch(pfad)
            text = str(ex.exception)
            self.assertIn("versuchsbuch.json fehlt", text)                   # frueher: '... ist beschaedigt'
            self.assertIn("Sonst: versuchsbuch_sicherung.json umbenennen", text)
            sicherung.rename(Path(ordner) / "kaputt_versuchsbuch_sicherung.json")
            self.assertEqual(len(v.Versuchsbuch(pfad)), 0)                   # jetzt beginnt ein neues Buch

    def test_buch_mit_bom_ist_lesbar(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "buch.json"
            pfad.write_text(json.dumps({"varianten": {"A | {}": {"sharpe": 0.3}}}), encoding="utf-8-sig")
            self.assertEqual(v.Versuchsbuch(pfad).sharpes(), [0.3])

    def test_jahres_renditen_ohne_erstes_und_letztes_jahr(self):
        index = pd.bdate_range("2019-06-03", "2023-03-31")
        r = pd.Series(0.0, index=index)
        r[index.year == 2020] = 0.001
        r[index.year == 2021] = -0.001
        jahre = v.jahres_renditen(r)
        self.assertEqual(list(jahre), ["2020", "2021", "2022"])              # 2019 und 2023 sind angebrochen
        self.assertAlmostEqual(jahre["2020"], 1.001 ** (index.year == 2020).sum() - 1, places=4)
        self.assertLess(jahre["2021"], 0)
        self.assertEqual(v.jahres_renditen(pd.Series(dtype=float)), {})

    def test_umbau_bleibt_als_eigener_versuch_im_buch(self):
        """Fund der zweiten Gegenpruefung (mittel): Wer eine Regel umbaute, aber Name und Gitter gleich
        liess, ueberschrieb den alten Eintrag. Die Zahl der Versuche stieg nicht."""
        alt = {str(j): 0.05 for j in range(2008, 2020)}
        b = v.Versuchsbuch()
        b.eintragen("Meine Idee", {"x": 0}, 0.57, alt)
        b.eintragen("Meine Idee", {"x": 0}, 0.58, {**alt, "2019": 0.08, "2020": 0.02})     # ein Jahr anders, eins neu
        self.assertEqual((len(b), b.umgebaut), (1, []))                      # neue Kurse sind kein Umbau
        k = b.schluessel("Meine Idee", {"x": 0})
        self.assertEqual((b.varianten[k]["jahre"]["2019"], b.varianten[k]["jahre"]["2020"]), (0.05, 0.02))
        b.eintragen("Meine Idee", {"x": 0}, 0.16, {j: w - 0.04 for j, w in alt.items()})   # anderer Code
        self.assertEqual(len(b), 2)
        self.assertEqual(sorted(b.sharpes()), [0.16, 0.58])                  # der alte Sharpe ist nicht weg
        self.assertEqual(b.varianten[k]["sharpe"], 0.16)
        self.assertEqual(b.varianten[k + " | Stand 1"]["sharpe"], 0.58)
        self.assertEqual(b.regeln(), ["Meine Idee", "Meine Idee (Stand 1)"])  # zaehlt als eigene Regel
        self.assertIn("12 von 12 vergangenen Jahren rechnen anders", b.umgebaut[0])
        b.eintragen("Meine Idee", {"x": 0}, 0.30, {j: w + 0.09 for j, w in alt.items()})   # noch ein Umbau
        self.assertEqual(sorted(e["sharpe"] for e in b.varianten.values()), [0.16, 0.30, 0.58])
        self.assertIn(k + " | Stand 2", b.varianten)

    def test_umbau_erkennung_grenzen(self):
        alt = {str(j): 0.05 for j in range(2010, 2020)}                      # 10 gemeinsame Jahre
        b = v.Versuchsbuch()
        b.eintragen("R", {}, 0.5, alt)
        b.eintragen("R", {}, 0.5, {**alt, "2012": 0.20, "2015": -0.10})      # 2 von 10 anders: noch kein Umbau
        self.assertEqual(len(b), 1)
        # Umbau in kleinen Schritten: Verglichen wird mit dem ZUERST gemerkten Stand, nicht mit dem letzten
        b.eintragen("R", {}, 0.5, {**alt, "2012": 0.20, "2015": -0.10, "2017": 0.0})   # 3 von 10
        self.assertEqual(len(b), 2)
        ohne = v.Versuchsbuch()
        ohne.eintragen("R", {}, 0.5)                                         # aelterer Eintrag ohne Jahre
        ohne.eintragen("R", {}, 0.1, alt)
        self.assertEqual((len(ohne), ohne.varianten["R | {}"]["jahre"]), (1, alt))
        ohne.eintragen("R", {}, 0.2)                                         # ohne Jahre: die alten bleiben stehen
        self.assertEqual(ohne.varianten["R | {}"]["jahre"], alt)
        fremd = v.Versuchsbuch()
        fremd.eintragen("R", {}, 0.5, {"2001": 0.1, "2002": 0.1})
        fremd.eintragen("R", {}, 0.5, {"2011": 0.1, "2012": 0.1})            # ganz andere Daten
        self.assertEqual(len(fremd), 2)

    def test_stand_merkt_fehlende_varianten_und_laesst_sich_nicht_auffuellen(self):
        """Fund (mittel): Die Sperre nach einem verlorenen Buch verglich nur zwei Zahlen. Beliebige neue
        Varianten fuellten die Zahl wieder auf, und die verlorenen Versuche waren still vergessen."""
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "pruefung5_stand.json"
            buch = v.Versuchsbuch()
            for i in range(6):
                buch.eintragen("Regel A", {"x": i}, i / 10)
            stand = v.VersuchsStand(pfad)
            self.assertEqual(stand.luecke(buch), "")
            stand.fortschreiben(buch, 0.8)
            neu = v.Versuchsbuch()                                           # Buch und Sicherung verloren
            for i in range(9):
                neu.eintragen("Regel B", {"y": i}, 0.1)                      # mehr Varianten als vorher, aber andere
            stand = v.VersuchsStand(pfad)
            self.assertIn("fehlen 6 Varianten", stand.luecke(neu))
            stand.fortschreiben(neu, 0.3)
            stand = v.VersuchsStand(pfad)
            self.assertIn("fehlen 6 Varianten", stand.luecke(neu))            # haelt auch im naechsten Lauf
            self.assertEqual((stand.anzahl, stand.huerde), (15, 0.8))        # die Huerde sinkt nicht mit
            for i in range(6):
                neu.eintragen("Regel A", {"x": i}, i / 10)                   # genau die fehlenden sind zurueck
            self.assertEqual(stand.luecke(neu), "")

    def test_stand_beschaedigt_sperrt_und_wird_nicht_ueberschrieben(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "pruefung5_stand.json"
            buch = v.Versuchsbuch()
            buch.eintragen("Regel A", {}, 0.5)
            for kaputt in ("{halb", '{"schluessel": "x", "anzahl": 1, "huerde": 0.5}',
                           '{"schluessel": [], "anzahl": true, "huerde": 0.5}',
                           '{"schluessel": [], "anzahl": 1, "huerde": NaN}', "[]"):
                pfad.write_text(kaputt, encoding="utf-8")
                stand = v.VersuchsStand(pfad)
                self.assertIn("nicht lesbar", stand.luecke(buch), kaputt)
                stand.fortschreiben(buch, 0.9)
                self.assertEqual(pfad.read_text(encoding="utf-8"), kaputt)   # das entscheidet der Besitzer

    def test_stand_uebernimmt_die_zahlen_aus_aelteren_laeufen(self):
        buch = v.Versuchsbuch()
        buch.eintragen("Regel A", {}, 0.5)
        stand = v.VersuchsStand(None, anzahl_vorher=6, huerde_vorher=0.7)
        self.assertIn("nur 1 Varianten, es waren aber schon einmal 6", stand.luecke(buch))
        self.assertEqual(stand.huerde, 0.7)
        stand.fortschreiben(buch, float("nan"))                              # keine Zahl: der Hoechstwert bleibt
        self.assertEqual(stand.huerde, 0.7)

    def test_huerde_faellt_nie_unter_ihren_hoechstwert(self):
        """Fund (mittel): Neue Regeln mit mittelmaessigem Sharpe senkten die Huerde (im Beispiel von 1,01
        auf 0,80), und im selben Lauf wurde mit der niedrigeren Huerde freigegeben."""
        sharpes = [1.2, -0.5, 0.9, -0.3, 0.6, 0.1, 0.8, -0.6]
        gruppen = ["A", "A", "B", "B", "C", "C", "D", "E"]
        vorher = v.erwartetes_maximum(sharpes, gruppen)
        neue = list(np.round(np.random.default_rng(1).normal(np.mean(sharpes), 0.03, 12), 3))
        alle, alle_gruppen = sharpes + neue, gruppen + [f"N{i}" for i in range(12)]
        self.assertLess(v.erwartetes_maximum(alle, alle_gruppen), vorher * 0.85)       # die Formel allein sinkt
        self.assertEqual(v.huerde_mit_hoechststand(alle, alle_gruppen, vorher), vorher)
        self.assertEqual(v.huerde_mit_hoechststand(sharpes, gruppen, 0.2), vorher)     # steigen darf sie
        self.assertTrue(np.isnan(v.huerde_mit_hoechststand([0.1, float("nan")], None, 0.5)))   # NaN bleibt NaN
        r = pd.Series(np.random.default_rng(3).normal(0.0006, 0.01, 2520))             # Sharpe um 1
        mit = v.deflated_sharpe(r, alle, alle_gruppen, mindest_huerde=vorher)
        ohne = v.deflated_sharpe(r, alle, alle_gruppen)
        self.assertGreater(mit.p_wert, ohne.p_wert)
        self.assertIn(f"Sharpe {vorher:.2f}", mit.beschreibung)

    def test_versuchsbuch_im_speicher_schreibt_nichts(self):
        b = v.Versuchsbuch()
        b.eintragen("Regel A", {"x": 1}, 0.5)
        b.speichern()                                                    # ohne Pfad: tut nichts
        self.assertEqual(len(b), 1)

    def test_zufallstest_erkennt_gutes_timing(self):
        d = kurse(ticker=("A",), seed=4)
        # "Hellseher" (nur fuer den Test): weiss, ob morgen tagsueber steigt
        tagsueber = d["A"]["Close"] / d["A"]["Open"] - 1
        g = pd.DataFrame({"A": (tagsueber.shift(-1) > 0).astype(float)})
        self.assertTrue(v.zufallstest(d, g, v.KEINE_KOSTEN, durchlaeufe=100).signifikant)
        # Immer investiert: Timing kann gar nicht besser sein als Zufall
        immer = pd.DataFrame({"A": 1.0}, index=d["A"].index)
        self.assertFalse(v.zufallstest(d, immer, v.KEINE_KOSTEN, durchlaeufe=50).signifikant)

    def test_zufallstest_zieht_auch_kleine_verschiebungen(self):
        """Fund der zweiten Gegenpruefung: Verschoben wurde nur um 10 % bis 90 % der Laenge. Die fast
        gleichen Spuren (ein paar Tage frueher oder spaeter) fehlten, die echte Spur sah zu gut aus."""
        n = 300
        index = pd.bdate_range("2020-01-01", periods=n)
        halb = n // 2                                            # erst steigt der Kurs, dann faellt er
        close = 100 * np.exp(np.cumsum(np.r_[np.full(halb, 0.004), np.full(n - halb, -0.004)]))
        d = {"A": pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close}, index=index)}
        g = pd.DataFrame({"A": 0.0}, index=index)
        g.iloc[5:halb + 5] = 1.0                                 # gutes Timing, aber fuenf Tage zu spaet
        # Wer um n-5 Tage verschiebt, liegt genau richtig und ist besser als die echte Spur. Diese
        # Verschiebung (und ihre Nachbarn) gab es frueher nicht: p waere dann 1 / (durchlaeufe + 1) gewesen.
        ergebnis = v.zufallstest(d, g, v.KEINE_KOSTEN, durchlaeufe=400, seed=0)
        self.assertGreater(ergebnis.p_wert, 1 / 401)
        # Besser sind nur die wenigen Nachbarn der richtigen Spur (rund 16 von 299 Verschiebungen)
        self.assertLess(ergebnis.p_wert, 0.10)
        # Eine Spur mit nur einer Zeile bricht nicht ab
        kurz = v.zufallstest({"A": d["A"].iloc[:2]}, g.iloc[:1], v.KEINE_KOSTEN, durchlaeufe=3)
        self.assertEqual(kurz.p_wert, 1.0)


class TestVerfall(unittest.TestCase):         # 20
    def setUp(self):
        self.rng = np.random.default_rng(11)
        self.backtest = pd.Series(self.rng.normal(0.001, 0.01, 2520))

    def test_gleich_gut_kein_alarm(self):
        live = pd.Series(self.rng.normal(0.001, 0.01, 252))
        self.assertNotEqual(v.verfall_pruefen(live, self.backtest).status, "abschalten")

    def test_dauerhaft_schlecht_abschalten(self):
        live = pd.Series(self.rng.normal(-0.001, 0.01, 1000))
        e = v.verfall_pruefen(live, self.backtest)
        self.assertEqual(e.status, "abschalten")
        self.assertIn("CUSUM", e.gruende[0])

    def test_drawdown_grenze(self):
        live = pd.Series([0.0] * 10 + [-0.05] * 5)
        self.assertEqual(v.verfall_pruefen(live, self.backtest, max_dd_grenze=0.15).status, "abschalten")

    def test_meldet_an_risiko_schicht(self):
        """Awas Entscheidung vom 22.11.2026: Der Alarm sperrt nur Kaeufe (Kaufsperre), er loest keinen Notaus aus."""
        from risiko import Order, RisikoManager
        rm = RisikoManager()
        rm.update(dt.date(2026, 11, 19), 10_000)
        live = pd.Series(self.rng.normal(-0.002, 0.01, 1000))
        v.verfall_an_risiko_melden(v.verfall_pruefen(live, self.backtest), rm)
        self.assertFalse(rm.ist_notaus())
        self.assertTrue(rm.kaufsperre)
        self.assertTrue(rm.kaufsperre_grund.startswith("Strategy Decay: CUSUM"))
        verkauf = Order("SPY", -1, 100, oeffnet=False)
        self.assertTrue(rm.pruefe_order(verkauf, dt.date(2026, 11, 19), {}, 10_000).erlaubt)

    def test_ohne_vorteil_der_vorlage_gelten_drawdown_grenze_und_rollender_sharpe_weiter(self):
        """Fund der Gegenpruefung zu Etappe 3: 'nicht pruefbar' schaltete auch die Drawdown-Grenze und den
        rollenden Sharpe ab. Beide haengen nicht an der Vorlage. Nur der CUSUM braucht einen Vorteil."""
        rng = np.random.default_rng(3)
        idx = pd.bdate_range("2024-01-01", periods=300)
        vorlage = pd.Series(rng.normal(0, 0.01, 300), index=idx)
        vorlage = vorlage - vorlage.mean() - 0.0002                       # Mittelwert sicher unter 0
        absturz = pd.Series(rng.normal(-0.01, 0.01, 200), index=pd.bdate_range("2025-03-03", periods=200))
        e = v.verfall_pruefen(absturz, vorlage, max_dd_grenze=0.25)
        self.assertEqual(e.status, "abschalten")
        self.assertTrue(any(g.startswith("Aktueller Drawdown") for g in e.gruende))
        self.assertTrue(any("keinen positiven Mittelwert" in g for g in e.gruende))
        e = v.verfall_pruefen(absturz, vorlage)                            # ohne Grenze: der rollende Sharpe
        self.assertEqual(e.status, "beobachten")
        self.assertTrue(any(g.startswith("Sharpe der letzten 126 Tage") for g in e.gruende))
        ruhig = pd.Series(rng.normal(0.001, 0.005, 200), index=absturz.index)
        self.assertEqual(v.verfall_pruefen(ruhig, vorlage, max_dd_grenze=0.25).status, "nicht_pruefbar")

    def test_vorlage_ohne_vorteil_ist_nicht_pruefbar_und_loest_keinen_notaus_aus(self):
        """Fund der Bestandsaufnahme vom 21.11.2026: Hatte die Vorlage keinen positiven Mittelwert, hiess das
        Ergebnis sofort 'abschalten', egal wie die neuen Renditen aussahen. Im Abendlauf schrieb das NOTAUS.txt.
        Die Vorlage dort sind nur etwa 400 Tage: Ein Mittelwert unter null kommt dabei oft vor."""
        from risiko import RisikoManager
        live = pd.Series(self.rng.normal(0.001, 0.01, 252))
        for vorlage in (pd.Series(self.rng.normal(-0.0005, 0.01, 400)), pd.Series([0.0] * 400),
                        pd.Series(dtype=float)):
            e = v.verfall_pruefen(live, vorlage)
            self.assertEqual(e.status, "nicht_pruefbar")
            self.assertIn("keinen positiven Mittelwert", e.gruende[0])
            rm = RisikoManager()
            v.verfall_an_risiko_melden(e, rm)
            self.assertFalse(rm.ist_notaus())
            self.assertFalse(rm.kaufsperre)                     # und seit 22.11.2026 auch keine Kaufsperre
        self.assertTrue(str(e).startswith("NICHT PRUEFBAR: "))

    def test_sehr_gute_vorlage_bricht_nicht_mit_rechenfehler_ab(self):
        """Fund der Bestandsaufnahme vom 21.11.2026: Ab einem Jahres-Sharpe der Vorlage ueber etwa 2,25 lief
        math.exp in der Schwellen-Rechnung ueber (OverflowError). Der Abendlauf brach damit ab."""
        for sharpe in (2.0, 2.5, 4.0, 8.0, 30.0):
            tag = sharpe / math.sqrt(v.TAGE_PRO_JAHR) * 0.01
            vorlage = pd.Series(self.rng.normal(tag, 0.01, 2520))
            e = v.verfall_pruefen(pd.Series(self.rng.normal(tag, 0.01, 252)), vorlage)
            self.assertTrue(math.isfinite(e.schwelle) and e.schwelle > 0, sharpe)
            self.assertNotEqual(e.status, "abschalten", sharpe)              # gleich gut: kein Alarm
            schlecht = v.verfall_pruefen(pd.Series(self.rng.normal(-tag, 0.01, 1000)), vorlage)
            self.assertEqual(schlecht.status, "abschalten", sharpe)          # der Check sieht weiter hin

    def test_schwelle_haelt_die_vorgegebene_fehlalarm_zeit(self):
        """Die Schwelle h loest die Gleichung von Siegmund. Unterhalb der alten Ueberlauf-Grenze ist sie
        dieselbe wie vorher, darueber gab es vorher gar kein Ergebnis."""
        for k in (0.01, 0.03, 0.07, 0.14, 0.5, 2.0):
            h = v._cusum_schwelle(k, 2520)
            x = 2 * k * h
            self.assertAlmostEqual((math.exp(x) - x - 1) / (2 * k * k) / 2520, 1.0, places=6, msg=str(k))


class TestVorhersagen(unittest.TestCase):     # 18
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.g = VorhersageGedaechtnis(self.ordner.name)
        self.jetzt = dt.datetime(2026, 11, 17, 20, 0, tzinfo=dt.timezone.utc)

    def tearDown(self):
        self.ordner.cleanup()

    def speichere(self, richtung=1, ziel="2026-12-17", w=0.6):
        return self.g.speichern("SMA200", "SPY", "2026-11-17", 100.0, ziel, richtung,
                                wahrscheinlichkeit=w, jetzt=self.jetzt)

    def test_rueckwirkend_verboten(self):
        with self.assertRaises(ValueError):
            self.speichere(ziel="2026-11-10")

    def test_auswerten_und_statistik(self):
        self.speichere(+1)
        self.speichere(-1)
        self.speichere(+1, ziel="2027-06-01")                  # noch nicht faellig
        kurse = {"SPY": pd.Series([100.0, 105.0], index=pd.to_datetime(["2026-11-17", "2026-12-17"]))}
        self.assertEqual(self.g.auswerten(kurse), 2)
        self.assertEqual(self.g.auswerten(kurse), 0)            # nichts doppelt
        s = self.g.statistik()
        self.assertEqual(s["ausgewertet"], 2)
        self.assertEqual(s["offen"], 1)
        self.assertEqual(s["Trefferquote"], 0.5)
        self.assertAlmostEqual(s["Brier-Score (0 = perfekt, 0.25 = Muenzwurf)"], (0.4 ** 2 + 0.6 ** 2) / 2)

    def test_manipulation_faellt_auf(self):
        self.speichere(+1)
        self.speichere(+1)
        self.assertEqual(self.g.pruefe_integritaet(), [])
        text = self.g.datei.read_text(encoding="utf-8").replace(";1;0.6000;", ";-1;0.6000;", 1)
        self.g.datei.write_text(text, encoding="utf-8")
        self.assertTrue(self.g.pruefe_integritaet())

    def test_halbe_zeile_am_ende_zaehlt_nicht_und_bricht_nichts(self):
        """Fund der Bestandsaufnahme vom 21.11.2026: Brach ein Lauf mitten im Schreiben ab, klebte der naechste
        Eintrag an der halben Zeile, und danach liess sich die Datei nicht mehr lesen."""
        erste = self.speichere(+1)
        ganz = self.g.datei.read_bytes()
        self.speichere(-1)
        zweite_zeile = self.g.datei.read_bytes()[len(ganz):]
        for schnitt in (5, len(zweite_zeile) - 8, len(zweite_zeile) - 3):   # mitten drin, im Pruefwert, davor
            with self.subTest(schnitt=schnitt):
                self.g.datei.write_bytes(ganz + zweite_zeile[:schnitt])
                self.g.ausgang_datei.unlink(missing_ok=True)
                self.assertEqual(list(self.g.alle()["id"]), [erste])           # die halbe Zeile zaehlt nicht
                neue = self.speichere(+1, ziel="2027-01-15")
                self.assertEqual(list(self.g.alle()["id"]), [erste, neue])
                fehler = self.g.pruefe_integritaet()
                self.assertEqual(len(fehler), 1, fehler)                       # nur die halbe Zeile, keine Kette
                self.assertRegex(fehler[0], r"^Zeile 3 \(V0.*\): unvollstaendig oder kaputt")
                kurse = {"SPY": pd.Series([100.0, 105.0, 99.0],
                                          index=pd.to_datetime(["2026-11-17", "2026-12-17", "2027-01-15"]))}
                self.assertEqual(self.g.auswerten(kurse), 2)
                self.assertEqual(self.g.statistik()["ausgewertet"], 2)
        # Fehlen nur die Zeichen fuer das Zeilenende, ist die Zeile ganz und zaehlt
        self.g.datei.write_bytes(ganz + zweite_zeile.rstrip(b"\r\n"))
        self.assertEqual(len(self.g.alle()), 2)
        self.speichere(+1, ziel="2027-01-15")
        self.assertEqual((len(self.g.alle()), self.g.pruefe_integritaet()), (3, []))

    def test_leere_datei_bekommt_eine_kopfzeile(self):
        self.g.datei.write_bytes(b"")
        self.g.ausgang_datei.write_bytes(b"")
        self.assertEqual(len(self.g.alle()), 0)
        self.assertEqual(self.g.statistik(), {"ausgewertet": 0, "offen": 0})
        self.speichere(+1)
        self.assertEqual(self.g.datei.read_text(encoding="utf-8").splitlines()[0], ";".join(vh.FELDER))
        self.assertEqual(self.g.pruefe_integritaet(), [])
        kurse = {"SPY": pd.Series([100.0, 105.0], index=pd.to_datetime(["2026-11-17", "2026-12-17"]))}
        self.assertEqual(self.g.auswerten(kurse), 1)
        self.assertEqual(self.g.ausgang_datei.read_text(encoding="utf-8").splitlines()[0],
                         ";".join(vh.AUSGANG_FELDER))
        self.assertEqual(self.g.statistik()["Trefferquote"], 1.0)

    def test_halbe_zeile_bei_den_ausgaengen(self):
        self.speichere(+1)
        self.speichere(-1, ziel="2027-01-15")
        kurse = {"SPY": pd.Series([100.0, 105.0], index=pd.to_datetime(["2026-11-17", "2026-12-17"]))}
        self.assertEqual(self.g.auswerten(kurse), 1)
        text = self.g.ausgang_datei.read_bytes()
        self.g.ausgang_datei.write_bytes(text[:-6])                  # der Ausgang wurde nur halb geschrieben
        self.assertEqual(len(self.g.ausgaenge()), 0)
        self.assertEqual(self.g.auswerten(kurse), 1)                 # also noch einmal auswerten
        kurse["SPY"].loc[pd.Timestamp("2027-01-15")] = 99.0
        self.assertEqual(self.g.auswerten(kurse), 1)
        self.assertEqual(sorted(self.g.ausgaenge()["treffer"]), ["1", "1"])

    def test_abgeschnittener_umlaut_macht_nur_seine_zeile_kaputt(self):
        """Fund der Gegenpruefung zu Etappe 3: Brach das Schreiben mitten in einem Umlaut ab, liess sich die
        ganze Datei nicht mehr lesen (UnicodeDecodeError), auch kein neuer Eintrag ging mehr."""
        erste = self.speichere(+1)
        ganz = self.g.datei.read_bytes()
        self.g.speichern("SMA200", "SPY", "2026-11-17", 100.0, "2026-12-17", 1, jetzt=self.jetzt,
                         kommentar="Ruecksetzer \u00fcber 200")
        roh = self.g.datei.read_bytes()
        schnitt = roh.index("\u00fc".encode("utf-8")) + 1                 # zwischen den zwei Bytes des Umlauts
        self.g.datei.write_bytes(roh[:schnitt])
        self.assertEqual(list(self.g.alle()["id"]), [erste])
        self.assertEqual(len(self.g.pruefe_integritaet()), 1)
        neue = self.speichere(+1, ziel="2027-01-15")
        self.assertEqual(list(self.g.alle()["id"]), [erste, neue])
        self.assertTrue(self.g.datei.read_bytes().startswith(ganz))         # nichts Altes veraendert

    def test_bom_am_anfang_ist_kein_fehler(self):
        """Fund der Gegenpruefung zu Etappe 3: Speichert Excel oder ein Editor die Datei mit BOM, galt die
        Kopfzeile als kaputt, und der naechste Eintrag schrieb eine zweite Kopfzeile mitten in die Datei."""
        self.speichere(+1)
        kurse = {"SPY": pd.Series([100.0, 105.0], index=pd.to_datetime(["2026-11-17", "2026-12-17"]))}
        self.g.auswerten(kurse)
        for datei in (self.g.datei, self.g.ausgang_datei):
            datei.write_bytes(b"\xef\xbb\xbf" + datei.read_bytes())
        self.assertEqual(self.g.pruefe_integritaet(), [])
        self.assertEqual(self.g.statistik()["ausgewertet"], 1)
        self.speichere(-1, ziel="2027-01-15")
        self.assertEqual(self.g.datei.read_text(encoding="utf-8-sig").count("erstellt_utc"), 1)
        self.assertEqual((len(self.g.alle()), self.g.pruefe_integritaet()), (2, []))

    def test_aeltere_datei_mit_zeilenende_im_feld_liest_wie_vorher(self):
        """Aeltere Fassungen ersetzten im Kommentar nur \\n. Ein \\r blieb im Feld (in Anfuehrungszeichen).
        Das darf die Zeile nicht teilen, und die Kette muss halten."""
        zeile = {"id": "V00001", "erstellt_utc": "2026-11-17T20:00:00", "strategie": "SMA200", "version": "1",
                 "ticker": "SPY", "basis_datum": "2026-11-17", "basis_kurs": "100", "ziel_datum": "2026-12-17",
                 "richtung": "1", "wahrscheinlichkeit": "", "kommentar": "Stop eng\r nach Fed", "vorher_hash": "start"}
        zeile["hash"] = vh._hash(zeile)
        with open(self.g.datei, "w", encoding="utf-8", newline="") as f:  # so schrieb die alte Fassung
            w = csv.DictWriter(f, fieldnames=vh.FELDER, delimiter=";")
            w.writeheader()
            w.writerow(zeile)
        self.assertIn(b'"Stop eng\r nach Fed"', self.g.datei.read_bytes())
        self.assertEqual(self.g.alle()["kommentar"].tolist(), ["Stop eng\r nach Fed"])
        self.speichere(+1, ziel="2027-01-15")
        self.assertEqual((len(self.g.alle()), self.g.pruefe_integritaet()), (2, []))
        # Neue Eintraege ersetzen alle Zeichen, die eine Zeile trennen koennten, in jedem Textfeld
        nummer = self.g.speichern("SMA\n200", "SPY\x0c", "2026-11-17", 100.0, "2027-01-15", 1, jetzt=self.jetzt,
                                  kommentar="Seite 1\x0cSeite 2\u2028Ende")
        self.assertEqual(self.g.alle().set_index("id").loc[nummer, ["strategie", "ticker", "kommentar"]].tolist(),
                         ["SMA 200", "SPY ", "Seite 1 Seite 2 Ende"])
        self.assertEqual(self.g.pruefe_integritaet(), [])

    def alte_zeilen(self, *strategien):
        """Zeilen so, wie die Fassung vor Etappe 3 sie schrieb: strategie unbereinigt, in Anfuehrungszeichen,
        wenn noetig. Rueckgabe: die Bytes der Datei."""
        vorher = "start"
        with open(self.g.datei, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=vh.FELDER, delimiter=";")
            w.writeheader()
            for nr, strategie in enumerate(strategien, start=1):
                zeile = {"id": f"V{nr:05d}", "erstellt_utc": "2026-11-17T20:00:00", "strategie": strategie,
                         "version": "1", "ticker": "SPY", "basis_datum": "2026-11-17", "basis_kurs": "100",
                         "ziel_datum": "2026-12-17", "richtung": "1", "wahrscheinlichkeit": "", "kommentar": "",
                         "vorher_hash": vorher}
                zeile["hash"] = vorher = vh._hash(zeile)
                w.writerow(zeile)
        return self.g.datei.read_bytes()

    def test_aeltere_zeilen_mit_crlf_oder_mehreren_zeilenenden_im_feld_lesen_wie_vorher(self):
        """Fund der Pruefung der Reparaturen vom 21.11.2026: Ein \r\n im Feld kam ohne \r zurueck (falscher
        Hinweis 'nachtraeglich veraendert'), und zwei Zeilenenden in einem Feld zerlegten die Zeile."""
        self.alte_zeilen("SMA\r\n200", "a\nb\nc", "SMA\n\n200", "SMA200")
        self.assertEqual(self.g.alle()["strategie"].tolist(), ["SMA\r\n200", "a\nb\nc", "SMA\n\n200", "SMA200"])
        self.assertEqual(self.g.pruefe_integritaet(), [])

    def test_halbe_zeile_schluckt_nie_die_naechste_ganze(self):
        """Fund der Pruefung der Reparaturen vom 21.11.2026: Eine halbe Zeile, abgeschnitten in einem Feld mit
        Anfuehrungszeichen, wurde mit der naechsten ganzen Zeile zusammengesetzt, wenn auch die eines hatte."""
        roh = self.alte_zeilen("SMA200", 'Regel "Gold"', 'Regel "Silber"')
        zeilen = roh.split(b"\r\n")
        halb = zeilen[2][:zeilen[2].index(b"Gold")]                       # mitten im Feld abgeschnitten
        self.g.datei.write_bytes(b"\r\n".join([zeilen[0], zeilen[1], halb, zeilen[3], b""]))
        alle = self.g.alle()
        self.assertEqual(alle["id"].tolist(), ["V00001", "V00003"])
        self.assertEqual(alle["strategie"].tolist(), ["SMA200", 'Regel "Silber"'])
        fehler = self.g.pruefe_integritaet()
        self.assertTrue(any(f.startswith("Zeile 3") for f in fehler), fehler)

    def test_eine_riesige_nummer_wird_nicht_immer_wieder_vergeben(self):
        """Fund der Pruefung der Reparaturen vom 21.11.2026: Gelesen wurden hoechstens neun Ziffern. Nach einer
        Zeile V999999999 bekam jede neue Vorhersage dieselbe Nummer V1000000000."""
        self.speichere(+1)
        with open(self.g.ausgang_datei, "a", encoding="utf-8") as f:
            f.write("V999999999;2026-12-17T20:00:00;105;0.05;1\n")
        erste = self.g.speichern("SMA200", "SPY", "2026-11-17", 100.0, "2027-01-15", 1, jetzt=self.jetzt)
        zweite = self.g.speichern("SMA200", "SPY", "2026-11-17", 100.0, "2027-01-16", 1, jetzt=self.jetzt)
        self.assertEqual((erste, zweite), ("V1000000000", "V1000000001"))

    def test_nummer_einer_halben_zeile_wird_nie_neu_vergeben(self):
        """Fund der Gegenpruefung zu Etappe 3: Die neue Nummer war 'Zahl der ganzen Zeilen + 1'. Zaehlte eine
        Zeile nicht mehr, bekam die naechste Vorhersage ihre Nummer und erbte ihren Ausgang."""
        self.speichere(+1)
        self.speichere(+1)
        kurse = {"SPY": pd.Series([100.0, 105.0], index=pd.to_datetime(["2026-11-17", "2026-12-17"]))}
        self.assertEqual(self.g.auswerten(kurse), 2)                        # V00002 hat schon einen Ausgang
        self.g.datei.write_bytes(self.g.datei.read_bytes()[:-6])            # ihr Pruefwert ist abgeschnitten
        self.assertEqual(list(self.g.alle()["id"]), ["V00001"])
        neue = self.g.speichern("SMA200", "SPY", "2026-11-17", 105.0, "2027-01-15", 1, jetzt=self.jetzt)
        self.assertEqual(neue, "V00003")
        s = self.g.statistik()
        self.assertEqual((s["ausgewertet"], s["offen"]), (1, 1))

    def test_kommentar_mit_anfuehrungszeichen_und_zeilenumbruch(self):
        self.g.speichern("SMA200", "SPY", "2026-11-17", 100.0, "2026-12-17", 1, jetzt=self.jetzt,
                         kommentar='Stop "eng";\r\nzweite Zeile')
        self.assertEqual(self.g.alle()["kommentar"].iloc[0], "Stop 'eng',  zweite Zeile")
        self.assertEqual(self.g.pruefe_integritaet(), [])


if __name__ == "__main__":
    unittest.main()
