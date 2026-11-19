"""Tests fuer 81 Market Regime Classifier."""
import unittest

import numpy as np
import pandas as pd

from modelle import regime as rg
from modelle.merkmale import pruefe_merkmal_lookahead
from modelle.testdaten import kuenstliche_kurse

WECHSEL = (1000, 1300, 2000, 2400)        # ruhig | unruhig | ruhig | unruhig | ruhig


def _unruhig_maske(n):
    m = np.zeros(n, bool)
    m[1000:1300] = True
    m[2000:2400] = True
    return m


class TestRegime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daten = kuenstliche_kurse(3000, seed=51, regime_wechsel=WECHSEL)
        cls.close = cls.daten["TEST"]["Close"]
        cls.r = np.log(cls.close).diff()

    def test_vola_regime(self):
        v = rg.vola_regime(self.close)
        unruhig = _unruhig_maske(len(v))
        innen = unruhig & (np.arange(len(v)) % 1000 > 30)      # nach 20-Tage-Fenster Anlauf
        self.assertGreater((v[innen] == "unruhig").mean(), 0.9)
        self.assertTrue(v.iloc[:252].isna().all())

    def test_vola_rang_nur_vergangenheit(self):
        a = rg.vola_rang(self.close)
        b = rg.vola_rang(self.close.iloc[:1500])
        pd.testing.assert_series_equal(a.iloc[:1500], b)

    def test_hmm_lernt_zwei_phasen(self):
        m = rg.GaussHMM(2).fit(self.r.dropna().values)
        sd = np.sqrt(m.varianz[:, 0])
        self.assertAlmostEqual(sd[0], 0.006, delta=0.0015)
        self.assertAlmostEqual(sd[1], 0.022, delta=0.004)
        self.assertGreater(m.mittlere_dauer().min(), 50)

    def test_hmm_walk_forward_ohne_zukunft(self):
        h = rg.hmm_regime(self.r, 2, start=756, neu_alle=252)
        unruhig = _unruhig_maske(len(h))
        innen = unruhig & (np.arange(len(h)) >= 1010)
        self.assertGreater((h["zustand"][innen] == 1).mean(), 0.9)
        # Erst wenn das Training schon eine unruhige Phase kannte (Neu-Training bei Tag 1512),
        # bedeutet Zustand 1 wirklich "unruhig". Davor teilt das HMM die ruhige Zeit in zwei Teile.
        self.assertLess((h["zustand"][~unruhig & (np.arange(len(h)) > 1520)] == 1).mean(), 0.05)
        r2 = self.r.copy()
        r2.iloc[2500:] = r2.iloc[2500:] * 10          # Zukunft anders
        h2 = rg.hmm_regime(r2, 2, start=756, neu_alle=252)
        pd.testing.assert_frame_equal(h.iloc[:2500], h2.iloc[:2500])

    def test_regime_quelle_lookahead(self):
        q = rg.regime_quelle("TEST")
        fehler = pruefe_merkmal_lookahead(q, self.daten, self.close.index, stichproben=4)
        self.assertEqual(fehler, [])

    def test_trend_und_wechsel(self):
        idx = pd.bdate_range("2020-01-01", periods=400)
        auf = pd.Series(np.linspace(100, 200, 400), index=idx)
        t = rg.trend_regime(auf)
        self.assertEqual(t.iloc[-1], "aufwaerts")
        self.assertEqual(rg.wechsel_statistik(t)["wechsel_pro_jahr"], 0)

    def test_nach_regime_und_filter(self):
        import validierung as v
        v_reg = rg.vola_regime(self.close)
        tab = rg.nach_regime(self.r.fillna(0), v_reg)
        self.assertGreater(tab.loc["unruhig", "Vola"], 2 * tab.loc["ruhig", "Vola"])
        self.assertAlmostEqual(tab["Anteil"].sum(), 1.0)
        nur_ruhig = rg.regime_filter(v.halten_strategie, v_reg, {"ruhig"})
        w = nur_ruhig(self.daten, {})
        self.assertTrue((w["TEST"][v_reg != "ruhig"] == 0).all())
        self.assertTrue((w["TEST"][v_reg == "ruhig"] == 1).all())


if __name__ == "__main__":
    unittest.main()
