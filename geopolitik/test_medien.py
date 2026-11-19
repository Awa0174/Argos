"""
Tests fuer geopolitik/medien.py (Idee 59).
Start aus dem Ordner trading_ki:  python -m unittest geopolitik.test_medien -v
"""
import unittest
from pathlib import Path

from geopolitik import medien as m

BEISPIEL = Path(__file__).parent / "beispieldaten"


class TestSaetze(unittest.TestCase):
    def test_satztypen(self):
        self.assertEqual(m.satz_typ("Die Zölle betragen 25 Prozent.")["typ"], "fakt")
        self.assertEqual(m.satz_typ("Das ist ein rücksichtsloser Schritt.")["typ"], "deutung")
        self.assertEqual(m.satz_typ("Die dramatische Erhöhung um 25 Prozent.")["typ"], "gemischt")
        self.assertEqual(m.satz_typ("Die Regierung tagt.")["typ"], "sonstig")

    def test_wertung_im_zitat_ist_fakt(self):
        s = m.satz_typ("Der Minister sagte: „Das ist ein historischer Tag.“")
        self.assertEqual(s["typ"], "fakt")
        self.assertEqual(s["deutung_woerter"], [])

    def test_mai_ist_keine_spekulation(self):
        self.assertEqual(m.satz_typ("The tariffs take effect in May 2025.")["typ"], "fakt")

    def test_saetze_trennen(self):
        self.assertEqual(len(m.saetze("Der Zoll steigt um 2.5 Prozent. Danach kommt mehr! Oder?")), 3)

    def test_faktenanker_vereinheitlicht(self):
        self.assertEqual(m.faktenanker("Zölle von 25 Prozent"), {"25%"})
        self.assertEqual(m.faktenanker("tariffs of 25 percent"), {"25%"})
        self.assertEqual(m.faktenanker("15 Mrd. Dollar im Jahr 2024, 20.000 Jobs"), {"15mrd", "2024"})   # 20.000 ohne Einheit: zu unklar
        self.assertEqual(m.faktenanker("Section 301"), set())

    def test_tonfall(self):
        self.assertGreater(m.tonfall("Ein großer Erfolg und starkes Wachstum."), 0)
        self.assertLess(m.tonfall("Die Krise und der Einbruch."), 0)
        self.assertEqual(m.tonfall("„Krise!“, sagte er."), 0.0)          # Zitat zaehlt nicht


class TestVergleich(unittest.TestCase):
    def setUp(self):
        self.a = m.lade_artikel(BEISPIEL / "artikel.csv")

    def test_quellen_profil(self):
        p = m.quellen_profil(self.a).set_index("ausrichtung")
        self.assertGreater(p.loc["mitte", "faktenanteil"], p.loc["links", "faktenanteil"])
        self.assertGreater(p.loc["mitte", "faktenanteil"], p.loc["rechts", "faktenanteil"])
        self.assertEqual(p.loc["mitte", "deutungsanteil"], 0.0)
        self.assertGreater(p.loc["rechts", "wertungen_je_100_woerter"], 0)

    def test_kernfakten_und_einseitiges(self):
        v = m.vergleich(self.a, "zoll_solar")
        anker = v["anker"].set_index("anker")["einordnung"]
        self.assertEqual(anker["50%"], "alle Lager")
        self.assertEqual(anker["15mrd"], "mehrere Lager")         # mitte + rechts, links nicht
        self.assertGreater(v["spanne"], 0)
        self.assertEqual(v["lager"], ["links", "mitte", "rechts"])


if __name__ == "__main__":
    unittest.main()
