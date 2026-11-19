"""
Tests fuer den Gesamtmotor (motor.py), die Demo-Welt und das Startskript. Laufen ohne Internet.
Start:  python -m unittest nachrichten.test_motor -v
"""
import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from nachrichten import motor, starten
from nachrichten.demo import demo_welt
from nachrichten.meldung import Meldung


class Motor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.welt = demo_welt(tage=200, seed=3)
        cls.tab = motor.analysiere(cls.welt["meldungen"])

    def test_eine_zeile_je_meldung_mit_allen_spalten(self):
        self.assertEqual(len(self.tab), len(self.welt["meldungen"]))
        for spalte in ("verfuegbar_ab", "zeitwarnungen", "dubletten_gruppe", "erstfassung", "kategorie", "geschichte",
                       "quellen_status", "unabhaengig", "neuigkeit", "primaer_status", "stimmung", "sprache",
                       "sprach_geschichte", "zaehlt"):
            self.assertIn(spalte, self.tab.columns)
        self.assertFalse(self.tab["kategorie"].isna().any())

    def test_kopien_und_falsche_zahlen_zaehlen_nicht(self):
        kopien = self.tab[~self.tab["erstfassung"]]
        self.assertGreater(len(kopien), 0)
        self.assertFalse(kopien["zaehlt"].any())
        eil = self.tab[self.tab["quelle"] == "eilmeldung.example"]
        self.assertTrue((eil["primaer_status"] == "zahlen_abweichend").all())
        self.assertFalse(eil["zaehlt"].any())

    def test_zinsentscheide_werden_gefunden(self):
        fed = self.tab[self.tab["quelle"] == "federalreserve.gov"]
        self.assertEqual(len(fed), (self.welt["geplant"]["art"] == "zins").sum())
        self.assertTrue((fed["kategorie"] == "zinspolitik").all())
        self.assertTrue(fed["zaehlt"].all())

    def test_tagesmerkmale(self):
        tm = motor.tagesmerkmale(self.tab, self.welt["handelstage"])
        self.assertEqual(len(tm), len(self.welt["handelstage"]))
        self.assertEqual(tm["meldungen_roh"].sum(), len(self.tab))
        self.assertLessEqual(tm["ereignisse_gesamt"].sum(), tm["belege"].sum())
        self.assertLess(tm["belege"].sum(), tm["meldungen_roh"].sum())
        self.assertGreater(tm["ereignisse_zinspolitik"].sum(), 0)

    def test_kein_blick_in_die_zukunft(self):
        self.assertEqual(motor.pruefe_motor_lookahead(self.welt["meldungen"], self.welt["handelstage"], stichproben=5), [])

    def test_lookahead_pruefung_schlaegt_an(self):
        # Eine "Meldung", deren Kategorie erst spaeter feststeht, wird simuliert, indem wir die
        # Funktion so manipulieren, dass sie die Zahl ALLER Meldungen in jeden Tag schreibt.
        original = motor.tagesmerkmale

        def betrug(tabelle, handelstage, **kw):
            erg = original(tabelle, handelstage, **kw)
            erg["ereignisse_gesamt"] = len(tabelle)
            return erg
        motor.tagesmerkmale = betrug
        try:
            self.assertNotEqual(motor.pruefe_motor_lookahead(self.welt["meldungen"], self.welt["handelstage"], stichproben=3), [])
        finally:
            motor.tagesmerkmale = original

    def test_leer(self):
        self.assertTrue(motor.analysiere([]).empty)
        tm = motor.tagesmerkmale(pd.DataFrame(), pd.bdate_range("2026-01-01", periods=3))
        self.assertEqual(tm["ereignisse_gesamt"].sum(), 0)

    def test_nachricht_nach_handelsschluss_zaehlt_am_naechsten_tag(self):
        m = Meldung(titel="Retailer files for Chapter 11 bankruptcy", quelle="a.com",
                    veroeffentlicht="2026-11-18T21:30:00Z", erfasst="2026-11-18T21:31:00Z")   # 16:30 New York
        tm = motor.tagesmerkmale(motor.analysiere([m]), pd.bdate_range("2026-11-17", periods=4))
        self.assertEqual(tm["ereignisse_insolvenz"].tolist(), [0, 0, 1, 0])


class Startskript(unittest.TestCase):
    def test_demo_laeuft_und_schreibt_bericht(self):
        alt = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                with contextlib.redirect_stdout(io.StringIO()) as aus:
                    starten.main(["--demo"])
                text = Path("nachrichten_bericht.txt").read_text(encoding="utf-8")
            finally:
                os.chdir(alt)
        for ueberschrift in ("(41)", "(42)", "(43)", "(44)", "(45)", "(46)", "(47)", "(48)", "(49)", "(50)"):
            self.assertIn(ueberschrift, text)
        self.assertIn("BESTANDEN", text)
        self.assertIn("erfunden", aus.getvalue())

    def test_leeres_archiv_bricht_verstaendlich_ab(self):
        alt = os.getcwd()
        with tempfile.TemporaryDirectory() as d:
            os.chdir(d)
            try:
                with self.assertRaises(SystemExit) as e:
                    starten.main(["--archiv"])
            finally:
                os.chdir(alt)
        self.assertIn("leer", str(e.exception))


if __name__ == "__main__":
    unittest.main()
