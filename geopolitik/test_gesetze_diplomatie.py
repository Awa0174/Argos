"""
Tests fuer geopolitik/gesetze.py (54) und geopolitik/diplomatie.py (57).
Start aus dem Ordner trading_ki:  python -m unittest geopolitik.test_gesetze_diplomatie -v
"""
import unittest
from pathlib import Path

import pandas as pd

from geopolitik import diplomatie as d
from geopolitik import gesetze as g
from geopolitik import handel as h

BEISPIEL = Path(__file__).parent / "beispieldaten"
T = pd.Timestamp


class TestGesetze(unittest.TestCase):                        # 54
    def setUp(self):
        self.p = g.lade_protokoll(BEISPIEL / "gesetze.csv")

    def test_stand_am_kennt_keine_zukunft(self):
        s = g.stand_am(self.p, "2024-03-14").set_index("vorhaben")
        # erste_kammer kam am 14.03. um 16:30 UTC -> am 14.03. (Tagesende UTC) schon bekannt
        self.assertEqual(s.loc["G1", "stufe"], "erste_kammer")
        self.assertNotIn("G3", s.index)
        self.assertEqual(s.loc["G1", "titel"], "Uebung: Sondersteuer auf Bankgewinne")   # Titel weitergetragen
        self.assertEqual(s.loc["G1", "branchen"], {"Banken": -2.0})

    def test_aenderungen_und_spruenge(self):
        a = g.aenderungen(self.p, "2024-10-01")
        self.assertEqual(a["vorhaben"].tolist(), ["G4"])
        self.assertEqual(a.loc[0, "vorher"], "eingebracht")
        self.assertEqual(a.loc[0, "sprung"], 4)                 # direkt zur Einigung

    def test_branchen_risiko(self):
        r = g.branchen_risiko(self.p, "2024-03-31").set_index("branche")
        # G1 erste_kammer (0.40 * -2), G4 noch nicht eingebracht
        self.assertAlmostEqual(r.loc["Banken", "erwartet_offen"], -0.8)
        self.assertAlmostEqual(r.loc["Heizungsbau", "erwartet_offen"], 0.15 * 2)
        spaeter = g.branchen_risiko(self.p, "2024-12-31").set_index("branche")
        self.assertAlmostEqual(spaeter.loc["Banken", "beschlossen"], -2.0)
        self.assertAlmostEqual(spaeter.loc["Banken", "erwartet_offen"], 0.85 * -1)        # nur noch G4
        self.assertAlmostEqual(spaeter.loc["Heizungsbau", "erwartet_offen"], 0.0)         # gescheitert

    def test_uebergangsraten_aus_historie(self):
        r = g.uebergangsraten(self.p, prior_staerke=1.0)
        # fertig: G1 (in Kraft, bis zweite_kammer), G2 (gescheitert nach ausschuss)
        self.assertAlmostEqual(r["eingebracht"], (1 + 0.05) / (2 + 1))
        self.assertAlmostEqual(r["zweite_kammer"], (1 + 0.65) / (1 + 1))
        # Vor dem 20.06. war G2 noch nicht gescheitert -> zaehlt nicht
        frueh = g.uebergangsraten(self.p, prior_staerke=1.0, bis="2024-06-19")
        self.assertAlmostEqual(frueh["eingebracht"], 0.05)

    def test_risiko_reihe(self):
        tage = pd.bdate_range("2024-03-13", "2024-03-18")
        s = g.risiko_reihe(self.p, "Banken", tage)
        self.assertAlmostEqual(s[T("2024-03-13")], 0.15 * -2)   # noch im Ausschuss
        # 16:30 UTC = 12:30 New York (Sommerzeit seit 10.03.) -> zaehlt schon am 14.03.
        self.assertAlmostEqual(s[T("2024-03-14")], 0.40 * -2)

    def test_falsche_stufe(self):
        with self.assertRaises(ValueError):
            g.lade_protokoll(pd.DataFrame({"vorhaben": ["X"], "stufe": ["vertagt"], "zeitpunkt": ["2024-01-01"]}))


class TestDiplomatie(unittest.TestCase):                     # 57
    def test_stufen(self):
        f = lambda t: d.eskalationsstufe(t)[0]
        self.assertEqual(f("Wir sind zutiefst besorgt."), 1)
        self.assertEqual(f("The ministry condemns the decision."), 2)
        self.assertEqual(f("China schließt Gegenmaßnahmen nicht aus."), 3)
        self.assertEqual(f("The US is not ruling out further steps."), 3)
        self.assertEqual(f("Brazil will impose retaliatory tariffs."), 4)
        self.assertEqual(f("Die Zölle treten in Kraft."), 5)
        self.assertEqual(f("Es wurden keine Zölle beschlossen."), 1)            # verneint
        self.assertEqual(f("The EU will not impose countermeasures."), 0)
        self.assertEqual(f("Both sides reached an agreement."), -1)
        self.assertEqual(f("Das Wetter ist schön."), 0)

    def test_glaubwuerdigkeit_ohne_blick_in_die_zukunft(self):
        a = d.lade_aussagen(BEISPIEL / "aussagen.csv")
        r = h.lade_massnahmen(BEISPIEL / "massnahmen.csv")
        g_spaet = d.glaubwuerdigkeit(a, r, am="2025-12-31").set_index("akteur")
        self.assertEqual(g_spaet.loc["CN", "drohungen"], 2)              # a2 (Stufe 3), a3 (Stufe 4)
        self.assertEqual(g_spaet.loc["CN", "umgesetzt"], 2)
        self.assertAlmostEqual(g_spaet.loc["CN", "quote"], 3 / 4)
        self.assertEqual(g_spaet.loc["US", "umgesetzt"], 1)               # a6 -> Solarzoll im Juni
        # Am 01.05.2025 war das 120-Tage-Fenster von a6 (15.04.) noch offen -> zaehlt nicht
        g_frueh = d.glaubwuerdigkeit(a, r, am="2025-05-01")
        self.assertNotIn("US", set(g_frueh["akteur"]))

    def test_vergeltung(self):
        r = h.lade_massnahmen(BEISPIEL / "massnahmen.csv")
        v = d.vergeltung(r).set_index("id")
        self.assertTrue(v.loc["uebung_solar_1", "beantwortet"])
        self.assertEqual(v.loc["uebung_solar_1", "antwort_id"], "uebung_cn_vergeltung")
        self.assertFalse(v.loc["cn_ga_us_2024", "beantwortet"])

    def test_eskalations_reihe(self):
        a = d.lade_aussagen(BEISPIEL / "aussagen.csv")
        tage = pd.bdate_range("2025-02-26", "2025-03-14")
        s = d.eskalations_reihe(a, tage, akteur="CN", gedaechtnis_tage=3)
        self.assertEqual(s[T("2025-02-26")], 0)
        self.assertEqual(s[T("2025-02-27")], 3)        # 09:00 UTC = 04:00 New York -> gleicher Tag
        self.assertEqual(s[T("2025-03-04")], 4)
        self.assertEqual(s[T("2025-03-14")], 0)        # nach 3 ruhigen Handelstagen vergessen


if __name__ == "__main__":
    unittest.main()
