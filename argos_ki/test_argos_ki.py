"""Tests fuer Argos v1 (argos_ki/). Start aus dem Hauptordner:
    python -m unittest argos_ki.test_argos_ki -v
Alles mit kuenstlichen Kursen, ohne Internet."""
from __future__ import annotations

import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from argos_ki import daten as dn
from argos_ki import datencheck as dc
from argos_ki import merkmale as mk
from argos_ki import meta as mt
from argos_ki import modelle as md
from argos_ki import replay as rp
from argos_ki import studie as st
from argos_ki import universum as u


def _tab(tage, close=100.0, offen=None, div=None, volumen=1e6):
    n = len(tage)
    close = np.full(n, close, float) if np.isscalar(close) else np.asarray(close, float)
    offen = close.copy() if offen is None else (np.full(n, offen, float) if np.isscalar(offen) else np.asarray(offen))
    return pd.DataFrame({"Open": offen, "Close": close, "Adj Close": close, "Volume": float(volumen),
                         "Dividends": np.zeros(n) if div is None else div, "Stock Splits": 0.0}, index=tage)


_ROH = None
_TAFEL = None


def demo_tafel():
    """Kuenstliche Tafel (einmal je Testlauf gebaut)."""
    global _ROH, _TAFEL
    if _TAFEL is None:
        _ROH = dn.demo_roh(vorteil=0.0015)
        _TAFEL = dn.tafel_bauen(_ROH)[0]
    return _TAFEL


class TestDaten(unittest.TestCase):
    def test_holdout_wird_zuerst_abgeschnitten(self):
        tage = pd.bdate_range("2022-06-01", "2022-08-31")
        self.assertTrue((dn.abschneiden(_tab(tage)).index < pd.Timestamp("2022-07-05")).all())

    def test_tafel_endet_vor_dem_holdout(self):
        t = demo_tafel()
        self.assertLess(t.tage[-1], pd.Timestamp(u.HOLDOUT_AB))
        roh = dn.demo_roh(bis=dt.date(2023, 3, 1))          # Kurse bis 2023: duerfen nicht hineinwirken
        t2 = dn.tafel_bauen(roh)[0]
        self.assertLess(t2.tage[-1], pd.Timestamp(u.HOLDOUT_AB))

    def test_gesamtertrag_rechnet_dividende_ein(self):
        tage = pd.bdate_range("2020-01-01", periods=5)
        tab = _tab(tage, close=[100, 100, 99, 99, 99], div=np.array([0, 0, 1.0, 0, 0]))
        g = dn.gesamtertrag(tab)
        self.assertAlmostEqual(g["schluss"].iloc[2] / g["schluss"].iloc[1], 1.0)
        self.assertAlmostEqual(g["eroeffnung"].iloc[3] / g["eroeffnung"].iloc[1], 1.0)

    def test_stooq_wird_abgelehnt(self):
        tage = dn.nyse_tage(dt.date(2006, 1, 2), dt.date(2007, 1, 1))
        with self.assertRaises(dn.DatenFehler):
            dn.pruefen_wert("SPY", _tab(tage), "stooq", tage, True)

    def test_zu_viele_luecken_und_nullkurse(self):
        tage = dn.nyse_tage(dt.date(2006, 1, 2), dt.date(2007, 1, 1))
        with self.assertRaises(dn.DatenFehler):
            dn.pruefen_wert("SPY", _tab(tage[::2]), "yahoo", tage, True)
        kurse = np.full(len(tage), 10.0)
        kurse[5] = 0.0
        with self.assertRaises(dn.DatenFehler):
            dn.pruefen_wert("SPY", _tab(tage, close=kurse), "yahoo", tage, True)
        self.assertEqual(dn.pruefen_wert("SPY", _tab(tage[:-20].append(tage[-19:])), "yahoo", tage, True)
                         ["fehlende_handelstage"], 1)

    def test_fehlender_wert_bricht_ab(self):
        roh = dict(dn.demo_roh())
        roh.pop("XLK")
        with self.assertRaises(dn.DatenFehler):
            dn.tafel_bauen(roh)


