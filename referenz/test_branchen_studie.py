"""Tests fuer referenz/branchen_studie.py. Nur kuenstliche Daten, nichts im Projektordner wird angefasst."""
import io
import json
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import laufzettel  # noqa: E402
from echtdaten import archiv  # noqa: E402
from referenz import branchen_studie as bs  # noqa: E402


def french_text(tab: pd.DataFrame, abschnitt: str | None, danach: str) -> str:
    kopf = "This file was created by CMPT_IND_RETS using the 202609 CRSP database.\nZweite Zeile, mit Komma.\n\n"
    zeilen = [kopf]
    if abschnitt:
        zeilen.append(f"  {abschnitt}\n")
    zeilen.append("," + ",".join(tab.columns) + "\n")
    for monat, werte in tab.iterrows():
        zeilen.append(f"{monat.year}{monat.month:02d}," + ",".join(f"{w:8.2f}" for w in werte) + "\n")
    zeilen.append(f"\n  {danach}\n," + ",".join(tab.columns) + "\n")
    zeilen.append("192607," + ",".join("   77.00" for _ in tab.columns) + "\n")       # darf nie gelesen werden
    zeilen.append("  1927," + ",".join("   88.00" for _ in tab.columns) + "\n")
    return "".join(zeilen)


def als_zip(text: str, name: str) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr(name, text)
    return puffer.getvalue()


def zips(daten: dict) -> dict:
    return {"branchen": als_zip(french_text(daten["branchen"], bs.ABSCHNITT, "Average Equal Weighted Returns -- Monthly"),
                                "12_Industry_Portfolios.csv"),
            "faktoren": als_zip(french_text(daten["faktoren"], None, "Annual Factors: January-December"),
                                "F-F_Research_Data_Factors.csv")}


class TestLesen(unittest.TestCase):
    def test_liest_nur_den_richtigen_abschnitt(self):
        daten = bs.daten_kuenstlich(bis="1930-12")
        z = zips(daten)
        b = bs.lese_zip(z["branchen"], "branchen")
        f = bs.lese_zip(z["faktoren"], "faktoren")
        self.assertEqual(b.shape, daten["branchen"].shape)
        self.assertEqual(str(b.index[0]), "1926-07")
        self.assertEqual(str(b.index[-1]), "1930-12")
        np.testing.assert_allclose(b.to_numpy(), daten["branchen"].to_numpy())
        self.assertIn("RF", f.columns)
        self.assertFalse((b.to_numpy() == 77.0).any())

    def test_fehlender_abschnitt_bricht_ab(self):
        with self.assertRaises(bs.StudienAbbruch):
            bs.lese_tabelle("nichts\n,A,B\n192607,1,2\n", bs.ABSCHNITT)

    def test_holdout_wird_abgeschnitten(self):
        daten = bs.daten_kuenstlich()
        vor = bs.vor_dem_holdout(daten["branchen"])
        self.assertEqual(str(vor.index[-1]), "2005-12")


class TestPruefen(unittest.TestCase):
    def setUp(self):
        self.roh = {n: bs.vor_dem_holdout(t) for n, t in bs.daten_kuenstlich().items()}

    def test_gute_daten(self):
        r, rf = bs.pruefen(self.roh)
        self.assertEqual(len(r), 954)                       # 1926-07 bis 2005-12
        self.assertAlmostEqual(float(rf.iloc[0]), 0.003)
        self.assertLess(abs(float(r.iloc[0, 0])), 0.5)      # Dezimalzahl, nicht Prozent

    def test_fehlender_monat(self):
        self.roh["branchen"] = self.roh["branchen"].drop(pd.Period("1950-03", freq="M"))
        with self.assertRaisesRegex(bs.StudienAbbruch, "Monate fehlen"):
            bs.pruefen(self.roh)

    def test_fehlmarke(self):
        self.roh["branchen"].iloc[100, 3] = -99.99
        with self.assertRaisesRegex(bs.StudienAbbruch, "fehlend markiert"):
            bs.pruefen(self.roh)

    def test_falsche_spaltenzahl(self):
        self.roh["branchen"] = self.roh["branchen"].iloc[:, :11]
        with self.assertRaises(bs.StudienAbbruch):
            bs.pruefen(self.roh)


