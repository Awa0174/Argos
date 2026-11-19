"""Tests fuer 86 Multi-Model Ensemble."""
import unittest

import numpy as np
import pandas as pd

from modelle import ensemble as en
from modelle import prognose as pg
from modelle.kalibrierung import _logit, _sigmoid
from modelle.testdaten import kuenstliche_aufgabe, wahre_wahrscheinlichkeit


def _verrauscht(X, y, seed, staerke=0.8, start=300):
    """Wahre Wahrscheinlichkeit + eigener, unabhaengiger Fehler je Modell."""
    rng = np.random.default_rng(seed)
    p = _sigmoid(_logit(wahre_wahrscheinlichkeit(X).values) + rng.normal(0, staerke, len(X)))
    s = pd.Series(p, index=X.index)
    s.iloc[:start] = np.nan
    return pg.Prognose(f"m{seed}", s, y, 1)


class TestEnsemble(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.X, cls.y = kuenstliche_aufgabe(4000, seed=41)
        cls.verschieden = {f"m{s}": _verrauscht(cls.X, cls.y, s) for s in (1, 2, 3)}

    def test_verschiedene_fehler_ensemble_gewinnt(self):
        d = en.diversitaet(self.verschieden)
        self.assertLess(d["mittlere_korrelation"], 0.9)
        e = en.kombiniere(self.verschieden, "logit_mittel")
        t = en.lohnt_sich(e, self.verschieden, durchlaeufe=500)
        self.assertTrue((t["ci_unten"] > 0).all(), t)

    def test_gleiche_fehler_kaum_vielfalt(self):
        a = _verrauscht(self.X, self.y, 7)
        b = a.mit(pd.Series(_sigmoid(_logit(a.wahrscheinlichkeit.values) * 1.02 + 0.01),
                            index=a.ziel.index).where(a.wahrscheinlichkeit.notna()), "b")
        d = en.diversitaet({"a": a, "b": b})
        self.assertGreater(d["mittlere_korrelation"], 0.95)
        self.assertIn("kaum Vielfalt", d["urteil"])

    def test_stacking_ignoriert_wertloses_mitglied(self):
        rng = np.random.default_rng(9)
        wertlos = pd.Series(rng.uniform(0.2, 0.8, len(self.X)), index=self.X.index)
        wertlos.iloc[:300] = np.nan
        mitglieder = {"gut": self.verschieden["m1"], "wertlos": pg.Prognose("w", wertlos, self.y, 1)}
        e = en.kombiniere(mitglieder, "stacking", min_historie=500)
        g = e.extra["gewichte"].iloc[-1]
        # Gewicht < 1 ist richtig: das 'gute' Modell ist selbst verrauscht (Regressions-Verduennung)
        self.assertGreater(g["gut"], 0.4)
        self.assertLess(abs(g["wertlos"]), 0.15)
        self.assertGreater(g["gut"], 5 * abs(g["wertlos"]))
        t = en.lohnt_sich(e, mitglieder, durchlaeufe=500)
        self.assertGreater(t.loc["wertlos", "ci_unten"], 0)
        self.assertEqual(en.bestes_bisher(mitglieder).extra["wahl"]["modell"].iloc[-1], "gut")

    def test_stacking_ohne_blick_in_die_zukunft(self):
        a = en.kombiniere(self.verschieden, "stacking")
        y2 = self.y.copy()
        y2.iloc[3000:] = 1 - y2.iloc[3000:]
        neu = {k: pg.Prognose(k, v.wahrscheinlichkeit, y2, 1) for k, v in self.verschieden.items()}
        b = en.kombiniere(neu, "stacking")
        np.testing.assert_allclose(a.wahrscheinlichkeit.iloc[:3000].values, b.wahrscheinlichkeit.iloc[:3000].values)

    def test_streuung_und_fehler(self):
        s = en.streuung(self.verschieden)
        self.assertTrue(s.iloc[:300].isna().all())
        self.assertTrue((s.iloc[300:] >= 0).all())
        with self.assertRaises(ValueError):
            en.kombiniere({"nur": self.verschieden["m1"]})
        with self.assertRaises(ValueError):
            en.kombiniere(self.verschieden, "zauberei")


if __name__ == "__main__":
    unittest.main()
