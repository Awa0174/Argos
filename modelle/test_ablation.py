"""Tests fuer 90 Feature Ablation Laboratory."""
import unittest

import numpy as np
import pandas as pd

from modelle import ablation as ab
from modelle import prognose as pg
from modelle.testdaten import kuenstliche_aufgabe


class TestAblation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        X, y = kuenstliche_aufgabe(2500, seed=21, rauschen=4)
        cls.X, cls.y = X, y
        cls.erg = ab.ablation(X, y, pg.logistisch, horizont=1, start=600, neu_alle=150, durchlaeufe=1000)

    def test_echte_quelle_nuetzlich_rauschen_ohne_nachweis(self):
        t = self.erg.tabelle
        self.assertEqual(t.loc["gut", "urteil"], "nuetzlich")
        # Rauschen hilft nie. Oft "schadet" es sogar nachweisbar: jedes nutzlose Merkmal kostet
        # Schaetzgenauigkeit (Ueberanpassung). Beides heisst: keine Rolle im Modell.
        self.assertIn(t.loc["rauschen", "urteil"], ("kein Nachweis", "schadet"))
        self.assertLess(t.loc["rauschen", "beitrag"], 0.002)
        self.assertGreater(t.loc["gut", "ci_unten"], 0)
        self.assertGreater(t.loc["gut", "allein_skill"], 0.05)
        self.assertLess(t.loc["rauschen", "allein_skill"], 0.01)
        self.assertEqual(t.index[0], "gut")          # nach Beitrag sortiert

    def test_text(self):
        txt = self.erg.text()
        self.assertIn("nuetzlich", txt)
        self.assertIn("rauschen", txt)

    def test_holm(self):
        k = ab.holm({"a": 0.01, "b": 0.04, "c": 0.03})
        self.assertAlmostEqual(k["a"], 0.03)
        self.assertAlmostEqual(k["c"], 0.06)
        self.assertAlmostEqual(k["b"], 0.06)          # monoton: nie kleiner als der Vorgaenger

    def test_schaedliche_quelle(self):
        # 'falle': in der Trainingszeit perfekt (verraet das Ziel), danach umgekehrt -> schadet
        X, y = kuenstliche_aufgabe(2000, seed=22, rauschen=0)
        falle = y.copy().astype(float) * 2 - 1
        falle.iloc[1000:] = -falle.iloc[1000:]
        X = X.assign(**{"falle:x": falle.values + np.random.default_rng(0).normal(0, 0.5, len(y))})
        erg = ab.ablation(X, y, pg.logistisch, start=500, neu_alle=100, durchlaeufe=500, allein=False)
        self.assertEqual(erg.tabelle.loc["falle", "urteil"], "schadet")

    def test_neue_quelle_pforte(self):
        Xb = self.X[["gut:a", "gut:b"]]
        Xn = self.X[["rauschen:r0", "rauschen:r1"]]
        r = ab.nutzen_neuer_quelle(Xb, Xn, self.y, start=600, neu_alle=150, durchlaeufe=500)
        self.assertIn(r["urteil"], ("kein Nachweis", "schadet"))

    def test_permutations_wichtigkeit(self):
        w = ab.permutations_wichtigkeit(self.erg.voll, self.X, wiederholungen=2)
        self.assertEqual(w.index[0], "gut")
        self.assertGreater(w.loc["gut", "anstieg"], 10 * abs(w.loc["rauschen", "anstieg"]))


if __name__ == "__main__":
    unittest.main()
