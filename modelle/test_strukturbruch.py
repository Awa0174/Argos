"""Tests fuer 82 Change Point Detection."""
import unittest

import numpy as np
import pandas as pd

from modelle import prognose as pg
from modelle import strukturbruch as sb
from modelle.testdaten import kuenstliche_aufgabe


def _reihe(teile, seed=0):
    """teile: Liste (laenge, mittel, sd)."""
    rng = np.random.default_rng(seed)
    x = np.concatenate([rng.normal(m, s, n) for n, m, s in teile])
    return pd.Series(x, index=pd.bdate_range("2010-01-04", periods=len(x)))


class TestBOCPD(unittest.TestCase):
    def test_mittelwert_bruch_schnell_erkannt(self):
        x = _reihe([(600, 0, 1), (600, 1.5, 1)], seed=1)
        e = sb.bocpd(x)
        a = sb.alarme(e)
        self.assertEqual(len(a), 1)
        verzug = x.index.get_loc(a[0]) - 600
        self.assertTrue(0 <= verzug <= 40, verzug)

    def test_varianz_bruch(self):
        x = _reihe([(700, 0, 0.01), (500, 0, 0.03)], seed=2)
        a = sb.alarme(sb.bocpd(x))
        self.assertTrue(any(0 <= x.index.get_loc(t) - 700 <= 40 for t in a))

    def test_wenig_fehlalarme_ohne_bruch(self):
        alarme = sum(len(sb.alarme(sb.bocpd(_reihe([(1500, 0, 1)], seed=s)))) for s in range(5))
        self.assertLessEqual(alarme, 1)

    def test_nur_vergangenheit(self):
        x = _reihe([(500, 0, 1), (500, 2, 1)], seed=3)
        a = sb.bocpd(x)
        b = sb.bocpd(x.iloc[:700])
        pd.testing.assert_frame_equal(a.iloc[:700], b)

    def test_laufzeit(self):
        x = _reihe([(400, 0, 1), (300, 3, 1)], seed=4)
        e = sb.bocpd(x)
        self.assertAlmostEqual(e["laufzeit"].iloc[-1], 299, delta=5)


class TestPELT(unittest.TestCase):
    def test_findet_alle_brueche(self):
        x = _reihe([(400, 0, 1), (300, 2, 1), (500, 2, 3)], seed=5)
        p = sb.pelt(x)
        pos = [x.index.get_loc(t) for t in p]
        self.assertEqual(len(pos), 2, pos)
        self.assertAlmostEqual(pos[0], 400, delta=10)
        self.assertAlmostEqual(pos[1], 700, delta=15)

    def test_kein_bruch(self):
        self.assertEqual(sb.pelt(_reihe([(1000, 0, 1)], seed=6)), [])


class TestAnbindung(unittest.TestCase):
    def test_modell_bricht_und_wird_gesperrt(self):
        X, y = kuenstliche_aufgabe(3000, seed=7, bruch_bei=2000)
        pr = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=600, neu_alle=250)
        f = sb.fehler_bruch(pr)
        a = [t for t in sb.alarme(f) if t > X.index[600]]
        self.assertTrue(a, "Bruch des Zusammenhangs nicht erkannt")
        verzug = X.index.get_loc(a[0]) - 2000
        self.assertTrue(0 <= verzug <= 60, verzug)
        sperre = sb.modell_veraltet(pr, a, min_nachher=126)
        tag = X.index.get_loc(a[0])
        self.assertTrue(sperre.iloc[tag:tag + 50].all())
        self.assertFalse(sperre.iloc[700:1990].any())
        self.assertFalse(sperre.iloc[-30:].any())      # spaeter mit genug neuen Daten trainiert


class TestFehlalarmeModell(unittest.TestCase):
    def test_stabiles_modell_selten_gesperrt(self):
        gesamt = 0
        for s in range(3):
            X, y = kuenstliche_aufgabe(3000, seed=60 + s)
            pr = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=600, neu_alle=250)
            gesamt += len(sb.alarme(sb.fehler_bruch(pr)))
        self.assertLessEqual(gesamt, 2)          # ~28 Jahre ohne Bruch


class TestHorizont(unittest.TestCase):
    def test_ueberlappende_ziele_keine_alarmflut(self):
        from modelle.testdaten import kuenstliche_kurse
        from modelle import merkmale as mm
        d = kuenstliche_kurse(4000, seed=70)
        c = d["TEST"]["Close"]
        X = mm.preis_merkmale(c)
        y = mm.ziel_richtung(c, 5)
        pr = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=5, start=756, neu_alle=126)
        self.assertLessEqual(len(sb.alarme(sb.fehler_bruch(pr))), 2)


if __name__ == "__main__":
    unittest.main()
