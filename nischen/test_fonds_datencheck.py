"""Tests fuer nischen/fonds_datencheck.py. Nur kuenstliche Daten, ohne Netz, nichts im Projektordner."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from nischen import fonds_datencheck as fc


def _reihe(von, bis):
    tage = pd.bdate_range(von, bis)
    return pd.DataFrame({"Close": 10.0, "Volume": 20_000.0}, index=tage)


class TestFondsDatencheck(unittest.TestCase):
    def test_liste_ist_fest_und_ohne_doppelte(self):
        self.assertEqual(len(fc.KANDIDATEN), len(set(fc.KANDIDATEN)))
        self.assertGreater(len(fc.KANDIDATEN), 100)
        self.assertEqual(fc.nav_symbol("PDI"), "XPDIX")

    def test_zaehlt_gemeinsame_tage_und_fragt_nie_nach_2022(self):
        anfragen = []

        def laden(symbol, von, bis):
            anfragen.append((symbol, von, bis))
            return _reihe("2012-01-02", "2022-12-30") if symbol.startswith("X") else _reihe("2008-01-01", "2022-12-30")
        e = fc.fonds_pruefen(laden, "ABC")
        self.assertEqual([a[0] for a in anfragen], ["ABC", "XABCX"])
        self.assertTrue(all(a[2] <= fc.BIS for a in anfragen))
        self.assertEqual(e["gemeinsam"], e["nav_tage"])
        self.assertEqual((e["von"], e["bis"]), (dt.date(2012, 1, 2), dt.date(2022, 12, 30)))
        self.assertEqual(e["umsatz"], 200_000.0)

    def test_fonds_ohne_fondswert_und_fehler(self):
        leer = pd.DataFrame(columns=["Close", "Volume"])
        e = fc.fonds_pruefen(lambda s, v, b: leer if s.startswith("X") else _reihe("2010-01-01", "2022-12-30"), "ABC")
        self.assertEqual((e["nav_tage"], e["gemeinsam"], e["von"]), (0, 0, None))

        def kaputt(*a):
            raise RuntimeError("Yahoo nicht erreichbar")
        self.assertEqual(fc.fonds_pruefen(kaputt, "ABC")["fehler"], "Yahoo nicht erreichbar")

    def test_holdout_sperre(self):
        with self.assertRaises(ValueError):
            fc.yahoo_laden("ABC", fc.VON, dt.date(2023, 1, 1))

        def holdout(*a):
            raise ValueError("Holdout")
        with self.assertRaises(ValueError):
            fc.fonds_pruefen(holdout, "ABC")

    def test_zusammenfassung(self):
        lang = {"ticker": "A", "kurs_tage": 4000, "nav_tage": 4000, "gemeinsam": 2520, "von": dt.date(2010, 1, 4),
                "bis": dt.date(2022, 12, 30), "umsatz": 1e6, "fehler": ""}
        kurz = dict(lang, ticker="B", gemeinsam=2519, von=dt.date(2016, 1, 4))
        ohne = dict(lang, ticker="C", nav_tage=0, gemeinsam=0, von=None, bis=None)
        s = fc.zusammenfassung([lang, kurz, ohne])
        self.assertEqual((s["fonds"], s["mit_kurs"], s["mit_nav"], s["mit_beidem"], s["lang_genug"]), (3, 3, 2, 2, 1))
        self.assertEqual((s["start_bis_2010"], s["start_bis_2015"]), (1, 1))

    def test_demo_schreibt_bericht_ohne_renditen(self):
        with tempfile.TemporaryDirectory() as ordner:
            self.assertEqual(fc.main(["--demo", "--ausgabe", ordner]), 0)
            text = (Path(ordner) / "fonds_datencheck_demo.md").read_text(encoding="utf-8")
            self.assertIn("KÜNSTLICHE DATEN", text)
            self.assertNotIn("Rendite pro", text)
            self.assertFalse((Path(ordner) / "fonds_datencheck.md").exists())


if __name__ == "__main__":
    unittest.main()
