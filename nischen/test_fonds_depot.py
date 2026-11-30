"""Tests fuer nischen/fonds_depot.py. Nur kuenstliche Daten, ohne Netz, nichts im Projektordner."""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from nischen import fonds_depot as fd
from nischen import fonds_studie as fs


def _pos(ticker, start, kurse, z=-2.5):
    tage = pd.bdate_range(start, periods=len(kurse))
    return {"ticker": ticker, "tag": tage[0] - pd.Timedelta(days=1), "z": z, "abschlag_signal": -0.1,
            "abschlag_ende": -0.08, "kurse": pd.Series([float(k) for k in kurse], index=tage),
            "verschwunden": False, "abschlag": False}


class TestDepot(unittest.TestCase):
    def test_ein_kauf_bekommt_ein_zwanzigstel(self):
        d = fd.depot([_pos("A", "2007-01-02", [10, 11, 12])], kosten=0.0)
        self.assertEqual((d["gekauft"], d["verfallen"]), (1, 0))
        self.assertAlmostEqual(d["werte"].iloc[0], 1.0)
        self.assertAlmostEqual(d["werte"].iloc[1], 1.0 + 0.05 * 0.10)          # 5 % des Depots, Kurs +10 %
        self.assertAlmostEqual(d["werte"].iloc[2], 1.0 + 0.05 * 0.20)
        self.assertAlmostEqual(d["anteil"].iloc[0], 0.05)
        self.assertAlmostEqual(d["anteil"].iloc[2], 0.0)                        # am letzten Tag verkauft

    def test_kosten_je_kauf_und_verkauf(self):
        d = fd.depot([_pos("A", "2007-01-02", [10, 10, 10])], kosten=0.003)
        self.assertAlmostEqual(d["werte"].iloc[0], 1.0 - 0.05 * 0.003)
        self.assertAlmostEqual(d["werte"].iloc[2], 0.95 + 0.05 * 0.997 * 0.997)

    def test_kein_platz_frei_heisst_verfallen(self):
        voll = [_pos(f"F{i:02d}", "2007-01-02", [10] * 10) for i in range(20)]
        spaet = _pos("NEU", "2007-01-04", [10, 20, 40])                         # waere ein grosser Gewinn
        d = fd.depot(voll + [spaet], kosten=0.0)
        self.assertEqual((d["gekauft"], d["verfallen"]), (20, 1))
        self.assertAlmostEqual(d["werte"].max(), 1.0)                           # der Gewinn kommt nicht ins Depot
        self.assertAlmostEqual(d["anteil"].iloc[0], 1.0)

    def test_bei_gedraenge_gewinnt_der_ungewoehnlichste_abschlag(self):
        voll = [_pos(f"F{i:02d}", "2007-01-02", [10] * 10) for i in range(19)]
        gut = _pos("ZZZ", "2007-01-03", [10, 20], z=-4.0)
        schlecht = _pos("AAA", "2007-01-03", [10, 5], z=-2.1)
        d = fd.depot(voll + [schlecht, gut], kosten=0.0)
        self.assertEqual((d["gekauft"], d["verfallen"]), (20, 1))
        self.assertGreater(d["werte"].loc["2007-01-04"], 1.0)                   # ZZZ wurde gekauft, nicht AAA

    def test_erst_verkaufen_dann_kaufen_am_selben_tag(self):
        voll = [_pos(f"F{i:02d}", "2007-01-02", [10, 10]) for i in range(20)]   # enden am 3.1.
        neu = _pos("NEU", "2007-01-03", [10, 11])
        d = fd.depot(voll + [neu], kosten=0.0)
        self.assertEqual((d["gekauft"], d["verfallen"]), (21, 0))

    def test_kauf_hoechstens_mit_vorhandenem_bargeld(self):
        gross = [_pos(f"F{i:02d}", "2007-01-02", [10, 30, 30, 30]) for i in range(19)]   # 95 % werden zu 285 %
        letzte = _pos("NEU", "2007-01-03", [10, 10, 10])
        d = fd.depot(gross + [letzte], kosten=0.0)
        self.assertEqual(d["gekauft"], 20)
        self.assertAlmostEqual(d["anteil"].loc["2007-01-03"], 1.0)              # nur die 5 % Bargeld, nicht 2,9/20
        self.assertAlmostEqual(d["werte"].loc["2007-01-03"], 0.05 + 0.95 * 3)

    def test_tag_ohne_kurs_nimmt_den_letzten(self):
        a = _pos("A", "2007-01-02", [10, 12, 12])
        a["kurse"] = a["kurse"].drop(a["kurse"].index[1])                       # 3.1. fehlt
        b = _pos("B", "2007-01-02", [10, 10, 10])
        d = fd.depot([a, b], kosten=0.0)
        self.assertAlmostEqual(d["werte"].loc["2007-01-03"], 1.0)               # A noch zum Kurs vom 2.1.
        self.assertAlmostEqual(d["werte"].loc["2007-01-04"], 1.0 + 0.05 * 0.2)