class TestMerkmale(unittest.TestCase):
    def test_entscheidungstage_sind_wochenende(self):
        tage = dn.nyse_tage(dt.date(2007, 6, 1), dt.date(2008, 1, 31))
        pos = mk.entscheidungstage(tage)
        self.assertEqual(tage[pos[0]], pd.Timestamp("2007-07-06"))
        # Thanksgiving-Woche 2007 endet am Freitag 23.11. (kurzer Tag, offen)
        self.assertIn(pd.Timestamp("2007-11-23"), tage[pos])
        # Neujahrswoche: 28.12.2007 ist Freitag
        self.assertIn(pd.Timestamp("2007-12-28"), tage[pos])
        tage08 = dn.nyse_tage(dt.date(2008, 3, 1), dt.date(2008, 4, 30))
        self.assertIn(pd.Timestamp("2008-03-20"), tage08[mk.entscheidungstage(tage08)])   # Karfreitag 21.03. zu
        for p in pos:
            self.assertTrue(p == len(tage) - 1 or tage[p + 1].to_period("W-FRI") != tage[p].to_period("W-FRI"))

    def test_kein_blick_in_die_zukunft(self):
        t = demo_tafel()
        d = mk.entscheidungstage(t.tage)[300]
        vorher = mk.tafel_merkmale(t)
        geaendert = dn.Tafel(t.tage, t.eroeffnung.copy(), t.schluss.copy(), t.roh_schluss.copy(), t.volumen.copy(),
                             t.erster_tag)
        for tab in (geaendert.eroeffnung, geaendert.schluss, geaendert.roh_schluss, geaendert.volumen):
            tab.iloc[d + 1:] *= 3.0
        nachher = mk.tafel_merkmale(geaendert)
        for name in mk.ALLE:
            pd.testing.assert_series_equal(vorher[name].iloc[d], nachher[name].iloc[d], check_names=False)

    def test_ziel_ist_nettoertrag_eroeffnung_zu_eroeffnung(self):
        t = demo_tafel()
        f = mk.lernfaelle(t)
        z = f.dropna(subset=["ziel"]).iloc[100]
        o = t.eroeffnung[z["etf"]]
        self.assertEqual(z["kauf"], z["tag"] + 1)
        self.assertEqual(z["verkauf"], z["kauf"] + u.HALTEN)
        self.assertAlmostEqual(z["ziel"], o.iat[z["verkauf"]] / o.iat[z["kauf"]] - 1 - 2 * u.KOSTEN_JE_SEITE)

    def test_nur_mit_vorlauf_zugelassen(self):
        t = demo_tafel()
        f = mk.lernfaelle(t)
        for etf, g in f.groupby("etf"):
            self.assertGreaterEqual(int(g["tag"].min()) - t.erster_tag[etf], u.VORLAUF)


class TestReplay(unittest.TestCase):
    def setUp(self):
        tage = pd.bdate_range("2010-01-01", periods=80)
        o = pd.DataFrame(100.0, index=tage, columns=u.ALLE_WERTE)
        self.t = dn.Tafel(tage, o, o.copy(), o.copy(), o.copy(), {w: -1000 for w in u.ALLE_WERTE})

    def test_feste_kurse_kosten_nur_gebuehren(self):
        schaetzung = pd.Series(np.linspace(0.05, -0.05, len(u.ETFS)), index=u.ETFS)
        d = rp.platz_depot(self.t, {5: schaetzung}, 5, 60)
        self.assertEqual(len(d.kaeufe), u.PLAETZE)
        self.assertTrue((d.kaeufe["betrag"] - 0.2).abs().max() < 1e-12)
        self.assertAlmostEqual(d.werte.iloc[-1], 1 - 2 * u.KOSTEN_JE_SEITE + u.KOSTEN_JE_SEITE ** 2, places=12)
        self.assertEqual(d.investiert.loc[self.t.tage[5 + u.HALTEN]], 0.0)

    def test_nur_ueber_null_und_platz_frei(self):
        schaetzung = pd.Series(-0.01, index=u.ETFS)
        schaetzung["GLD"] = 0.02
        d = rp.platz_depot(self.t, {5: schaetzung, 10: schaetzung}, 5, 60)
        self.assertEqual(d.kaeufe["etf"].tolist(), ["GLD"])            # zweiter Kauf: GLD wird schon gehalten

    def test_kein_kauf_wenn_verkauf_nach_ende(self):
        d = rp.platz_depot(self.t, {50: pd.Series(0.1, index=u.ETFS)}, 5, 60)
        self.assertTrue(d.kaeufe.empty)

    def test_festes_kapital(self):
        o = self.t.eroeffnung.copy()
        o.iloc[6:] = 200.0                                                 # erste Kaeufe verdoppeln sich
        t = dn.Tafel(self.t.tage, o, o.copy(), o.copy(), o.copy(), self.t.erster_tag)
        s = pd.Series(np.linspace(0.05, 0.01, len(u.ETFS)), index=u.ETFS)
        d = rp.platz_depot(t, {5: s.iloc[:2], 7: s}, 5, 60)
        # Tag 7: Depotwert = 0,6 + 2*0,2*2*(1-k) -> je Kauf ein Fuenftel davon, hoechstens das Bargeld
        zweite = d.kaeufe[d.kaeufe["datum"] == t.tage[7]]
        self.assertAlmostEqual(zweite["betrag"].sum(), 0.6, places=12)
        self.assertEqual(len(zweite), 3)

    def test_korb_feste_kurse(self):
        d = rp.korb_depot(self.t, 5, 60)
        self.assertEqual(len(d.kaeufe), 3)                                 # drei Monatsanfaenge
        self.assertAlmostEqual(d.werte.iloc[-1], 1 - u.KOSTEN_JE_SEITE, places=12)

    def test_monatsrenditen(self):
        d = rp.halten(self.t, "SPY", 5, 60)
        self.assertAlmostEqual(float((1 + d.monate()).prod()), d.werte.iloc[-1])


