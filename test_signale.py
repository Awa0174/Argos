"""
Tests fuer signale.py (Gold-Signale 21-30). Laufen ohne Internet.
Start:  python -m unittest test_signale -v
"""
import unittest

import numpy as np
import pandas as pd

import signale as s
import validierung as v


def reihe(werte, start="2020-01-01"):
    return pd.Series(werte, index=pd.bdate_range(start, periods=len(werte)), dtype=float)


class Grundlagen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daten = s.demo_daten(tage=1500, seed=5)

    def test_alle_strategien_ohne_blick_in_die_zukunft(self):
        for name, (strategie, _, standard, ohne) in s.katalog().items():
            for p in [standard] + ([ohne] if ohne else []):
                with self.subTest(signal=name, params=p):
                    self.assertEqual(v.pruefe_lookahead(strategie, self.daten, p, stichproben=8), [])

    def test_gewichte_nur_gold_und_0_oder_1(self):
        for name, (strategie, _, standard, _) in s.katalog().items():
            with self.subTest(signal=name):
                g = strategie(self.daten, standard)
                self.assertEqual(list(g.columns), [s.GOLD])
                self.assertTrue(set(np.unique(g.values)) <= {0.0, 1.0})
                self.assertFalse(g.isna().any().any())

    def test_ein_aus(self):
        ein = reihe([0, 1, 0, 0, 0, 1]).astype(bool)
        aus = reihe([0, 0, 0, 1, 0, 1]).astype(bool)
        self.assertEqual(s._ein_aus(ein, aus).tolist(), [0, 1, 1, 0, 0, 1])

    def test_lagebild_laeuft(self):
        lage = s.lagebild(self.daten)
        self.assertIn("30 Cross-Asset-Punkte (0..4)", lage)


class MultiTimeframe(unittest.TestCase):          # 21
    def test_steigend_einig_fallend_einig(self):
        auf = s.multi_timeframe(reihe(np.linspace(100, 200, 300)), 5, 20, 50)
        ab = s.multi_timeframe(reihe(np.linspace(200, 100, 300)), 5, 20, 50)
        self.assertEqual(auf["einig"].iloc[-1], 1)
        self.assertEqual(ab["einig"].iloc[-1], -1)

    def test_widerspruch_ergibt_null(self):
        # langer Aufwaertstrend, dann kurzer Knick nach unten
        kurs = np.concatenate([np.linspace(100, 200, 280), np.linspace(200, 196, 5)])
        t = s.multi_timeframe(reihe(kurs), 5, 20, 50)
        self.assertEqual(t["kurz"].iloc[-1], -1)
        self.assertEqual(t["lang"].iloc[-1], 1)
        self.assertEqual(t["einig"].iloc[-1], 0)


class GoldDollar(unittest.TestCase):              # 22
    def test_erkennt_ungewoehnliche_schwaeche(self):
        rng = np.random.default_rng(0)
        rd = rng.normal(0, 0.005, 600)
        rg = -0.8 * rd + rng.normal(0, 0.002, 600)
        rg[-10:] -= 0.01                       # Gold faellt 10 Tage ohne Grund im Dollar
        d = s.gold_dollar_divergenz(reihe(100 * np.exp(np.cumsum(rg))), reihe(90 * np.exp(np.cumsum(rd))))
        self.assertAlmostEqual(d["beta"].iloc[-11], -0.8, delta=0.1)
        self.assertLess(d["z"].iloc[-1], -3)
        self.assertLess(abs(d["z"].iloc[-30]), 3)


