"""Tests fuer 83 Gradient Boosting Prediction Engine."""
import time
import unittest

import numpy as np
import pandas as pd

from modelle import boosting as gb
from modelle import prognose as pg
from modelle.testdaten import kuenstliche_aufgabe, nichtlineare_aufgabe


class TestBoosting(unittest.TestCase):
    def test_lernt_wechselwirkung_die_logistik_nicht_sieht(self):
        X, y = nichtlineare_aufgabe(3000, seed=31)
        b = pg.walk_forward_prognose(X, y, gb.gradient_boosting, horizont=1, start=800, neu_alle=200)
        lo = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=800, neu_alle=200)
        v = pg.vergleiche(b, lo)
        self.assertGreater(v["ci_unten"], 0)
        d = b.bewertbar()
        self.assertGreater(pg.guete(d["p"], d["y"])["auc"], 0.65)

    def test_rauschen_wird_nicht_ueberschaetzt(self):
        X, y = kuenstliche_aufgabe(2000, seed=32, staerke=0.0)
        b = pg.walk_forward_prognose(X, y, gb.gradient_boosting, horizont=1, start=600, neu_alle=200)
        p = b.wahrscheinlichkeit.dropna()
        self.assertLess((p - 0.5).abs().mean(), 0.055)       # bleibt halbwegs nahe der Basisrate

    def test_auswahl_ohne_blick_in_die_zukunft_und_deterministisch(self):
        X, y = nichtlineare_aufgabe(1600, seed=33)
        f = gb.mit_auswahl(horizont=1, gitter={"max_depth": [2, 3], "min_samples_leaf": [50]})
        a = pg.walk_forward_prognose(X, y, f, horizont=1, start=700, neu_alle=300)
        y2 = y.copy()
        y2.iloc[1300:] = 1 - y2.iloc[1300:]
        b = pg.walk_forward_prognose(X, y2, f, horizont=1, start=700, neu_alle=300)
        np.testing.assert_allclose(a.wahrscheinlichkeit.iloc[:1300].values, b.wahrscheinlichkeit.iloc[:1300].values)
        e = gb.gewaehlte_einstellungen(a)
        self.assertEqual(len(e), len(a.trainings))
        self.assertTrue(set(e["max_depth"]).issubset({2, 3}))
        self.assertEqual(len(a.trainings["modell"].iloc[0].ergebnisse), 2)

    def test_monotonie(self):
        self.assertEqual(gb.monotonie(["a", "b", "c"], {"b": -1}), [0, -1, 0])
        with self.assertRaises(ValueError):
            gb.monotonie(["a"], {"x": 1})
        X, y = kuenstliche_aufgabe(1500, seed=34)
        m = gb.gradient_boosting(monotonic_cst=gb.monotonie(list(X.columns), {"gut:a": 1}),
                                 max_features=1.0).fit(X, y)
        gitter = X.iloc[[0] * 50].copy()
        gitter["gut:a"] = np.linspace(-3, 3, 50)
        self.assertTrue((np.diff(m.predict_proba(gitter)[:, 1]) >= -1e-12).all())

    def test_fehlende_werte_und_tempo(self):
        X, y = kuenstliche_aufgabe(5000, seed=35, rauschen=18)
        X.iloc[:1500, 2:8] = np.nan                         # Quelle startet spaeter
        t0 = time.perf_counter()
        b = pg.walk_forward_prognose(X, y, gb.gradient_boosting, horizont=5, start=756, neu_alle=63)
        dauer = time.perf_counter() - t0
        self.assertTrue(b.wahrscheinlichkeit.iloc[800:].notna().all())
        self.assertLess(dauer, 120)                          # ~5000 Tage x 20 Merkmale, 68 Trainings

    def test_merkmals_wichtigkeit(self):
        X, y = kuenstliche_aufgabe(1500, seed=36)
        b = pg.walk_forward_prognose(X, y, gb.gradient_boosting, horizont=1, start=600, neu_alle=300)
        w = gb.merkmals_wichtigkeit(b, X, wiederholungen=2)
        self.assertEqual(set(w.index[:2]), {"gut:a", "gut:b"})


if __name__ == "__main__":
    unittest.main()
