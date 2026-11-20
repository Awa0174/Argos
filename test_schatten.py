"""
Tests fuer schatten_auswerten.py, ohne Internet.
Start:  python -m unittest test_schatten.py -v
"""
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

import regeln as rg
import schatten_auswerten as sa
import validierung as v


def kurse(ticker, tage=80, drift=0.002, start="2026-01-05"):
    """Ruhig steigende Kurse ohne Zufall: Open = Schluss des Vortags."""
    index = pd.bdate_range(start, periods=tage)
    daten = {}
    for k, t in enumerate(ticker):
        close = 100 * np.exp(np.cumsum(np.full(tage, drift * (k + 1))))
        opn = np.concatenate([[100.0], close[:-1]])
        daten[t] = pd.DataFrame({"Open": opn, "High": close, "Low": opn, "Close": close}, index=index)
    return daten


def stimmen(zeilen):
    """zeilen: (lauf, regel, ziel, freigegeben, gewicht, datum)"""
    df = pd.DataFrame(zeilen, columns=["lauf", "regel", "ziel", "freigegeben", "gewicht", "datum"])
    df["datum"] = pd.to_datetime(df["datum"])
    return df


class TestSchatten(unittest.TestCase):
    def setUp(self):
        self.kurse = kurse(["GLD", "SPY"])
        self.tage = self.kurse["GLD"].index

    def test_immer_investiert_ist_halten_minus_einstieg(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Immer drin", "GLD", 0, 1.0, t) for t in self.tage[:-1]])
        e = sa.auswerten(st, self.kurse).iloc[0]
        # Entscheidung am Abend von Tag 0, Kauf zur Eroeffnung von Tag 1 (= Schluss Tag 0)
        erwartet = self.kurse["GLD"]["Close"].iloc[-1] / self.kurse["GLD"]["Close"].iloc[0] - 1
        self.assertAlmostEqual(e["Rendite"], erwartet, delta=0.003)          # bis auf die Kosten des Einstiegs
        self.assertLess(e["Rendite"], erwartet)
        self.assertEqual(e["Tage"], len(self.tage) - 1)
        self.assertIn("zu kurz", e["Hinweis"])

    def test_immer_cash_bringt_nichts(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Nie drin", "GLD", 0, 0.0, t) for t in self.tage[:-1]])
        e = sa.auswerten(st, self.kurse).iloc[0]
        self.assertEqual(e["Rendite"], 0.0)
        self.assertGreater(e["Halten"], 0.1)

    def test_entscheidung_wirkt_erst_am_naechsten_tag(self):
        # Erst ab Tag 40 investiert: Der Gewinn von Tag 40 selbst darf NICHT mitzaehlen
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Spaet", "GLD", 0, float(i >= 40), t)
                      for i, t in enumerate(self.tage[:-1])])
        e = sa.auswerten(st, self.kurse).iloc[0]
        c = self.kurse["GLD"]["Close"]
        erwartet = c.iloc[-1] / c.iloc[40] - 1
        self.assertAlmostEqual(e["Rendite"], erwartet, delta=0.003)

    def test_luecken_gelten_als_letzte_entscheidung_und_werden_gemeldet(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Mit Pause", "GLD", 0, 1.0, t)
                      for i, t in enumerate(self.tage[:-1]) if not 20 <= i < 45])
        e = sa.auswerten(st, self.kurse).iloc[0]
        self.assertIn("Luecke", e["Hinweis"])
        self.assertGreater(e["Rendite"], 0.1)                                # blieb investiert

    def test_korb_regel_ueber_mehrere_maerkte(self):
        zeilen = []
        for t in self.tage[:-1]:
            zeilen += [(f"{t:%Y-%m-%d} 22:00", "Korb", "GLD", 0, 0.5, t), (f"{t:%Y-%m-%d} 22:00", "Korb", "SPY", 0, 0.0, t)]
        e = sa.auswerten(stimmen(zeilen), self.kurse).iloc[0]
        self.assertEqual(e["Maerkte"], 2)
        halb_gold = 0.5 * (self.kurse["GLD"]["Close"].iloc[-1] / self.kurse["GLD"]["Close"].iloc[0] - 1)
        self.assertAlmostEqual(e["Rendite"], halb_gold, delta=0.01)
        self.assertGreater(e["Halten"], e["Rendite"])                        # Vergleich haelt BEIDE Maerkte

    def test_fehlende_kurse_werden_gemeldet(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Fremd", "XYZ", 0, 1.0, t) for t in self.tage[:-1]])
        tab = sa.auswerten(st, self.kurse)
        self.assertIn("keine Kurse", tab.iloc[0]["Hinweis"])
        self.assertIn("Noch nichts auszuwerten", sa.bericht(tab))

    def test_datei_lesen_letzter_lauf_zaehlt(self):
        r = rg.Regel("SMA 200 (GLD)", "Grundregel", "GLD", v.sma_strategie, [{"sma": 5}], {"sma": 5},
                     {"GLD": self.kurse["GLD"]})
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "stimmen.csv"
            st = rg.stimmen_heute([r], {}, heute=self.tage[-1])
            rg.stimmen_protokollieren(st, datei)
            st[0]["gewicht"] = 0.25                                           # zweiter Lauf am selben Tag
            rg.stimmen_protokollieren(st, datei)
            fehler = dict(st[0], gewicht=None, datum=None, fehler="kaputt")   # Zeile ohne Gewicht
            rg.stimmen_protokollieren([fehler], datei)
            gelesen = sa.stimmen_lesen(datei)
        self.assertEqual(len(gelesen), 1)
        self.assertEqual(gelesen.iloc[0]["regel"], "SMA 200 (GLD)")
        self.assertIn(gelesen.iloc[0]["gewicht"], (0.25, 1.0, 0.0))

    def test_uebungsregel_ist_im_bericht_als_uebung_zu_erkennen(self):
        zeilen = []
        for t in self.tage[:-1]:
            lauf = f"{t:%Y-%m-%d} 22:00"
            zeilen += [(lauf, "Bestanden", "GLD", 1, 0, 1.0, t), (lauf, "Uebt nur", "SPY", 0, 1, 1.0, t),
                       (lauf, "Schatten", "GLD", 0, 0, 0.0, t)]
        st = pd.DataFrame(zeilen, columns=["lauf", "regel", "ziel", "freigegeben", "uebung", "gewicht", "datum"])
        tab = sa.auswerten(st, self.kurse).set_index("Regel")
        self.assertEqual(tab["freigegeben"].to_dict(), {"Bestanden": "ja", "Uebt nur": "Uebung", "Schatten": "-"})
        self.assertIn("Uebung = handelt mit Spielgeld", sa.bericht(tab.reset_index()))

    def test_aeltere_datei_ohne_spalte_uebung_bleibt_lesbar(self):
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "stimmen.csv"
            datei.write_text("lauf;regel;bereich;ziel;mt5;freigegeben;gewicht;datum;fehler\n"
                             "2026-01-05 22:00;Alt;Test;GLD;XAUUSD;1;1.0;2026-01-05;\n", encoding="utf-8")
            gelesen = sa.stimmen_lesen(datei)
        self.assertEqual((gelesen.iloc[0]["freigegeben"], gelesen.iloc[0]["uebung"]), (1, 0))

    def test_unsicherheit_schrumpft_mit_der_zeit(self):
        self.assertGreater(sa.unsicherheit(0.5, 63), 3.5)                    # ein Vierteljahr: etwa +/- 4
        self.assertLess(sa.unsicherheit(0.5, 252 * 4), 1.1)

    def test_demo_lauf(self):
        text = sa.main(["--demo"])
        self.assertIn("KUENSTLICHE", text)
        self.assertIn("zu kurz", text)
        self.assertIn("ACHTUNG", text)


if __name__ == "__main__":
    unittest.main()
