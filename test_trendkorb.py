"""
Tests fuer den Trend-Korb (trendkorb.py) und fuer Korb-Regeln in der Regel-Zentrale, ohne Internet.
Start:  python -m unittest test_trendkorb.py -v
"""
import unittest

import numpy as np
import pandas as pd

import regeln as rg
import regeln_pruefen as rp
import trendkorb as tk
import validierung as v


def welt(tage=3000, seed=0, trend_pa=0.0, drift_pa=0.0, vola_pa=0.16, dauer=250):
    """Kuenstliche Kurse fuer alle zehn Maerkte. trend_pa > 0: jeder Markt wechselt zwischen
    Aufwaerts- und Abwaertsphasen (im Mittel 'dauer' Tage lang) - eine Welt MIT echtem Trend."""
    rng = np.random.default_rng(seed)
    index = pd.bdate_range(tk.START, periods=tage)
    daten = {}
    for name in tk.MAERKTE:
        phase, t, z = np.ones(tage), 0, rng.choice([-1.0, 1.0])
        while t < tage:
            laenge = int(rng.exponential(dauer)) + 20
            phase[t:t + laenge] = z
            z, t = -z, t + laenge
        r = (drift_pa + trend_pa * phase) / 252 + vola_pa / np.sqrt(252) * rng.normal(0, 1, tage)
        close = 100 * np.exp(np.cumsum(r))
        opn = np.concatenate([[100.0], close[:-1]]) * np.exp(rng.normal(0, 0.003, tage))
        daten[name] = pd.DataFrame({"Open": opn, "High": np.maximum(opn, close) * 1.001,
                                    "Low": np.minimum(opn, close) * 0.999, "Close": close}, index=index)
    return daten


class TestStrategie(unittest.TestCase):
    def setUp(self):
        self.daten = welt(seed=1, trend_pa=0.15)
        self.g = tk.strategie(self.daten, tk.STANDARD)

    def test_nur_ganze_plaetze(self):
        self.assertEqual(list(self.g.columns), list(tk.MAERKTE))
        self.assertTrue(np.isin(self.g.values, [0.0, tk.PLATZ]).all())
        self.assertLessEqual(self.g.sum(axis=1).max(), 1.0 + 1e-9)       # nie Hebel
        self.assertEqual(self.g.iloc[:200].abs().sum().sum(), 0.0)       # ohne Durchschnitt kein Platz

    def test_entscheidung_nur_am_monatsersten(self):
        wechsel = (self.g.diff().abs().sum(axis=1) > 0)
        tage = self.g.index[wechsel.values]
        self.assertGreater(len(tage), 20)
        erster = pd.Series(tk.entscheidungstage(self.g.index), index=self.g.index)
        self.assertTrue(erster[tage].all())
        # ... und ein Monatserster ist wirklich der erste Handelstag des Monats
        for tag in tage[:20]:
            vortag = self.g.index[self.g.index.get_loc(tag) - 1]
            self.assertNotEqual(tag.month, vortag.month)

    def test_kein_blick_in_die_zukunft(self):
        self.assertEqual(v.pruefe_lookahead(tk.strategie, self.daten, tk.STANDARD, stichproben=40), [])

    def test_vergleich_ist_derselbe_korb_ohne_regel(self):
        h = tk.korb_halten(self.daten)
        self.assertTrue((h.values == tk.PLATZ).all())
        self.assertEqual(list(h.columns), list(self.g.columns))

    def test_in_einer_welt_mit_trend_besser_als_halten(self):
        besser = 0
        for seed in range(6):
            d = welt(seed=seed, trend_pa=0.20)
            regel = v.sharpe(v.simuliere(d, tk.strategie(d, tk.STANDARD)).renditen.iloc[tk.VORLAUF:])
            halten = v.sharpe(v.simuliere(d, tk.korb_halten(d)).renditen.iloc[tk.VORLAUF:])
            besser += regel > halten
        self.assertGreaterEqual(besser, 5)

    def test_ohne_trend_kein_vorteil_gegen_halten(self):
        # Maerkte steigen nur gleichmaessig: Timing kann nichts bringen, Halten ist besser
        schlechter = 0
        for seed in range(6):
            d = welt(seed=seed, drift_pa=0.06)
            regel = v.sharpe(v.simuliere(d, tk.strategie(d, tk.STANDARD)).renditen.iloc[tk.VORLAUF:])
            halten = v.sharpe(v.simuliere(d, tk.korb_halten(d)).renditen.iloc[tk.VORLAUF:])
            schlechter += regel < halten
        self.assertGreaterEqual(schlechter, 5)

    def test_fehlender_markt_bricht_ab(self):
        import alternativ.basis as basis
        alt = basis.lade_kurse
        basis.lade_kurse = lambda ticker, start="2005-01-01": {t: self.daten[t] for t in ticker if t != "DBC"}
        try:
            with self.assertRaises(SystemExit):
                tk.lade(demo=False)
        finally:
            basis.lade_kurse = alt

    def test_angleichen_gemeinsamer_kalender(self):
        d = dict(self.daten)
        d["GLD"] = d["GLD"].iloc[50:]                                    # Gold startet spaeter
        gleich = tk.angleichen(d)
        self.assertTrue(all(len(x) == len(self.daten["SPY"]) - 50 for x in gleich.values()))


