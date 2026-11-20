"""
Tests fuer das Gold-Paket (kombination.py), ohne Internet.
Start:  python -m unittest test_kombination.py -v
"""
import unittest

import numpy as np

import kombination as ko
import regeln as rg
import signale as s
import validierung as v


class TestGoldPaket(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daten = s.demo_daten(tage=2500)
        cls.teile = ko.einzelgewichte(cls.daten)
        cls.g = ko.strategie(cls.daten, ko.STANDARD)

    def test_alle_sieben_signale_ohne_auswahl(self):
        self.assertEqual(list(self.teile.columns), list(s.katalog()))
        self.assertEqual(self.teile.shape[1], 7)
        self.assertTrue(np.isin(self.teile.values, [0.0, 1.0]).all())

    def test_gewicht_ist_der_anteil_der_signale(self):
        self.assertEqual(list(self.g.columns), [s.GOLD])
        erwartet = self.teile.sum(axis=1) / 7
        np.testing.assert_allclose(self.g[s.GOLD].values, erwartet.values)
        self.assertGreaterEqual(self.g[s.GOLD].min(), 0.0)
        self.assertLessEqual(self.g[s.GOLD].max(), 1.0)             # nie Hebel

    def test_kein_blick_in_die_zukunft(self):
        self.assertEqual(v.pruefe_lookahead(ko.strategie, self.daten, ko.STANDARD, stichproben=20), [])

    def test_in_der_regel_zentrale_mit_hypothese(self):
        regeln, _ = rg._kombination(True)
        self.assertEqual([r.name for r in regeln], [ko.NAME])
        self.assertEqual(regeln[0].gitter, [{}])                    # genau eine Variante
        self.assertEqual(regeln[0].mt5_symbol, "XAUUSD")
        hyp = rg.hypothesen_laden()
        eintrag = rg.hypothese_fuer(ko.NAME, hyp)
        self.assertEqual(eintrag, "Gold-Paket")
        self.assertTrue(hyp[eintrag]["vorab"])

    def test_stimme_ist_das_teilgewicht(self):
        regel = rg._kombination(True)[0][0]
        z = rg.stimmen_heute([regel], {}, heute=regel.daten[s.GOLD].index[-1])[0]
        self.assertAlmostEqual(z["gewicht"], z["anteil"])            # voll = 1.0
        self.assertIn(round(z["gewicht"] * 7), range(8))


if __name__ == "__main__":
    unittest.main()
