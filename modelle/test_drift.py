"""Tests fuer 89 Feature Drift Monitor."""
import unittest

import numpy as np
import pandas as pd

from modelle import drift as dr
from modelle import prognose as pg
from modelle.testdaten import kuenstliche_aufgabe


class TestMasse(unittest.TestCase):
    def test_psi_gleiche_verteilung_nahe_null(self):
        rng = np.random.default_rng(0)
        werte = [dr.psi(rng.normal(size=1000), rng.normal(size=126)) for _ in range(200)]
        self.assertLess(np.mean(werte), 0.03)
        self.assertLess(np.mean(np.array(werte) > dr.GRENZEN["psi_beobachten"]), 0.05)

    def test_psi_verschiebung(self):
        rng = np.random.default_rng(1)
        self.assertGreater(dr.psi(rng.normal(size=1000), rng.normal(1.0, 1, 126)), 0.25)

    def test_psi_nan_klasse(self):
        rng = np.random.default_rng(2)
        akt = rng.normal(size=126)
        akt[:60] = np.nan
        self.assertGreater(dr.psi(rng.normal(size=1000), akt), 0.25)

    def test_ks_wie_scipy(self):
        from scipy.stats import ks_2samp
        rng = np.random.default_rng(3)
        a, b = rng.normal(size=500), rng.normal(0.2, 1, 300)
        d, p = dr.ks(a, b)
        ref = ks_2samp(a, b, method="asymp")
        self.assertAlmostEqual(d, ref.statistic, places=10)
        self.assertAlmostEqual(p, ref.pvalue, delta=0.01)
        _, p_klein = dr.ks(a, b, verkleinerung=10)
        self.assertGreater(p_klein, p)

    def test_ood_anteil(self):
        rng = np.random.default_rng(4)
        ref = pd.DataFrame(rng.normal(size=(1000, 4)), columns=list("abcd"))
        neu = pd.DataFrame([[0, 0, 0, 0], [10, 0, 0, 0], [10, 10, np.nan, 0]], columns=list("abcd"))
        o = dr.ood_anteil(ref, neu)
        self.assertEqual(list(o.round(3)), [0.0, 0.25, round(2 / 3, 3)])

    def test_adversarial(self):
        rng = np.random.default_rng(5)
        ref = pd.DataFrame(rng.normal(size=(600, 3)), columns=list("abc"))
        gleich = pd.DataFrame(rng.normal(size=(300, 3)), columns=list("abc"))
        anders = gleich.assign(b=gleich["b"] + 1.5)
        self.assertLess(dr.adversarial_auc(ref, gleich), 0.62)
        self.assertGreater(dr.adversarial_auc(ref, anders), 0.8)

    def test_tabelle_kaputte_quelle(self):
        rng = np.random.default_rng(6)
        ref = pd.DataFrame(rng.normal(size=(800, 2)), columns=["ok", "kaputt"])
        akt = pd.DataFrame(rng.normal(size=(126, 2)), columns=["ok", "kaputt"])
        akt["kaputt"] = np.nan
        t = dr.drift_tabelle(ref, akt)
        self.assertEqual(t.loc["kaputt", "status"], "abschalten")
        self.assertEqual(t.loc["ok", "status"], "ok")


class TestUeberwachung(unittest.TestCase):
    def test_verschiebung_wird_erkannt_und_gesperrt(self):
        X, y = kuenstliche_aufgabe(2400, seed=7, verschiebung_ab=2000)
        pr = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=600, neu_alle=250)
        u = dr.drift_ueberwachung(pr, X)
        vorher = u.iloc[700:1990]
        nachher = u.iloc[2010:2240]                 # bevor das naechste Training die neue Welt kennt
        self.assertLess((vorher["status"] == "abschalten").mean(), 0.02)
        self.assertGreater(nachher["sperre"].mean(), 0.95)
        self.assertIn(":", str(u["merkmal_max"].iloc[2100]))
        self.assertTrue(u["status"].iloc[:600].eq("").all())
        self.assertIn("Drift-Ampel", dr.zusammenfassung(u))

    def test_gewichte(self):
        X, y = kuenstliche_aufgabe(1500, seed=8)
        X.iloc[1200:, X.columns.get_loc("rauschen:r0")] += 5
        pr = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=600, neu_alle=500)
        gleich = dr.drift_ueberwachung(pr, X, schritt=10)
        unwichtig = dr.drift_ueberwachung(pr, X, schritt=10, wichtigkeit={"gut:a": 1, "gut:b": 1})
        self.assertGreater(gleich["psi"].iloc[1300], unwichtig["psi"].iloc[1300] + 0.1)
        self.assertGreater(gleich["anteil_99"].iloc[1300], unwichtig["anteil_99"].iloc[1300])

    def test_traege_merkmale_kein_dauer_alarm(self):
        # Zufallspfad-Merkmal (wie ein 250-Tage-z-Wert): ein festes PSI-Limit schluege fast immer an
        X, y = kuenstliche_aufgabe(2500, seed=10)
        rng = np.random.default_rng(10)
        traege = pd.Series(rng.normal(size=len(X))).rolling(250, min_periods=1).mean().values * 15
        X["traege:z"] = traege
        pr = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=600, neu_alle=126)
        u = dr.drift_ueberwachung(pr, X, schritt=10)
        self.assertLess((u["status"].iloc[700:] == "abschalten").mean(), 0.1)
        nur = u.iloc[700:]
        self.assertGreater((nur["psi"] > dr.GRENZEN["psi_abschalten"]).mean(), 0.0)


if __name__ == "__main__":
    unittest.main()