class TestModelle(unittest.TestCase):
    def test_lernfaelle_ragen_nie_ins_testjahr(self):
        t = demo_tafel()
        f = mk.lernfaelle(t)
        gesehen = []

        def merken(art, x, y, verlust_gewicht=1.0):
            gesehen.append(f.loc[x.index, "verkauf"].max())
            return md.neues_modell("ridge").fit(x, y)

        with mock.patch.object(md, "lernen", side_effect=merken):
            test, info, _ = md.vorwaerts(f, "ridge", len(t.tage) - 1)
        erste = test.groupby(test["datum"].dt.year)["tag"].min()
        self.assertEqual(list(info), u.TESTJAHRE)
        for jahr, max_verkauf in zip(info, gesehen):
            self.assertLess(max_verkauf, erste[jahr])
        self.assertTrue((test["verkauf"] <= len(t.tage) - 1).all())

    def test_vier_feste_modelle(self):
        self.assertEqual(list(md.MODELLE), ["hauptmodell", "ridge", "ohne_markt", "verluststrafe"])
        self.assertNotIn("vix", md.MODELLE["ohne_markt"]["merkmale"])
        x = pd.DataFrame({"a": [0.0, 1, 2, 3] * 100})
        y = pd.Series([-1.0, 1, -1, 1] * 100)
        self.assertIsNotNone(md.lernen("boosting", x, y, 2.0))
        self.assertIsNotNone(md.lernen("ridge", x, y, 2.0))


