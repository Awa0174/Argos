"""
Tests fuer die Regel-Zentrale (regeln.py) und die Pruefung (regeln_pruefen.py), ohne Internet.
Start:  python -m unittest test_regeln.py -v
"""
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

import regeln as rg
import regeln_pruefen as rp
import validierung as v
from backtest_mit_risiko import demo_daten


def stimme(regel, mt5, frei, gewicht, fehler=""):
    return {"regel": regel, "bereich": "Test", "ziel": "X", "mt5": mt5, "freigegeben": frei,
            "gewicht": gewicht, "datum": pd.Timestamp("2026-11-19"), "fehler": fehler}


class TestEntscheiden(unittest.TestCase):
    def test_ohne_freigegebene_regel_nicht_investiert(self):
        e = rg.entscheiden([stimme("a", "XAUUSD", False, 1.0)], ["XAUUSD"])["XAUUSD"]
        self.assertIs(e.investiert, False)
        self.assertIn("keine freigegebene Regel", e.text)

    def test_schattenregeln_zaehlen_nicht(self):
        st = [stimme("frei", "XAUUSD", True, 0.0), stimme("schatten1", "XAUUSD", False, 1.0),
              stimme("schatten2", "XAUUSD", False, 1.0)]
        e = rg.entscheiden(st, ["XAUUSD"])["XAUUSD"]
        self.assertIs(e.investiert, False)
        self.assertEqual(e.regeln, ["frei"])

    def test_mehrheit_der_freigegebenen(self):
        st = [stimme("a", "US500", True, 1.0), stimme("b", "US500", True, 1.0), stimme("c", "US500", True, 0.0)]
        self.assertIs(rg.entscheiden(st, ["US500"])["US500"].investiert, True)
        st[1]["gewicht"] = 0.0
        self.assertIs(rg.entscheiden(st, ["US500"])["US500"].investiert, False)

    def test_veraltete_daten_heisst_unklar(self):
        st = [stimme("a", "US500", True, 1.0, fehler="Daten veraltet")]
        self.assertIsNone(rg.entscheiden(st, ["US500"])["US500"].investiert)

    def test_andere_symbole_stoeren_nicht(self):
        st = [stimme("a", "US500", True, 1.0), stimme("b", None, True, 0.0)]
        self.assertIs(rg.entscheiden(st, ["US500"])["US500"].investiert, True)


class TestStimmen(unittest.TestCase):
    def setUp(self):
        kurse = demo_daten(["GLD"], "2015-01-01", tage=800, seed=2)
        self.regel = rg.Regel("SMA 200 (GLD)", "Grundregel", "GLD", v.sma_strategie,
                              v.parameter_gitter(sma=[150, 200]), {"sma": 200}, kurse)
        self.heute = kurse["GLD"].index[-1]

    def test_freigegebene_regel_nutzt_gepruefte_parameter(self):
        freigabe = {"regeln": {"SMA 200 (GLD)": {"freigegeben": True, "params": {"sma": 150}}}}
        z = rg.stimmen_heute([self.regel], freigabe, heute=self.heute)[0]
        self.assertTrue(z["freigegeben"])
        self.assertEqual(z["params"], {"sma": 150})
        self.assertIn(z["gewicht"], (0.0, 1.0))
        self.assertEqual(z["mt5"], "XAUUSD")

    def test_nicht_freigegeben_nutzt_standard(self):
        z = rg.stimmen_heute([self.regel], {}, heute=self.heute)[0]
        self.assertFalse(z["freigegeben"])
        self.assertEqual(z["params"], {"sma": 200})

    def test_alte_daten_werden_erkannt(self):
        z = rg.stimmen_heute([self.regel], {}, heute=self.heute + pd.Timedelta(days=30))[0]
        self.assertIn("veraltet", z["fehler"])

    def test_protokoll(self):
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "stimmen.csv"
            st = rg.stimmen_heute([self.regel], {}, heute=self.heute)
            rg.stimmen_protokollieren(st, datei)
            rg.stimmen_protokollieren(st, datei)
            self.assertEqual(len(datei.read_text(encoding="utf-8").strip().splitlines()), 3)


class TestUebung(unittest.TestCase):
    def test_uebungsregel_handelt_und_ist_markiert(self):
        kurse = demo_daten(["SPY"], "2015-01-01", tage=800, seed=2)
        r = rg.Regel("SMA 200 (SPY)", "Grundregel", "SPY", v.sma_strategie, [{"sma": 200}], {"sma": 200}, kurse)
        alt = set(rg.UEBUNGSREGELN)
        try:
            rg.UEBUNGSREGELN.clear()
            rg.UEBUNGSREGELN.add("SMA 200 (SPY)")
            st = rg.stimmen_heute([r], {}, heute=kurse["SPY"].index[-1])
            self.assertTrue(st[0]["freigegeben"] and st[0]["uebung"])
            e = rg.entscheiden(st, ["US500"])["US500"]
            self.assertIn("UEBUNG", e.text)
            self.assertEqual(e.regeln, ["SMA 200 (SPY)"])
            rg.UEBUNGSREGELN.clear()
            st = rg.stimmen_heute([r], {}, heute=kurse["SPY"].index[-1])
            self.assertFalse(st[0]["freigegeben"])
        finally:
            rg.UEBUNGSREGELN.clear()
            rg.UEBUNGSREGELN.update(alt)


