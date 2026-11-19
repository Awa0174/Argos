"""Tests fuer merkmale.py und prognose.py. Start: python -m unittest discover -s modelle -t ."""
import unittest

import numpy as np
import pandas as pd

from modelle import merkmale as mm
from modelle import prognose as pg
from modelle.testdaten import kuenstliche_aufgabe, kuenstliche_kurse


class TestMerkmale(unittest.TestCase):
    def setUp(self):
        self.daten = kuenstliche_kurse(900)
        self.tage = self.daten["TEST"].index

    def test_preisquelle_ohne_blick_in_die_zukunft(self):
        q = mm.preis_quelle("TEST")
        self.assertEqual(mm.pruefe_merkmal_lookahead(q, self.daten, self.tage), [])

    def test_lookahead_wird_erkannt(self):
        def schummel(tage, daten):          # nutzt den Kurs von morgen
            c = daten["TEST"]["Close"].reindex(tage)
            return pd.DataFrame({"morgen": c.shift(-1) / c}, index=tage)
        q = mm.MerkmalsQuelle("schummel", schummel)
        self.assertTrue(mm.pruefe_merkmal_lookahead(q, self.daten, self.tage))

    def test_katalog_praefix_und_gruppen(self):
        k = mm.standard_katalog("TEST", mit_kontext=False)
        k.dazu(mm.tabellen_quelle("news", pd.DataFrame({"ton": 1.0}, index=self.tage), gruppe="E Nachrichten"))
        X, gruppen = k.baue(self.tage, self.daten)
        self.assertIn("preis:rendite_20", X.columns)
        self.assertEqual(gruppen["news:ton"], "E Nachrichten")
        self.assertEqual(gruppen["preis:rendite_20"], "Preis")
        with self.assertRaises(ValueError):
            k.dazu(mm.preis_quelle("TEST"))

    def test_ziel(self):
        c = pd.Series([1.0, 2.0, 1.5, 3.0], index=pd.bdate_range("2020-01-01", periods=4))
        z = mm.ziel_richtung(c, horizont=1)
        self.assertEqual(list(z.iloc[:3]), [1.0, 0.0, 1.0])
        self.assertTrue(np.isnan(z.iloc[3]))


class TestWalkForward(unittest.TestCase):
    def test_purging_kein_training_mit_unbekannten_zielen(self):
        X, y = kuenstliche_aufgabe(1200, seed=1)
        h = 10
        pr = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=h, start=500, neu_alle=100)
        for _, t in pr.trainings.iterrows():
            i = X.index.get_loc(t["ab"])
            j = X.index.get_loc(t["train_bis"])
            self.assertLessEqual(j + h, i - 1 - h)          # Ziel bekannt + Embargo
        self.assertTrue(pr.wahrscheinlichkeit.iloc[:500].isna().all())
        self.assertTrue(pr.wahrscheinlichkeit.iloc[500:].notna().all())

    def test_zukunft_veraendert_vergangene_prognosen_nicht(self):
        X, y = kuenstliche_aufgabe(1000, seed=2)
        a = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=400, neu_alle=50)
        y2 = y.copy()
        y2.iloc[800:] = 1 - y2.iloc[800:]                    # Zukunft voellig anders
        X2 = X.copy()
        X2.iloc[800:] = 99.0
        b = pg.walk_forward_prognose(X2, y2, pg.logistisch, horizont=1, start=400, neu_alle=50)
        pd.testing.assert_series_equal(a.wahrscheinlichkeit.iloc[:800], b.wahrscheinlichkeit.iloc[:800])

    def test_echtes_signal_schlaegt_basisrate(self):
        X, y = kuenstliche_aufgabe(2000, seed=3)
        m = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=500, neu_alle=100)
        b = pg.walk_forward_prognose(X, y, pg.basisrate, horizont=1, start=500, neu_alle=100)
        v = pg.vergleiche(m, b)
        self.assertGreater(v["ci_unten"], 0)
        d = m.bewertbar()
        self.assertGreater(pg.guete(d["p"], d["y"])["auc"], 0.7)

    def test_reines_rauschen_kein_nachweis(self):
        X, y = kuenstliche_aufgabe(1500, seed=4, staerke=0.0)
        m = pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=500, neu_alle=100)
        b = pg.walk_forward_prognose(X, y, pg.basisrate, horizont=1, start=500, neu_alle=100)
        self.assertLess(pg.vergleiche(m, b)["ci_unten"], 0)

    def test_auc_und_bootstrap(self):
        self.assertAlmostEqual(pg.auc([0.1, 0.2, 0.8, 0.9], [0, 0, 1, 1]), 1.0)
        self.assertAlmostEqual(pg.auc([0.5, 0.5], [0, 1]), 0.5)
        bs = pg.block_bootstrap_mittel(np.ones(100), block=10, durchlaeufe=50)
        self.assertTrue(np.allclose(bs, 1.0))

    def test_als_gewichte(self):
        s = pd.Series([1, -1, 0, np.nan], index=pd.bdate_range("2020-01-01", periods=4))
        self.assertEqual(list(pg.als_gewichte(s, "GLD")["GLD"]), [1.0, 0.0, 0.0, 0.0])
        self.assertEqual(list(pg.als_gewichte(s, "GLD", short=True)["GLD"]), [1.0, -1.0, 0.0, 0.0])


if __name__ == "__main__":
    unittest.main()