class TestMeta(unittest.TestCase):
    def setUp(self):
        tage = pd.bdate_range("2010-01-01", periods=80)
        o = pd.DataFrame(100.0, index=tage, columns=u.ALLE_WERTE)
        self.t = dn.Tafel(tage, o, o.copy(), o.copy(), o.copy(), {w: -1000 for w in u.ALLE_WERTE})
        self.etfs = mt.UNIVERSEN["B"]

    def test_platz_ist_ein_ntel_und_handel_nur_bei_wechsel(self):
        an = pd.Series(False, index=self.etfs)
        an[["SPY", "GLD"]] = True
        d = mt.zustand_depot(self.t, {5: an, 8: an, 12: an}, 5, 15, self.etfs)
        self.assertEqual(len(d.kaeufe), 1)                                  # Tag 8 und 12: kein Wechsel
        self.assertAlmostEqual(d.kaeufe["betrag"].iloc[0], 0.2, places=12)  # zwei Plaetze je 1/10
        self.assertAlmostEqual(d.werte.iloc[-1], 1 - 0.2 * u.KOSTEN_JE_SEITE, places=12)
        self.assertAlmostEqual(d.investiert.iloc[-1], 0.2 * (1 - u.KOSTEN_JE_SEITE) / d.werte.iloc[-1], places=12)

    def test_verkauf_bei_aus_und_monatsausgleich(self):
        an = pd.Series(False, index=self.etfs)
        an["SPY"] = True
        aus = pd.Series(False, index=self.etfs)
        d = mt.zustand_depot(self.t, {5: an, 10: aus}, 5, 15, self.etfs)
        self.assertEqual(d.investiert.iloc[-1], 0.0)
        self.assertEqual(len(d.kaeufe), 2)
        o = self.t.eroeffnung.copy()
        o.loc[o.index[8]:, "SPY"] = 200.0                                   # Platz waechst auf das Doppelte
        t = dn.Tafel(self.t.tage, o, o.copy(), o.copy(), o.copy(), self.t.erster_tag)
        d = mt.zustand_depot(t, {5: an}, 5, 60, self.etfs)
        monatsanfang = [x for x in d.kaeufe["datum"] if x != t.tage[5]]
        self.assertTrue(monatsanfang)                                       # am Monatsersten wird gekuerzt
        self.assertLess(d.investiert.iloc[-1], 0.11)

    def test_pruefer_kann_nur_streichen(self):
        t = demo_tafel()
        f = mk.lernfaelle(t)
        an = mt.an_faelle(f, self.etfs)
        self.assertTrue((an["abstand_sma200"] > 0).all())
        self.assertTrue(set(an["etf"]) <= set(self.etfs))
        test = an[an["datum"].dt.year == 2015].copy()
        test["schaetzung"] = np.where(np.arange(len(test)) % 2 == 0, 0.9, 0.1)
        ab = int(test["tag"].min())
        trend = mt.zustaende(f[f["datum"].dt.year == 2015], self.etfs, None, ab)
        meta = mt.zustaende(f[f["datum"].dt.year == 2015], self.etfs, test, ab)
        self.assertEqual(set(trend), set(meta))
        for tag in trend:
            self.assertTrue((~meta[tag] | trend[tag]).all())                # meta an => trend an
        self.assertLess(sum(m.sum() for m in meta.values()), sum(x.sum() for x in trend.values()))

    def test_pruefer_lernt_nie_aus_dem_testjahr(self):
        t = demo_tafel()
        an = mt.an_faelle(mk.lernfaelle(t), self.etfs)
        gesehen = []

        def merken(art, x, y):
            gesehen.append(an.loc[x.index, "verkauf"].max())
            self.assertTrue(set(y.unique()) <= {0.0, 1.0})
            return mt.neuer_pruefer("logistisch").fit(x, y)

        with mock.patch.object(mt, "lernen", side_effect=merken):
            test, info = mt.vorwaerts(an, "logistisch")
        erste = test.groupby(test["datum"].dt.year)["tag"].min()
        self.assertEqual(list(info), u.TESTJAHRE)
        for jahr, max_verkauf in zip(info, gesehen):
            self.assertLess(max_verkauf, erste[jahr])
        self.assertTrue(test["schaetzung"].between(0, 1).all())

    def test_festlegungen(self):
        self.assertEqual(mt.SCHWELLE, 0.5)
        self.assertEqual(len(mt.UNIVERSEN["A"]), 28)
        self.assertEqual(len(mt.UNIVERSEN["B"]), 10)
        self.assertEqual(mt.SHARPES_V1, [0.78, 0.21, 0.62, 0.43])


class TestUrteil(unittest.TestCase):
    def test_drei_urteile(self):
        alle = {"a": True, "b": True}
        self.assertEqual(st.urteil(0.3, alle)["art"], "bestaetigt")
        self.assertEqual(st.urteil(0.3, {"a": True, "b": False})["art"], "offen")
        self.assertEqual(st.urteil(-0.1, alle)["art"], "nicht_bestaetigt")
        self.assertEqual(st.urteil(float("nan"), alle)["art"], "nicht_bestaetigt")


class TestDatencheck(unittest.TestCase):
    def test_holen_und_bericht_ohne_renditen(self):
        tage = dn.nyse_tage(dt.date(2005, 1, 3), dt.date(2023, 6, 30))

        def laden(ticker, start):
            return _tab(tage).rename_axis("Date")

        with tempfile.TemporaryDirectory() as ordner:
            ordner = Path(ordner)
            with mock.patch("builtins.print"):
                code = dc.main(["--holen"], ordner=ordner / "archiv", laden=laden, ausgabe=ordner / "aus")
            self.assertEqual(code, 0)
            text = (ordner / "aus" / "datencheck.md").read_text(encoding="utf-8")
            self.assertIn("alles brauchbar", text)
            self.assertNotIn("Rendite |", text)
            self.assertIn("2022-07-01", "".join(dn.aus_archiv(ordner / "archiv")[0]["SPY"][0].index.astype(str)))
            with mock.patch("builtins.print"):
                self.assertEqual(dc.main([], ordner=ordner / "leer", ausgabe=ordner / "aus"), 1)


if __name__ == "__main__":
    unittest.main()