class TestSammeln(unittest.TestCase):
    def test_fehlender_fred_schluessel_wird_gemeldet(self):
        import os
        alt = os.environ.pop("FRED_API_KEY", None)
        try:
            regeln, hinweise = rg.sammeln(demo=False, nur=["Makro"])
        finally:
            if alt is not None:
                os.environ["FRED_API_KEY"] = alt
        self.assertEqual(regeln, [])
        self.assertTrue(any("FRED_API_KEY" in h.grund for h in hinweise))

    def test_kaputte_quelle_stoppt_die_anderen_nicht(self):
        def kaputt(demo):
            raise RuntimeError("Absicht")
        alt = dict(rg.QUELLEN)
        rg.QUELLEN.clear()
        rg.QUELLEN.update({"Kaputt": kaputt, "Grundregel": alt["Grundregel"]})
        try:
            regeln, hinweise = rg.sammeln(demo=True)
        finally:
            rg.QUELLEN.clear()
            rg.QUELLEN.update(alt)
        self.assertEqual({r.ziel for r in regeln}, {"GLD", "SPY"})
        self.assertTrue(any(h.bereich == "Kaputt" for h in hinweise))


class TestSchluessel(unittest.TestCase):
    def test_datei_setzt_nur_fehlende_variablen(self):
        import os
        import schluessel
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "schluessel.env"
            datei.write_text("# Kommentar\nTEST_ARGOS_A=eins\nTEST_ARGOS_B=\"zwei\"\n", encoding="utf-8")
            os.environ["TEST_ARGOS_B"] = "schon da"
            try:
                namen = schluessel.laden(datei)
                self.assertEqual(namen, ["TEST_ARGOS_A"])
                self.assertEqual(os.environ["TEST_ARGOS_A"], "eins")
                self.assertEqual(os.environ["TEST_ARGOS_B"], "schon da")
            finally:
                os.environ.pop("TEST_ARGOS_A", None)
                os.environ.pop("TEST_ARGOS_B", None)

    def test_gitignore_schuetzt_die_datei(self):
        self.assertIn("*.env", (Path(__file__).parent / ".gitignore").read_text(encoding="utf-8"))


class TestPruefen(unittest.TestCase):
    def test_demo_lauf_schreibt_nur_demo_freigabe(self):
        with tempfile.TemporaryDirectory() as d:
            alt = rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO
            rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = Path(d), Path(d) / "f.json", Path(d) / "f_demo.json"
            try:
                inhalt = rp.main(["--demo", "--nur", "Grundregel", "--zufall", "20"])
            finally:
                rg.ORDNER, rg.FREIGABE_DATEI, rg.FREIGABE_DEMO = alt
            self.assertFalse((Path(d) / "f.json").exists())
            gespeichert = json.loads((Path(d) / "f_demo.json").read_text(encoding="utf-8"))
        self.assertTrue(gespeichert["kuenstlich"])
        self.assertEqual(set(inhalt["regeln"]), {"SMA 200 (GLD)", "SMA 200 (SPY)"})
        for e in inhalt["regeln"].values():
            self.assertEqual(set(e["pruefungen"]), {"walk_forward", "doppelte_kosten", "besser_als_halten",
                                                   "timing_kein_zufall", "deflated_sharpe"})
            self.assertEqual(e["freigegeben"], e["punkte"] >= rp.MIN_PUNKTE)
            # Pruefung 1 richtet sich nach der robusten Walk-Forward-Kennzahl (uebertragung)
            self.assertEqual(e["pruefungen"]["walk_forward"], e["werte"]["wf_bestanden"])
            self.assertIn("wf_training", e["werte"])
            self.assertIn("wf_test", e["werte"])

    def test_blick_in_die_zukunft_faellt_durch(self):
        kurse = demo_daten(["GLD"], "2005-01-03", tage=3000, seed=4)

        def betrug(daten, params):                  # kennt den Kurs von morgen
            c = daten["GLD"]["Close"]
            return pd.DataFrame({"GLD": (c.shift(-1) > c).astype(float)}, index=c.index)
        r = rg.Regel("Betrug", "Test", "GLD", betrug, [{}], {}, kurse)
        e = rp.pruefe(r, [], 10)
        self.assertFalse(e["freigegeben"])
        self.assertIn("Zukunft", e["urteil"])


if __name__ == "__main__":
    unittest.main()