class TestMonate(unittest.TestCase):
    def test_monatsrenditen_aus_depotwerten(self):
        werte = pd.Series({pd.Timestamp("2007-01-10"): 1.0, pd.Timestamp("2007-01-31"): 1.10,
                           pd.Timestamp("2007-03-15"): 1.21})
        m = fd.depot_monate(werte)
        self.assertEqual((str(m.index[0]), str(m.index[-1]), len(m)), ("2007-01", "2022-12", 192))
        self.assertAlmostEqual(m.loc["2007-01"], 0.10)
        self.assertAlmostEqual(m.loc["2007-02"], 0.0)                           # kein neuer Wert: unveraendert
        self.assertAlmostEqual(m.loc["2007-03"], 0.10)
        self.assertAlmostEqual(m.loc["2022-12"], 0.0)
        self.assertFalse(m.isna().any())

    def test_absturzmonat_wird_mitgemacht(self):
        # Genau der Fall aus der Studie: Depot voll, Absturz, danach viele neue Kaeufe mit Erholung.
        alt = [_pos(f"F{i:02d}", "2008-10-01", [10] * 5 + [8] * 18) for i in range(20)]      # -20 % im Oktober
        neu = [_pos(f"N{i:02d}", "2008-10-20", [10, 10.5, 11, 11, 11]) for i in range(50)]   # +10 % danach
        d = fd.depot(alt + neu, kosten=0.0)
        self.assertEqual((d["gekauft"], d["verfallen"]), (20, 50))
        self.assertAlmostEqual(fd.depot_monate(d["werte"]).loc["2008-10"], -0.20)
        studie, _ = fs.regel_monate(alt + neu, 0.0)                             # die Rechnung der Studie
        self.assertGreater(studie.loc["2008-10"], 0.0)                          # sie zeigt hier sogar einen Gewinn


class TestAblauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_demo_schreibt_bericht_ohne_urteil(self):
        zettel = self.ordner / "zettel_demo.jsonl"
        self.assertEqual(fd.main(["--demo", "--ausgabe", str(self.ordner / "aus")], datei=zettel), 0)
        text = (self.ordner / "aus" / "fonds_depot_demo.md").read_text(encoding="utf-8")
        self.assertIn("KÜNSTLICHE DATEN", text)
        self.assertIn("entscheidet nichts", text)
        self.assertNotIn("## Urteil", text)
        self.assertTrue(zettel.exists())

    def test_abbruch_bei_ladefehlern_rechnet_nichts(self):
        zettel = self.ordner / "zettel.jsonl"
        code = fd.main(["--ausgabe", str(self.ordner / "aus")], datei=zettel, laden=fs.demo_laden(luecke=True))
        self.assertEqual(code, 2)
        self.assertFalse(zettel.exists())
        self.assertFalse((self.ordner / "aus").exists())

    def test_holdout_bleibt_zu(self):
        with self.assertRaises(ValueError):
            fs.yahoo_laden("ADX", pd.Timestamp("2022-01-01").date(), pd.Timestamp("2023-01-02").date())
        self.assertEqual(fs.FENSTER_BIS, "2022-12")


if __name__ == "__main__":
    unittest.main()