class Sitzungen(unittest.TestCase):               # 23
    def test_nacht_plus_tag_ergibt_ganzen_tag(self):
        df = s.demo_daten(tage=300)[s.GOLD]
        t = s.nacht_und_tag(df)
        summe = t.loc["Nacht (Asien+Europa)", "Rendite/Jahr"] + t.loc["Tag (USA)", "Rendite/Jahr"]
        self.assertAlmostEqual(summe, t.loc["Ganzer Tag", "Rendite/Jahr"], places=2)

    def test_stundendaten_finden_die_starke_sitzung(self):
        rng = np.random.default_rng(1)
        idx = pd.date_range("2024-01-01", periods=24 * 200, freq="h")
        idx = idx[idx.dayofweek < 5]                         # Wochenende ohne Handel
        r = rng.normal(0, 0.001, len(idx))
        europa = (idx.hour >= 7) & (idx.hour < 13)
        r[europa] += 0.0005                                  # Europa hat eingebauten Aufwaertsdrall
        t = s.sitzungs_analyse(pd.DataFrame({"Close": 100 * np.exp(np.cumsum(r))}, index=idx))
        self.assertEqual(t["Rendite/Jahr"].idxmax(), "Europa")
        self.assertLess(t.loc["Europa", "p-Wert"], 0.01)

    def test_zeitzone_wird_umgerechnet(self):
        # Broker-Zeit Athen (UTC+2 im Winter): 09:00 dort = 07:00 UTC = Europa
        idx = pd.date_range("2024-01-08 00:00", periods=24 * 5, freq="h")
        r = np.where(idx.hour == 9, 0.01, 0.0)
        close = pd.DataFrame({"Close": 100 * np.exp(np.cumsum(r))}, index=idx)
        t = s.sitzungs_analyse(close, zeitzone="Europe/Athens")
        self.assertGreater(t.loc["Europa", "Rendite/Jahr"], 0)
        self.assertEqual(t.loc["Asien", "Rendite/Jahr"], 0)


class Ausbrueche(unittest.TestCase):              # 24
    def test_ohne_volumen_klare_fehlermeldung(self):
        df = s.demo_daten(tage=300)[s.DOLLAR]                # Index ohne Volumen
        with self.assertRaises(ValueError):
            s.ausbrueche(df)

    def test_volumen_filter_sortiert_aus(self):
        kurs = np.concatenate([np.full(60, 100.0), [105.0, 105, 105, 110]])
        vol = np.concatenate([np.full(60, 1000.0), [3000.0, 1000, 1000, 900]])
        df = pd.DataFrame({"High": kurs, "Low": kurs - 1, "Close": kurs, "Volume": vol},
                          index=pd.bdate_range("2020-01-01", periods=64))
        a = s.ausbrueche(df, fenster=20, vol_fenster=20)
        self.assertTrue(a["ausbruch"].iloc[60])
        self.assertGreaterEqual(a["vol_verhaeltnis"].iloc[60], 2.9)    # mit Volumen
        self.assertTrue(a["ausbruch"].iloc[63])
        self.assertLess(a["vol_verhaeltnis"].iloc[63], 1.5)            # ohne Volumen


class MeanReversionUndKompression(unittest.TestCase):   # 25, 26
    def test_z_und_effizienz(self):
        gerade = s.mean_reversion(reihe(np.linspace(100, 120, 60)))
        self.assertAlmostEqual(gerade["effizienz"].iloc[-1], 1.0)
        zick = s.mean_reversion(reihe([100, 101] * 30))
        self.assertLess(zick["effizienz"].iloc[-1], 0.1)
        sturz = s.mean_reversion(reihe(list(100 + np.sin(np.arange(59))) + [90]))
        self.assertLess(sturz["z"].iloc[-1], -3)

    def test_kompression_rang(self):
        rng = np.random.default_rng(2)
        r = np.concatenate([rng.normal(0, 0.02, 300), rng.normal(0, 0.002, 60)])
        k = s.kompression(reihe(100 * np.exp(np.cumsum(r))))
        self.assertLess(k["rang"].iloc[-1], 0.2)                  # ruhigstes Fuenftel des Jahres
        self.assertGreater(k["rang"].iloc[299], 0.2)


class VwapUndCrossAsset(unittest.TestCase):       # 27, 30
    def test_vwap_gewichtet_mit_volumen(self):
        idx = pd.bdate_range("2020-01-01", periods=2)
        df = pd.DataFrame({"High": [10.0, 20.0], "Low": [10.0, 20.0], "Close": [10.0, 20.0],
                           "Volume": [3.0, 1.0]}, index=idx)
        self.assertAlmostEqual(s.rollender_vwap(df, fenster=2)["vwap"].iloc[-1], 12.5)

    def test_cross_asset_punkte(self):
        daten = s.demo_daten(tage=600)
        x = s.cross_asset(daten).dropna()
        self.assertTrue(x["punkte"].between(0, 4).all())
        # Dollar faellt in den letzten 60 Tagen kuenstlich stark -> Punkt fuer Gold
        d = daten[s.DOLLAR].copy()
        d.iloc[-60:, :4] = d.iloc[-60:, :4].values * np.linspace(1, 0.8, 60)[:, None]
        daten[s.DOLLAR] = d
        self.assertEqual(s.cross_asset(daten)["dollar"].iloc[-1], 1)


if __name__ == "__main__":
    unittest.main()