class TestKorbRegelInDerZentrale(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.regel = rg._trendkorb(True)[0][0]
        cls.heute = cls.regel.daten["SPY"].index[-1]

    def test_regel_kennt_alle_maerkte(self):
        self.assertEqual(self.regel.maerkte, list(tk.MAERKTE))
        self.assertAlmostEqual(self.regel.voll, 0.1)
        self.assertFalse(self.regel.handelbar)            # nur 2 von 10 Maerkten haben ein MT5-Symbol
        self.assertIsNotNone(rg.hypothese_fuer(self.regel.name, rg.hypothesen_laden()))

    def test_handelbar_ab_80_prozent_der_maerkte(self):
        alt = dict(rg.MT5_SYMBOL)
        try:
            rg.MT5_SYMBOL.update({t: t + ".x" for t in list(tk.MAERKTE)[:8]})
            self.assertTrue(self.regel.handelbar)
        finally:
            rg.MT5_SYMBOL.clear()
            rg.MT5_SYMBOL.update(alt)

    def test_eine_stimme_je_markt(self):
        st = rg.stimmen_heute([self.regel], {}, heute=self.heute)
        self.assertEqual([z["ziel"] for z in st], list(tk.MAERKTE))
        self.assertEqual({z["regel"] for z in st}, {tk.NAME})
        for z in st:
            self.assertIn(z["anteil"], (0.0, 1.0))        # Gewicht 0,1 heisst "Platz ganz belegt"
            self.assertFalse(z["handelbar"])
        self.assertEqual({z["mt5"] for z in st if z["mt5"]}, {"US500", "XAUUSD"})

    def test_nicht_handelbarer_korb_stimmt_nicht_mit(self):
        frei = {"regeln": {tk.NAME: {"freigegeben": True, "params": tk.STANDARD}}}
        st = rg.stimmen_heute([self.regel], frei, heute=self.heute)
        self.assertTrue(all(z["freigegeben"] for z in st))
        e = rg.entscheiden(st, ["US500", "XAUUSD"])
        self.assertIs(e["US500"].investiert, False)
        self.assertIn("keine freigegebene Regel", e["US500"].text)

    def test_handelbarer_korb_stimmt_mit_seinem_anteil(self):
        zeile = {"regel": tk.NAME, "bereich": "Trend-Korb", "ziel": "SPY", "mt5": "US500", "freigegeben": True,
                 "handelbar": True, "gewicht": 0.1, "anteil": 1.0, "datum": self.heute, "fehler": ""}
        self.assertIs(rg.entscheiden([zeile], ["US500"])["US500"].investiert, True)
        self.assertIs(rg.entscheiden([{**zeile, "gewicht": 0.0, "anteil": 0.0}], ["US500"])["US500"].investiert, False)

    def test_pruefung_laeuft_mit_dem_ganzen_korb(self):
        rp.bericht.clear()
        e = rp.pruefe(self.regel, v.Versuchsbuch(), 10)
        self.assertEqual(e["maerkte"], list(tk.MAERKTE))
        self.assertFalse(e["handelbar"])
        self.assertIn("wf_bestanden", e["werte"])
        text = "\n".join(rp.bericht)
        self.assertIn("Korb halten", text)                 # Pruefung 3 vergleicht mit dem gehaltenen Korb
        self.assertIn("10 Maerkte als ein Portfolio", text)


if __name__ == "__main__":
    unittest.main()
