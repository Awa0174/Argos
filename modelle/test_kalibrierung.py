"""Tests fuer 87 Probability Calibration Engine."""
import datetime as dt
import tempfile
import unittest

import numpy as np
import pandas as pd

from modelle import kalibrierung as kal
from modelle import prognose as pg
from modelle.testdaten import kuenstliche_aufgabe, wahre_wahrscheinlichkeit


def _ehrlich(n=20000, seed=0):
    rng = np.random.default_rng(seed)
    p = rng.uniform(0.05, 0.95, n)
    y = (rng.random(n) < p).astype(float)
    return p, y


def _ueberheblich(p):
    """Gleiche Reihenfolge, aber 3x zu weit von 50 % entfernt."""
    return kal._sigmoid(3 * kal._logit(p))


class TestMasse(unittest.TestCase):
    def test_wilson(self):
        lo, hi = kal.wilson(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)
        self.assertEqual(kal.wilson(0, 0), (0.0, 1.0))

    def test_ehrliche_prognosen_bestehen(self):
        p, y = _ehrlich()
        b = kal.bericht(p, y)
        self.assertGreater(b.spiegelhalter_p, 0.01)
        self.assertAlmostEqual(b.steigung, 1.0, delta=0.1)
        self.assertLess(b.ece, 0.02)
        self.assertTrue(b.tabelle["passt"].mean() >= 0.8)
        self.assertIn("kein Hinweis", b.urteil)

    def test_ueberheblichkeit_wird_erkannt(self):
        p, y = _ehrlich()
        b = kal.bericht(_ueberheblich(p), y)
        self.assertLess(b.spiegelhalter_p, 0.001)
        self.assertAlmostEqual(b.steigung, 1 / 3, delta=0.05)
        self.assertIn("zu selbstsicher", b.urteil)

    def test_brier_zerlegung_summiert(self):
        p, y = _ehrlich(5000, 1)
        # mit 'gleich'-Klassen und Werten auf Klassenmitten ist die Zerlegung exakt
        p = np.round(p, 1)
        z = kal.brier_zerlegung(p, y, klassen=10, art="gleich")
        innen = ((p - y) ** 2).mean()
        self.assertAlmostEqual(z["zuverlaessigkeit"] - z["aufloesung"] + z["unsicherheit"],
                               innen - 0.0, delta=0.01)
        immer_rate = kal.brier_zerlegung(np.full(len(y), y.mean()), y)
        self.assertAlmostEqual(immer_rate["aufloesung"], 0.0, places=10)

    def test_ueberlappung_macht_intervalle_breiter(self):
        p, y = _ehrlich(3000, 2)
        a = kal.zuverlaessigkeit(p, y, 5)
        b = kal.zuverlaessigkeit(p, y, 5, ueberlappung=10)
        self.assertTrue(((b["ci_oben"] - b["ci_unten"]) > (a["ci_oben"] - a["ci_unten"])).all())


class TestKalibrierer(unittest.TestCase):
    def test_platt_repariert_ueberheblichkeit(self):
        p, y = _ehrlich(20000, 3)
        q = _ueberheblich(p)
        k = kal.PlattKalibrierer().fit(q[:10000], y[:10000])
        neu = k.transform(q[10000:])
        self.assertAlmostEqual(k.b, 1 / 3, delta=0.05)
        vorher = pg.log_verlust_je_tag(q[10000:], y[10000:]).mean()
        nachher = pg.log_verlust_je_tag(neu, y[10000:]).mean()
        self.assertLess(nachher, vorher - 0.05)
        self.assertLess(np.abs(neu - p[10000:]).mean(), 0.03)

    def test_isotonisch_wie_scikit_learn_und_monoton(self):
        from sklearn.isotonic import IsotonicRegression
        p, y = _ehrlich(3000, 4)
        q = _ueberheblich(p)
        eigen = kal.IsotonischKalibrierer().fit(q, y)
        sk = IsotonicRegression(out_of_bounds="clip", y_min=1e-6, y_max=1 - 1e-6).fit(q, y)
        test = np.linspace(0.01, 0.99, 200)
        self.assertLess(np.abs(eigen.transform(test) - sk.predict(test)).max(), 1e-6)
        self.assertTrue((np.diff(eigen.transform(test)) >= -1e-12).all())

    def test_beta_kalibrierer(self):
        p, y = _ehrlich(20000, 5)
        q = _ueberheblich(p)
        k = kal.BetaKalibrierer().fit(q, y)
        self.assertLess(kal.ece(k.transform(q), y), 0.02)


class TestWalkForwardKalibrierung(unittest.TestCase):
    def _prognose(self, seed=6):
        X, y = kuenstliche_aufgabe(3000, seed=seed)
        p = pd.Series(_ueberheblich(wahre_wahrscheinlichkeit(X).values), index=X.index)
        p.iloc[:300] = np.nan
        return pg.Prognose("ueberheblich", p, y, horizont=1)

    def test_besser_und_ohne_blick_in_die_zukunft(self):
        pr = self._prognose()
        k = kal.kalibriere_walk_forward(pr, "platt", min_historie=500, neu_alle=50)
        # vor genug Historie unveraendert
        pd.testing.assert_series_equal(k.wahrscheinlichkeit.iloc[:800], pr.wahrscheinlichkeit.iloc[:800],
                                       check_names=False)
        a, b = pr.bewertbar().iloc[600:], k.bewertbar().iloc[600:]
        self.assertLess(pg.guete(b["p"], b["y"])["log_loss"], pg.guete(a["p"], a["y"])["log_loss"])
        # Zukunft aendern -> Vergangenheit bleibt gleich
        y2 = pr.ziel.copy()
        y2.iloc[2000:] = 1.0
        k2 = kal.kalibriere_walk_forward(pg.Prognose("x", pr.wahrscheinlichkeit, y2, 1), "platt",
                                         min_historie=500, neu_alle=50)
        np.testing.assert_allclose(k.wahrscheinlichkeit.iloc[:2000].values, k2.wahrscheinlichkeit.iloc[:2000].values)

    def test_alle_methoden_laufen(self):
        pr = self._prognose(7)
        for m in kal.KALIBRIERER:
            k = kal.kalibriere_walk_forward(pr, m, min_historie=500)
            self.assertTrue(k.wahrscheinlichkeit.dropna().between(0, 1).all(), m)
            self.assertTrue(len(k.extra["kalibrierer"]) > 0)


class TestGedaechtnis(unittest.TestCase):
    def test_aus_gedaechtnis(self):
        from vorhersagen import VorhersageGedaechtnis
        with tempfile.TemporaryDirectory() as d:
            g = VorhersageGedaechtnis(d)
            jetzt = dt.datetime(2026, 1, 5, tzinfo=dt.timezone.utc)
            for i, w in enumerate([0.6, 0.7, 0.8]):
                g.speichern("T", "GLD", "2026-01-05", 100, "2026-02-05", +1, w, jetzt=jetzt)
            kurse = pd.Series([100.0, 105.0], index=pd.to_datetime(["2026-01-05", "2026-02-05"]))
            g.auswerten({"GLD": kurse})
            df = kal.aus_gedaechtnis(g)
            self.assertEqual(list(df["p"]), [0.6, 0.7, 0.8])
            self.assertEqual(list(df["y"]), [1.0, 1.0, 1.0])


if __name__ == "__main__":
    unittest.main()
