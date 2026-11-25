"""Tests fuer referenz/trend_studie.py. Nur kuenstliche Daten, nichts im Projektordner wird angefasst."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from echtdaten import archiv  # noqa: E402
from referenz import branchen_studie as bs  # noqa: E402
from referenz import trend_studie as ts  # noqa: E402
from referenz.test_branchen_studie import zips  # noqa: E402


class TestDaten(unittest.TestCase):
    def test_fenster_endet_fest(self):
        spaeter = bs.daten_kuenstlich(saat=2, bis="2027-03")
        geschnitten = {n: ts.bis_fensterende(t) for n, t in spaeter.items()}
        r, rf = ts.pruefen(geschnitten)
        self.assertEqual((str(r.index[0]), str(r.index[-1]), len(rf)), ("1926-07", "2026-09", 1203))

    def test_zu_kurzer_abruf_bricht_ab(self):
        with self.assertRaises(ts.StudienAbbruch):
            ts.pruefen(bs.daten_kuenstlich(saat=2, bis="2026-08"))

    def test_fehlmarke_im_fenster_bricht_ab(self):
        d = ts.daten_kuenstlich()
        d["branchen"].iloc[-5, 2] = -99.99
        with self.assertRaises(ts.StudienAbbruch):
            ts.pruefen(d)


class TestRechnen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r, cls.rf = ts.pruefen(ts.daten_kuenstlich(vorteil=1.2))
        cls.e = ts.rechnen(cls.r, cls.rf)

    def test_fenster(self):
        self.assertEqual(self.e["fenster"], {"von": "2006-01", "bis": "2026-09", "monate": 249})
        self.assertEqual(sum(z["monate"] for z in self.e["abschnitte"]), 249)

    def test_regel_ist_die_zeile_nur_trendfilter(self):
        """Dieselben Monatsrenditen wie 'trend' in der Branchen-Studie, wenn man dort dasselbe Fenster rechnet."""
        dort = bs.simuliere(self.r, self.rf, bs.zielgewichte(self.r, "trend"), bs.KOSTEN_JE_SEITE, "2006-01", "2026-09")
        kurve = (1.0 + dort["netto"]).cumprod()
        pd.testing.assert_series_equal(self.e["kurven"]["trend"], kurve)
        self.assertAlmostEqual(self.e["kennzahlen"]["trend"]["sharpe"], bs.kennzahlen(dort)["sharpe"])

    def test_verduenntes_halten(self):
        a = self.e["anteil_verduennt"]
        self.assertAlmostEqual(a, self.e["kennzahlen"]["trend"]["anteil"])
        self.assertTrue(0.0 < a < 1.0)
        self.assertAlmostEqual(self.e["kennzahlen"]["verduennt"]["anteil"], a)
        g = ts.verduenntes_halten(self.r, a).loc["2006-01":]
        self.assertTrue(np.allclose(g, a / 12))
        # weniger investiert heisst: kleinere Schwankung und kleinerer Rueckgang als volles Halten
        k = self.e["kennzahlen"]
        self.assertLess(k["verduennt"]["schwankung_jahr"], k["halten"]["schwankung_jahr"])
        self.assertGreater(k["verduennt"]["rueckgang"], k["halten"]["rueckgang"])

    def test_bedingungen(self):
        h, b, k = self.e["haupt"], self.e["bedingungen"], self.e["kennzahlen"]
        self.assertEqual(b["1_unterschied_belegt"], h["unterschied"] > 0 and h["p"] < 0.05)
        self.assertEqual(b["2_doppelte_kosten"], self.e["doppelte_kosten"] > 0)
        self.assertEqual(b["3_rueckgang_kleiner_als_verduennt"], k["trend"]["rueckgang"] > k["verduennt"]["rueckgang"])

    def test_bedingung_drei_vergleicht_mit_verduennt_nicht_mit_halten(self):
        """Ein Filter, der nie etwas haelt, hat keinen Rueckgang. Einer, der immer alles haelt, ist gleich Halten."""
        steigend = pd.DataFrame(0.01, index=self.r.index, columns=self.r.columns)
        e = ts.rechnen(steigend, self.rf * 0)
        self.assertAlmostEqual(e["anteil_verduennt"], 1.0)
        self.assertFalse(e["bedingungen"]["3_rueckgang_kleiner_als_verduennt"])     # gleich ist nicht kleiner
        self.assertEqual(e["urteil"]["art"], "nicht_bestaetigt")                    # Unterschied genau null

    def test_drei_urteile(self):
        gut = {"1": True, "2": True, "3": True}
        self.assertEqual(ts.urteil(0.2, gut)["art"], "bestaetigt")
        for name in gut:
            self.assertEqual(ts.urteil(0.2, {**gut, name: False})["art"], "offen")
        for wert in (0.0, -0.1, float("nan")):
            self.assertEqual(ts.urteil(wert, {**gut, "1": False})["art"], "nicht_bestaetigt")


class TestAblauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)
        self.alt = {n: getattr(ts, n) for n in ("LAUFZETTEL", "LAUFZETTEL_DEMO", "ARCHIV", "ERGEBNISSE")}
        ts.LAUFZETTEL = self.ordner / "laufzettel_studien.jsonl"
        ts.LAUFZETTEL_DEMO = self.ordner / "laufzettel_studien_demo.jsonl"
        ts.ARCHIV = self.ordner / "kurse_archiv"
        ts.ERGEBNISSE = self.ordner / "aus"
        self.alt_archiv = archiv.ORDNER
        archiv.ORDNER = self.ordner / "rohdaten"
        self.namen = dict(bs.NAMEN)

    def tearDown(self):
        for n, w in self.alt.items():
            setattr(ts, n, w)
        archiv.ORDNER = self.alt_archiv
        self.tmp.cleanup()

    def _abruf(self, bis="2026-11"):
        z = zips(bs.daten_kuenstlich(saat=5, bis=bis))
        return bs.abrufen(holer=lambda adresse, kopf: z["branchen" if "Industry" in adresse else "faktoren"])

    def test_ohne_abruf_kein_lauf(self):
        self.assertEqual(ts.main([]), 2)
        self.assertFalse(ts.LAUFZETTEL.exists())

    def test_demo_fasst_den_echten_zettel_nicht_an(self):
        self.assertEqual(ts.main(["--demo"]), 0)
        self.assertFalse(ts.LAUFZETTEL.exists())
        self.assertIn("KÜNSTLICHE DATEN", (self.ordner / "aus" / "trend_demo.md").read_text(encoding="utf-8"))
        self.assertEqual(bs.NAMEN, self.namen)

    def test_lauf_und_zweiter_lauf(self):
        self._abruf()                                                           # Abruf reicht ueber das Fenster hinaus
        self.assertEqual(ts.main([]), 0)
        self.assertEqual(ts.main([]), 0)
        laeufe = ts.fruehere_laeufe(ts.LAUFZETTEL)
        self.assertEqual(len(laeufe), 2)
        for stand in laeufe[0]["start"]["regeln"][ts.STUDIE]["daten"].values():
            self.assertLessEqual(stand["bis"], "2026-09-30")
        berichte = sorted((self.ordner / "aus").glob("trend_S*.json"))
        zahlen = [json.loads(b.read_text(encoding="utf-8")) for b in berichte]
        self.assertEqual(zahlen[0]["fenster"], {"von": "2006-01", "bis": "2026-09", "monate": 249})
        self.assertEqual(sum("entscheidend bleibt der erste Lauf" in z["zaehlt"] for z in zahlen), 1)
        self.assertEqual(bs.fruehere_laeufe(ts.LAUFZETTEL), [])                 # zaehlt nicht als Lauf der Kombination
        self.assertFalse((self.ordner / "aus" / "branchen_holdout.json").exists())


if __name__ == "__main__":
    unittest.main()
