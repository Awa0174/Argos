"""Tests fuer 88 Uncertainty-Aware Abstention."""
import unittest

import numpy as np
import pandas as pd

from modelle import enthaltung as en
from modelle import prognose as pg
from modelle.testdaten import kuenstliche_aufgabe, wahre_wahrscheinlichkeit


def _modell(staerke, seed, n=2500):
    X, y = kuenstliche_aufgabe(n, seed=seed, staerke=staerke)
    return pg.walk_forward_prognose(X, y, pg.logistisch, horizont=1, start=500, neu_alle=100)


class TestEnthaltung(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gut = _modell(1.0, 11)
        cls.leer = _modell(0.0, 12)

    def test_rauschen_fuehrt_fast_nie_zu_signalen(self):
        e = en.entscheide(self.leer)
        b = en.bewerte(e, self.leer.ziel)
        self.assertLess(b["abdeckung"], 0.05)

    def test_echtes_signal_wird_genutzt_und_ist_treffsicherer(self):
        e = en.entscheide(self.gut)
        b = en.bewerte(e, self.gut.ziel)
        self.assertGreater(b["abdeckung"], 0.3)
        self.assertGreater(b["ci_signal"][0], 0.5)
        self.assertGreater(b["trefferquote_signal"], b["trefferquote_alle"] - 0.01)

    def test_unbelegte_selbstsicherheit_wird_ausgefiltert(self):
        # Mittlere Sicherheit ist echt, hohe Sicherheit ist reines Rauschen (typisch fuer
        # ueberangepasste Modelle). Die Belege-Pruefung muss die hohen Werte meiden.
        rng = np.random.default_rng(14)
        n = 6000
        p = rng.uniform(0.1, 0.9, n)
        echt = np.abs(p - 0.5) < 0.15
        wahr = np.where(echt, 0.5 + 2 * (p - 0.5), 0.5)
        y = (rng.random(n) < wahr).astype(float)
        idx = pd.bdate_range("2005-01-03", periods=n)
        pr = pg.Prognose("teils", pd.Series(p, idx), pd.Series(y, idx), 1)
        e = en.entscheide(pr)
        b = en.bewerte(e.iloc[1000:], pr.ziel)
        hoch = np.abs(e["p"] - 0.5) > 0.25
        self.assertLess((e["signal"][hoch].iloc[1000:] != 0).mean(), 0.1)
        self.assertGreater(b["vorteil_ci"][0], 0)

    def test_aufwaertsmarkt_ist_kein_koennen(self):
        # Kurs steigt an 60 % der Tage; das Modell sagt immer irgendwas ueber 50 %, ohne Wissen.
        rng = np.random.default_rng(16)
        n = 4000
        y = (rng.random(n) < 0.6).astype(float)
        p = rng.uniform(0.55, 0.75, n)
        idx = pd.bdate_range("2005-01-03", periods=n)
        pr = pg.Prognose("drift", pd.Series(p, idx), pd.Series(y, idx), 1)
        e = en.entscheide(pr)
        self.assertLess((e["signal"] != 0).mean(), 0.03)
        self.assertAlmostEqual(e["messlatte"].iloc[-1], 0.6, delta=0.03)

    def test_belege_fenster_reagiert_auf_nachlassen(self):
        rng = np.random.default_rng(15)
        n = 5000
        p = rng.uniform(0.2, 0.8, n)
        wahr = np.where(np.arange(n) < 3000, p, 0.5)          # ab Tag 3000 wertlos
        y = (rng.random(n) < wahr).astype(float)
        idx = pd.bdate_range("2005-01-03", periods=n)
        pr = pg.Prognose("nachlassen", pd.Series(p, idx), pd.Series(y, idx), 1)
        lang = en.entscheide(pr)
        kurz = en.entscheide(pr, en.EnthaltungsRegeln(belege_fenster=500))
        spaet = slice(4000, n)
        self.assertLess((kurz["signal"].iloc[spaet] != 0).mean(), (lang["signal"].iloc[spaet] != 0).mean() - 0.3)

    def test_belege_nur_aus_der_vergangenheit(self):
        e1 = en.entscheide(self.gut)
        y2 = self.gut.ziel.copy()
        y2.iloc[1800:] = 1 - y2.iloc[1800:]
        e2 = en.entscheide(pg.Prognose("x", self.gut.wahrscheinlichkeit, y2, 1))
        pd.testing.assert_frame_equal(e1.iloc[:1801], e2.iloc[:1801])
        self.assertFalse(e1.iloc[1810:].equals(e2.iloc[1810:]))

    def test_horizont_verlangt_mehr_belege(self):
        p = self.gut.mit(self.gut.wahrscheinlichkeit)
        p10 = pg.Prognose("h10", p.wahrscheinlichkeit, p.ziel, horizont=10)
        a = en.entscheide(p)
        b = en.entscheide(p10)
        self.assertLess((b["signal"] != 0).mean(), (a["signal"] != 0).mean())

    def test_sperre_und_streuung(self):
        idx = self.gut.wahrscheinlichkeit.index
        sperre = pd.Series(False, index=idx)
        sperre.iloc[2000:2100] = True
        streu = pd.Series(0.0, index=idx)
        streu.iloc[2200:2300] = 0.2
        e = en.entscheide(self.gut, streuung=streu, sperren={"Drift": sperre})
        self.assertTrue((e["signal"].iloc[2000:2100] == 0).all())
        self.assertTrue((e["grund"].iloc[2000:2100] == "Sperre").all())
        self.assertEqual(e["detail"].iloc[2000], "Drift")
        self.assertTrue((e["grund"].iloc[2200:2300].isin(["Modelle uneinig", "Vorsprung zu klein"])).all())

    def test_vor_dem_training_kein_signal(self):
        e = en.entscheide(self.gut)
        self.assertTrue((e["grund"].iloc[:500] == "keine Prognose").all())
        self.assertIn("KEIN Signal", en.heute(e.iloc[:10]))

    def test_heute_text(self):
        e = en.entscheide(self.gut)
        letzte_signal = e[e["signal"] != 0].iloc[:1]
        self.assertIn("Signal", en.heute(letzte_signal))

    def test_abdeckungs_kurve(self):
        X, y = kuenstliche_aufgabe(20000, seed=13)
        k = en.abdeckungs_kurve(wahre_wahrscheinlichkeit(X), y)
        self.assertEqual(k["abdeckung"].iloc[0], 1.0)
        self.assertTrue(k["abdeckung"].is_monotonic_decreasing)
        self.assertGreater(k["trefferquote"].iloc[-1], k["trefferquote"].iloc[0] + 0.1)


if __name__ == "__main__":
    unittest.main()
