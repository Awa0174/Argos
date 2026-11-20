"""
Tests fuer die Modell-Regel (modelle/regel.py), ohne Internet.
Start:  python -m unittest modelle.test_regel -v      (dauert etwa eine Minute)
"""
import unittest
import warnings

import numpy as np

import signale as s
import validierung as v
from modelle import merkmale as mm
from modelle import regel as mr

warnings.filterwarnings("ignore")


class TestModellRegel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daten = s.demo_daten(tage=2300)
        cls.voll = mr.entscheidungen(cls.daten)

    def test_kette_kennt_die_zukunft_nicht(self):
        # Der wichtigste Test. Auf Zufallskursen enthaelt sich die Regel fast immer - Gewicht 0 ist
        # dann immer "gleich" und beweist nichts. Deshalb wird hier die WAHRSCHEINLICHKEIT selbst
        # verglichen: Sie muss an Tag t dieselbe sein, egal ob die Kette alle Daten sieht oder nur
        # die bis t. Jede undichte Stelle (Merkmale, Training, Kalibrierung, Ensemble, Belege)
        # wuerde die Zahl veraendern.
        tage = self.daten[mr.TICKER].index
        for i in (1400, 1907, 2250):
            tag = tage[i]
            teil = mr.entscheidungen(v.daten_bis(self.daten, tag))
            self.assertEqual(teil.index[-1], tag)
            for spalte in ("p", "beleg_quote", "beleg_unten", "beleg_n", "messlatte"):
                a, b = self.voll.loc[tag, spalte], teil.loc[tag, spalte]
                self.assertTrue(np.isclose(a, b, atol=1e-9, equal_nan=True), f"{spalte} am {tag.date()}: {a} / {b}")
            self.assertEqual(self.voll.loc[tag, "signal"], teil.loc[tag, "signal"])
            self.assertEqual(self.voll.loc[tag, "grund"], teil.loc[tag, "grund"])
            self.assertFalse(np.isnan(self.voll.loc[tag, "p"]))     # an diesen Tagen GIBT es eine Prognose

    def test_signal_merkmale_ohne_blick_in_die_zukunft(self):
        tage = self.daten[mr.TICKER].index
        self.assertEqual(mm.pruefe_merkmal_lookahead(mr.signal_quelle(), self.daten, tage, stichproben=6), [])
        X, gruppen = mr.katalog().baue(tage, self.daten)
        signal_spalten = [c for c, g in gruppen.items() if g == "Gold-Signale"]
        self.assertEqual(len(signal_spalten), 7)
        self.assertTrue(np.isin(X[signal_spalten].values, [0.0, 1.0]).all())

    def test_strategie_form_und_gedaechtnis(self):
        strategie = mr.baue_strategie()
        mr._GEMERKT.clear()
        g = strategie(self.daten, mr.STANDARD)
        self.assertEqual(list(g.columns), [mr.TICKER])
        self.assertTrue(g.index.equals(self.daten[mr.TICKER].index))
        self.assertTrue(np.isin(g.values, [0.0, 1.0]).all())        # nur Kaufen oder Cash
        self.assertEqual(g.iloc[:mr.ANLAUF].abs().sum().sum(), 0.0)  # vor dem ersten Training: Cash
        self.assertEqual(len(mr._GEMERKT), 1)
        strategie(self.daten, mr.STANDARD)                          # zweiter Aufruf: aus dem Gedaechtnis
        self.assertEqual(len(mr._GEMERKT), 1)
        # Das Gedaechtnis ist nach dem Datenstand sortiert. Deshalb laesst es der Melder durch, auch gefuellt
        self.assertEqual(v.fertige_daten(strategie), [])
        kurz = v.daten_bis(self.daten, self.daten[mr.TICKER].index[500])
        self.assertEqual(strategie(kurz, mr.STANDARD).abs().sum().sum(), 0.0)   # zu wenig Historie: Cash

    def test_auf_zufallskursen_fast_nur_enthaltung(self):
        anteil_signal = float((self.voll["signal"] != 0).mean())
        self.assertLess(anteil_signal, 0.05)

    def test_in_der_regel_zentrale_mit_hypothese(self):
        import regeln as rg
        regel = rg._prognosemodell(True)[0][0]
        self.assertEqual(regel.name, mr.NAME)
        self.assertEqual(regel.lookahead_stichproben, 4)
        self.assertEqual(regel.gitter, [{"horizont": 5}])
        hyp = rg.hypothesen_laden()
        self.assertTrue(hyp[rg.hypothese_fuer(mr.NAME, hyp)]["vorab"])
        self.assertFalse(any(h.bereich == "Prognosemodelle" for h in rg.NICHT_ANGESCHLOSSEN))


if __name__ == "__main__":
    unittest.main()