class TestRegel(unittest.TestCase):
    def setUp(self):
        roh = {n: bs.vor_dem_holdout(t) for n, t in bs.daten_kuenstlich(vorteil=1.0).items()}
        self.r, self.rf = bs.pruefen(roh)

    def test_erster_monat_mit_entscheidung(self):
        g = bs.zielgewichte(self.r, "kombination")
        self.assertEqual(str(g.dropna().index[0]), "1927-07")
        self.assertTrue(g.loc[:"1927-06"].isna().all().all())

    def test_kein_blick_in_die_zukunft(self):
        """Die Entscheidung fuer Monat t aendert sich nicht, wenn Renditen ab Monat t anders sind."""
        monat = pd.Period("1975-06", freq="M")
        anders = self.r.copy()
        anders.loc[monat:] = anders.loc[monat:].to_numpy()[::-1] * 3 + 0.05
        for modus in bs.NAMEN:
            a, b = bs.zielgewichte(self.r, modus), bs.zielgewichte(anders, modus)
            pd.testing.assert_frame_equal(a.loc[:monat], b.loc[:monat])

    def test_momentum_laesst_den_juengsten_monat_aus(self):
        """Ein Sprung im Monat t-1 darf die Wahl fuer t nicht aendern, ein Sprung in t-2 schon."""
        t = pd.Period("1960-05", freq="M")
        flach = pd.DataFrame(0.0, index=self.r.index, columns=self.r.columns)
        a = flach.copy()
        a.loc[t - 1, "Utils"] = 0.5
        self.assertEqual(bs.zielgewichte(a, "momentum").loc[t, "Utils"], 0.0)       # Gleichstand: erste vier Spalten
        b = flach.copy()
        b.loc[t - 2, "Utils"] = 0.5
        self.assertEqual(bs.zielgewichte(b, "momentum").loc[t, "Utils"], 0.25)
        c = flach.copy()
        c.loc[t - 12, "Utils"] = 0.5
        self.assertEqual(bs.zielgewichte(c, "momentum").loc[t, "Utils"], 0.25)
        d = flach.copy()
        d.loc[t - 13, "Utils"] = 0.5
        self.assertEqual(bs.zielgewichte(d, "momentum").loc[t, "Utils"], 0.0)

    def test_gleichstand_nimmt_die_ersten_spalten(self):
        flach = pd.DataFrame(0.0, index=self.r.index, columns=self.r.columns)
        g = bs.zielgewichte(flach, "momentum").loc["1950-01"]
        self.assertEqual(list(g[g > 0].index), list(self.r.columns[:4]))

    def test_trendfilter(self):
        """Faellt eine Branche lange, liegt ihr Viertel im Zins, obwohl sie gewaehlt ist."""
        t = pd.Period("1960-05", freq="M")
        r = pd.DataFrame(-0.02, index=self.r.index, columns=self.r.columns)
        r.iloc[:, :4] = -0.01                                 # die ersten vier fallen am wenigsten: gewaehlt
        self.assertEqual(bs.zielgewichte(r, "momentum").loc[t].sum(), 1.0)
        self.assertEqual(bs.zielgewichte(r, "kombination").loc[t].sum(), 0.0)
        self.assertEqual(bs.zielgewichte(r, "trend").loc[t].sum(), 0.0)
        hoch = pd.DataFrame(0.01, index=self.r.index, columns=self.r.columns)
        self.assertAlmostEqual(bs.zielgewichte(hoch, "kombination").loc[t].sum(), 1.0)
        self.assertAlmostEqual(bs.zielgewichte(hoch, "trend").loc[t].sum(), 1.0)

    def test_anteile(self):
        for modus in bs.NAMEN:
            g = bs.zielgewichte(self.r, modus).dropna()
            self.assertTrue((g >= 0).all().all())
            self.assertTrue((g.sum(axis=1) <= 1 + 1e-12).all())
        k = bs.zielgewichte(self.r, "kombination").dropna()
        self.assertTrue(((k > 0).sum(axis=1) <= 4).all())
        self.assertTrue(set(np.unique(k.to_numpy())) <= {0.0, 0.25})


class TestSimulation(unittest.TestCase):
    def setUp(self):
        index = pd.period_range("1926-07", "2005-12", freq="M")
        self.r = pd.DataFrame(0.01, index=index, columns=[f"B{i}" for i in range(12)])
        self.rf = pd.Series(0.002, index=index)

    def test_halten_ohne_kosten(self):
        sim = bs.simuliere(self.r, self.rf, bs.zielgewichte(self.r, "halten"), 0.0)
        self.assertEqual(len(sim), 942)
        np.testing.assert_allclose(sim["netto"].to_numpy(), 0.01)
        np.testing.assert_allclose(sim["anteil"].to_numpy(), 1.0)

    def test_kauf_zu_beginn_kostet_danach_nichts_mehr(self):
        """Alle Branchen gleich: nach dem ersten Kauf gibt es nichts auszugleichen."""
        sim = bs.simuliere(self.r, self.rf, bs.zielgewichte(self.r, "halten"), 0.0012)
        self.assertAlmostEqual(sim["kosten"].iloc[0], 0.0012)
        np.testing.assert_allclose(sim["kosten"].iloc[1:].to_numpy(), 0.0, atol=1e-15)
        self.assertAlmostEqual(sim["netto"].iloc[0], (1 - 0.0012) * 1.01 - 1)

    def test_im_zins_gibt_es_den_zins(self):
        g = pd.DataFrame(0.0, index=self.r.index, columns=self.r.columns)
        sim = bs.simuliere(self.r, self.rf, g, 0.0012)
        np.testing.assert_allclose(sim["netto"].to_numpy(), 0.002)
        np.testing.assert_allclose(sim["kosten"].to_numpy(), 0.0)

    def test_wechsel_kostet_beide_seiten(self):
        g = pd.DataFrame(0.0, index=self.r.index, columns=self.r.columns)
        g.iloc[:, 0] = 1.0
        t = pd.Period("1950-01", freq="M")
        g.loc[t:, "B0"] = 0.0
        g.loc[t:, "B1"] = 1.0
        sim = bs.simuliere(self.r, self.rf, g, 0.001)
        self.assertAlmostEqual(sim.loc[t, "kosten"], 0.002)           # 100 % verkauft, 100 % gekauft

    def test_ausgleich_nach_kursbewegung(self):
        r = self.r.copy()
        t = pd.Period("1950-01", freq="M")
        r.loc[t, "B0"] = 0.13                                          # eine Branche laeuft davon
        sim = bs.simuliere(r, self.rf, bs.zielgewichte(self.r, "halten"), 0.001)
        brutto = (1.13 + 11 * 1.01) / 12
        drift0 = (1.13 / 12) / brutto
        handel = abs(1 / 12 - drift0) + 11 * abs(1 / 12 - (1.01 / 12) / brutto)
        self.assertAlmostEqual(sim.loc[t + 1, "kosten"], 0.001 * handel)

    def test_fehlende_vorgeschichte(self):
        with self.assertRaises(bs.StudienAbbruch):
            bs.simuliere(self.r, self.rf, bs.zielgewichte(self.r, "halten"), 0.0, von="1927-01")


class TestKennzahlen(unittest.TestCase):
    def _sim(self, netto, rf=0.0):
        index = pd.period_range("1927-07", periods=len(netto), freq="M")
        return pd.DataFrame({"netto": netto, "brutto": netto, "kosten": 0.0, "anteil": 1.0, "rf": rf}, index=index)

    def test_sharpe(self):
        x = np.array([0.02, 0.0] * 60)
        self.assertAlmostEqual(bs.sharpe(x), 0.01 / 0.01 * 12 ** 0.5)
        self.assertEqual(bs.sharpe(np.zeros(10)), 0.0)

    def test_rueckgang(self):
        self.assertAlmostEqual(bs.groesster_rueckgang(pd.Series([0.1, -0.5, 0.2])), -0.5)
        self.assertAlmostEqual(bs.groesster_rueckgang(pd.Series([-0.2, 0.1])), -0.2)   # vom Startwert 1 aus

    def test_vorteil_klar_besser(self):
        rng = np.random.default_rng(1)
        rauschen = rng.normal(0.0, 0.04, 942)
        a, b = self._sim(rauschen + 0.012), self._sim(rauschen + 0.002)
        e = bs.vorteil(a, b, 500, 12, 0)
        self.assertGreater(e["unterschied"], 0.5)
        self.assertLess(e["p"], 0.01)

    def test_vorteil_gleich_ist_nicht_belegt(self):
        rng = np.random.default_rng(2)
        a, b = self._sim(rng.normal(0.005, 0.04, 942)), self._sim(rng.normal(0.005, 0.04, 942))
        e = bs.vorteil(a, b, 500, 12, 0)
        self.assertGreater(e["p"], 0.01)

    def test_vorteil_ist_wiederholbar(self):
        rng = np.random.default_rng(3)
        a, b = self._sim(rng.normal(0.006, 0.04, 300)), self._sim(rng.normal(0.005, 0.04, 300))
        self.assertEqual(bs.vorteil(a, b, 200, 12, 0), bs.vorteil(a, b, 200, 12, 0))

    def test_zeitabschnitte_ein_abschnitt_traegt_alles(self):
        rng = np.random.default_rng(4)
        rauschen = rng.normal(0.005, 0.04, 942)
        a = self._sim(rauschen.copy())
        b = self._sim(rauschen.copy())
        a.loc["1930-01":"1939-12", "netto"] += 0.01
        t = bs.zeitabschnitte(a, b)
        self.assertEqual(t["groesster"], "1930er")
        self.assertFalse(t["erfuellt"])
        self.assertEqual(sum(z["monate"] for z in t["zeilen"]), 942)
        self.assertAlmostEqual(sum(z["summe"] for z in t["zeilen"]), t["gesamt"])

    def test_zeitabschnitte_gleichmaessig(self):
        rng = np.random.default_rng(5)
        rauschen = rng.normal(0.005, 0.04, 942)
        a, b = self._sim(rauschen + 0.004), self._sim(rauschen)
        self.assertTrue(bs.zeitabschnitte(a, b)["erfuellt"])

    def test_zeitabschnitte_ohne_vorsprung(self):
        rng = np.random.default_rng(6)
        rauschen = rng.normal(0.005, 0.04, 942)
        a, b = self._sim(rauschen - 0.004), self._sim(rauschen)
        self.assertFalse(bs.zeitabschnitte(a, b)["erfuellt"])


class TestRechnen(unittest.TestCase):
    def test_urteil_braucht_alle_drei(self):
        roh = {n: bs.vor_dem_holdout(t) for n, t in bs.daten_kuenstlich(saat=3).items()}     # kein Vorteil eingebaut
        e = bs.rechnen(*bs.pruefen(roh))
        self.assertEqual(e["fenster"], {"von": "1927-07", "bis": "2005-12", "monate": 942})
        self.assertEqual(e["urteil"]["bestanden"], all(e["bedingungen"].values()))
        self.assertFalse(e["urteil"]["bestanden"])
        self.assertEqual(set(e["kennzahlen"]), set(bs.NAMEN))

    def test_holdout_fenster(self):
        daten = bs.daten_kuenstlich(bis="2026-09")
        e = bs.rechnen_holdout(*bs.pruefen(daten, bis="2026-09"))
        self.assertEqual(e["fenster"]["von"], "2006-01")
        self.assertEqual(e["fenster"]["monate"], 249)


class TestAblauf(unittest.TestCase):
    """Der ganze Weg mit kuenstlichen Dateien in einem eigenen Ordner: Abruf, Lauf, Holdout-Tuer."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)
        self.alt = {n: getattr(bs, n) for n in ("LAUFZETTEL", "LAUFZETTEL_DEMO", "ARCHIV", "HOLDOUT_DATEI", "ERGEBNISSE")}
        bs.LAUFZETTEL = self.ordner / "laufzettel_studien.jsonl"
        bs.LAUFZETTEL_DEMO = self.ordner / "laufzettel_studien_demo.jsonl"
        bs.ARCHIV = self.ordner / "kurse_archiv"
        bs.HOLDOUT_DATEI = self.ordner / "aus" / "branchen_holdout.json"
        bs.ERGEBNISSE = self.ordner / "aus"
        self.alt_archiv = archiv.ORDNER
        archiv.ORDNER = self.ordner / "rohdaten"

    def tearDown(self):
        for n, w in self.alt.items():
            setattr(bs, n, w)
        archiv.ORDNER = self.alt_archiv
        self.tmp.cleanup()

    def _abruf(self, vorteil):
        z = zips(bs.daten_kuenstlich(saat=5, vorteil=vorteil))
        return bs.abrufen(holer=lambda adresse, kopf: z["branchen" if "Industry" in adresse else "faktoren"])

    def _lauf(self, *argumente):
        return bs.main([*argumente, "--ausgabe", str(self.ordner / "aus")])

    def test_ohne_abruf_kein_lauf(self):
        self.assertEqual(self._lauf(), 2)
        self.assertFalse(bs.LAUFZETTEL.exists())

    def test_demo_fasst_den_echten_zettel_nicht_an(self):
        self.assertEqual(self._lauf("--demo"), 0)
        self.assertFalse(bs.LAUFZETTEL.exists())
        self.assertTrue((self.ordner / "aus" / "branchen_demo.md").exists())
        self.assertIn("KÜNSTLICHE DATEN", (self.ordner / "aus" / "branchen_demo.md").read_text(encoding="utf-8"))

    def test_lauf_sieht_den_holdout_nicht(self):
        self.assertEqual(len(self._abruf(0.0)), 2)
        self.assertEqual(self._lauf(), 0)
        lauf = bs.fruehere_laeufe(bs.LAUFZETTEL)[0]
        for stand in lauf["start"]["regeln"][bs.STUDIE]["daten"].values():
            self.assertLessEqual(stand["bis"], "2005-12-31")
        zahlen = json.loads(next((self.ordner / "aus").glob("branchen_S*.json")).read_text(encoding="utf-8"))
        self.assertEqual(zahlen["fenster"]["bis"], "2005-12")
        self.assertIn("erste vollständige Lauf", zahlen["zaehlt"])

    def test_zweiter_lauf_entscheidet_nichts(self):
        self._abruf(0.0)
        self.assertEqual(self._lauf(), 0)
        self.assertEqual(self._lauf(), 0)
        berichte = sorted((self.ordner / "aus").glob("branchen_S*.json"))
        self.assertEqual(len(berichte), 2)
        texte = [json.loads(b.read_text(encoding="utf-8"))["zaehlt"] for b in berichte]
        self.assertEqual(sum("entscheidend bleibt der erste Lauf" in t for t in texte), 1)

    def test_holdout_tuer_bleibt_zu_ohne_bestandenen_lauf(self):
        self._abruf(0.0)                                                # kein Vorteil: Stufe 1 widerlegt
        self.assertEqual(self._lauf("--holdout"), 2)                    # ohne Awas Ja
        self.assertEqual(self._lauf("--holdout", "--awa-sagt-ja"), 2)   # ohne Lauf
        self.assertEqual(self._lauf(), 0)
        self.assertFalse(bs.fruehere_laeufe(bs.LAUFZETTEL)[0]["ende"]["urteil"]["bestanden"])
        self.assertEqual(self._lauf("--holdout", "--awa-sagt-ja"), 2)   # nicht bestanden
        self.assertFalse(bs.HOLDOUT_DATEI.exists())

    def test_holdout_tuer_oeffnet_genau_einmal(self):
        self._abruf(1.5)                                                # deutlicher Vorteil eingebaut
        self.assertEqual(self._lauf(), 0)
        erster = bs.fruehere_laeufe(bs.LAUFZETTEL)[0]
        if not erster["ende"]["urteil"]["bestanden"]:
            self.skipTest("künstliche Daten bestehen Stufe 1 nicht")
        self.assertEqual(self._lauf("--holdout"), 2)
        self.assertFalse(bs.HOLDOUT_DATEI.exists())
        self.assertEqual(self._lauf("--holdout", "--awa-sagt-ja"), 0)
        tresor = json.loads(bs.HOLDOUT_DATEI.read_text(encoding="utf-8"))
        self.assertEqual(tresor["erster_lauf"], erster["kennung"])
        self.assertEqual(tresor["fenster"]["von"], "2006-01")
        self.assertEqual(self._lauf("--holdout", "--awa-sagt-ja"), 2)   # zweites Mal: zu
        self.assertEqual(len(bs.fruehere_laeufe(bs.LAUFZETTEL, "holdout")), 1)

    def test_holdout_tuer_bleibt_zu_bei_neuem_abruf(self):
        self._abruf(1.5)
        self.assertEqual(self._lauf(), 0)
        if not bs.fruehere_laeufe(bs.LAUFZETTEL)[0]["ende"]["urteil"]["bestanden"]:
            self.skipTest("künstliche Daten bestehen Stufe 1 nicht")
        alt = bs.code_studie
        bs.code_studie = lambda: "anderer-code"
        try:
            self.assertEqual(self._lauf("--holdout", "--awa-sagt-ja"), 2)
        finally:
            bs.code_studie = alt
        self.assertFalse(bs.HOLDOUT_DATEI.exists())


if __name__ == "__main__":
    unittest.main()
