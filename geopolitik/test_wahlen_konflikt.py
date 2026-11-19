"""
Tests fuer geopolitik/wahlen.py (55) und geopolitik/konflikt.py (56).
GDELT wird mit einer kleinen KUENSTLICHEN Datei im echten Format getestet.
Start aus dem Ordner trading_ki:  python -m unittest geopolitik.test_wahlen_konflikt -v
"""
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

import validierung as v
from geopolitik import konflikt as k
from geopolitik import szenarien as sz
from geopolitik import wahlen as w

BEISPIEL = Path(__file__).parent / "beispieldaten"
T = pd.Timestamp


class TestWahlen(unittest.TestCase):                               # 55
    def setUp(self):
        self.u = w.lade_umfragen(BEISPIEL / "umfragen.csv")

    def test_schnitt_nur_mit_bekannten_umfragen(self):
        s = w.umfrage_schnitt(self.u, "2025-08-10").set_index("kandidat")
        self.assertAlmostEqual(s.loc["Partei Blau", "anteil"], 0.34)            # nur Institut A
        s2 = w.umfrage_schnitt(self.u, "2025-09-05").set_index("kandidat")
        # Institut A zaehlt nur noch mit der neuesten Umfrage (05.09.), Institut B mit Abschlag (16 Tage alt)
        gew_a = np.sqrt(1.1)
        gew_b = 0.5 ** (16 / 14) * np.sqrt(2.0)
        erwartet = (0.31 * gew_a + 0.32 * gew_b) / (gew_a + gew_b)
        self.assertAlmostEqual(s2.loc["Partei Blau", "anteil"], erwartet)
        self.assertEqual(s2.loc["Partei Blau", "umfragen"], 2)

    def test_wahrscheinlichkeiten(self):
        s = w.umfrage_schnitt(self.u, "2025-09-06")
        p = w.sieg_wahrscheinlichkeit(s, schwelle=0.05).set_index("kandidat")
        self.assertAlmostEqual(p["sieg"].sum(), 1.0)
        self.assertGreater(p.loc["Partei Rot", "sieg"], 0.3)                    # knapp: keiner sicher
        self.assertGreater(p.loc["Partei Blau", "sieg"], 0.3)
        self.assertLess(p.loc["Partei Gruen", "sieg"], 0.01)
        self.assertTrue(0.2 < p.loc["Partei Gelb", "ueber_schwelle"] < 0.9)    # 5-%-Huerde wackelt

    def test_mehr_fehler_mehr_unsicherheit(self):
        s = w.umfrage_schnitt(self.u, "2025-08-10")                          # Blau +4 vor Rot
        klein = w.sieg_wahrscheinlichkeit(s, fehler=0.01).set_index("kandidat")["sieg"]
        gross = w.sieg_wahrscheinlichkeit(s, fehler=0.05).set_index("kandidat")["sieg"]
        self.assertGreater(klein["Partei Blau"], gross["Partei Blau"])

    def test_fehler_aus_historie(self):
        h = pd.DataFrame({"umfrage_schnitt": [0.30, 0.25, 0.40, 0.10], "ergebnis": [0.33, 0.24, 0.37, 0.11]})
        self.assertAlmostEqual(w.fehler_aus_historie(h), np.sqrt((0.03**2 + 0.01**2 + 0.03**2 + 0.01**2) / 4))

    def test_verlauf_und_analyse(self):
        tage = pd.date_range("2025-07-30", "2025-09-06")
        vl = w.verlauf(self.u, tage)
        self.assertTrue(vl.loc["2025-07-31"].isna().all())                   # vor der ersten Umfrage
        self.assertGreater(vl.loc["2025-08-02", "Partei Blau"], vl.loc["2025-09-06", "Partei Blau"])
        p = w.sieg_wahrscheinlichkeit(w.umfrage_schnitt(self.u, "2025-09-06"))
        a = w.wahl_analyse("wahl_x", "Wer gewinnt?", "2025-09-28", "2025-09-06", p,
                           {"Partei Blau": {"SPY": 1.0}, "Partei Rot": {"SPY": -1.0}})
        self.assertEqual(sz.pruefe(a)["fehler"], [])
        self.assertAlmostEqual(sum(s.wahrscheinlichkeit for s in a.szenarien), 1.0)
        b = sz.lade_beobachtungen(pd.DataFrame({"datum": ["2025-09-29"], "indikator": ["wahlsieger_wahl_x"],
                                                "wert": ["Partei Rot"]}))
        st = sz.szenario_status(a, b, "2025-09-29")
        self.assertEqual(st["Partei Rot gewinnt"], "eingetreten")


def gdelt_zeile(i, hinzugefuegt, quad, wurzel, artikel, goldstein, ton, a1="IRN", a2="ISR", ort="IR",
                ereignis_datum=None, ist_wurzel="1"):
    z = [""] * 61
    z[0], z[1] = str(i), ereignis_datum or hinzugefuegt[:8]
    z[7], z[17], z[25] = a1, a2, ist_wurzel
    z[26], z[27], z[28] = wurzel + "0", wurzel + "0", wurzel
    z[29], z[30], z[31], z[32], z[33], z[34] = str(quad), str(goldstein), str(artikel), "1", str(artikel), str(ton)
    z[53], z[59], z[60] = ort, hinzugefuegt, f"https://example.org/{i}"
    return "\t".join(z)


class TestKonflikt(unittest.TestCase):                             # 56
    def test_gdelt_datei_lesen_und_tageswerte(self):
        zeilen = [gdelt_zeile(1, "20250610120000", 4, "19", 10, -10, -8),
                  gdelt_zeile(2, "20250610130000", 1, "04", 30, 1, 2),
                  gdelt_zeile(3, "20250610140000", 3, "13", 10, -4, -5, a1="USA", a2="CHN", ort="CH"),
                  gdelt_zeile(4, "20250610150000", 4, "18", 99, -9, -9, ereignis_datum="20240101"),   # altes Ereignis
                  gdelt_zeile(5, "20250611010000", 3, "11", 5, -2, -3, ist_wurzel="0")]
        d = Path(tempfile.mkdtemp())
        (d / "test.export.CSV").write_text("\n".join(zeilen) + "\n", encoding="utf-8")
        e = k.lade_gdelt_export(d / "test.export.CSV")
        self.assertEqual(len(e), 5)
        self.assertEqual(e.loc[1, "code"], "040")                           # fuehrende Null bleibt
        t = k.tageswerte(e)
        self.assertEqual(list(t.index), [T("2025-06-10")])               # 11.06. nur Nebensatz-Ereignis
        tag = t.loc["2025-06-10"]
        self.assertEqual(tag["meldungen"], 50)                               # altes Ereignis raus
        self.assertAlmostEqual(tag["anteil_material"], 10 / 50)
        self.assertAlmostEqual(tag["anteil_gewalt"], 10 / 50)
        self.assertAlmostEqual(tag["goldstein"], (-100 + 30 - 40) / 50)
        self.assertEqual(len(k.tageswerte(e, nur_wurzel=False)), 2)
        nur_usa = k.tageswerte(e, akteure=["USA"])
        self.assertEqual(nur_usa.loc["2025-06-10", "meldungen"], 10)

    def test_falsches_format(self):
        d = Path(tempfile.mkdtemp())
        (d / "x.csv").write_text("a\tb\tc\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            k.lade_gdelt_export(d / "x.csv")

    def test_index_findet_krisen_trotz_wachsender_menge(self):
        tage = k.demo_tageswerte()
        idx = k.konflikt_index(tage)["index"]
        self.assertGreater(idx.loc["2020-06-10":"2020-06-25"].mean(), 2.0)
        self.assertGreater(idx.loc["2022-03-01":"2022-03-20"].mean(), 2.0)
        ruhig = idx.loc["2021-01-01":"2021-12-31"]
        self.assertLess(ruhig.abs().mean(), 1.0)
        check = k.medien_check(tage, idx)
        self.assertEqual(check["warnung"], "")
        self.assertLess(abs(check["mittel_index"]), abs(check["mittel_naiv"]))     # naiver Index driftet

    def test_kein_blick_in_die_zukunft(self):
        tage = k.demo_tageswerte()
        voll = k.konflikt_index(tage)["index"]
        for stichtag in ["2020-06-15", "2021-09-01", "2022-03-01"]:
            kurz = k.konflikt_index(tage.loc[:stichtag])["index"]
            self.assertAlmostEqual(voll[stichtag], kurz[stichtag])

    def test_handelstage_und_strategie(self):
        tage = k.demo_tageswerte()
        idx = k.konflikt_index(tage)["index"]
        handelstage = pd.bdate_range("2019-01-01", "2023-01-31")
        s = k.index_auf_handelstage(idx, handelstage)
        # Ein UTC-Tag zaehlt erst am naechsten Handelstag. Am Montag gilt also der Wert vom Sonntag,
        # am Dienstag der vom Montag. Nie der Wert vom selben Tag.
        self.assertAlmostEqual(s[T("2020-06-08")], idx[T("2020-06-07")])
        self.assertAlmostEqual(s[T("2020-06-09")], idx[T("2020-06-08")])
        rng = np.random.default_rng(0)
        kurs = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(handelstage))))
        daten = {"GLD": pd.DataFrame({"Open": kurs, "High": kurs, "Low": kurs, "Close": kurs,
                                      "Volume": 1e6}, index=handelstage)}
        strategie = k.baue_gold_strategie(s)
        gewichte = strategie(daten, {"schwelle": 1.0})
        self.assertTrue(gewichte["GLD"].isin([0.0, 1.0]).all())
        self.assertGreater(gewichte.loc["2020-06-10":"2020-06-30", "GLD"].mean(), 0.5)
        self.assertEqual(v.pruefe_lookahead(strategie, daten, {"schwelle": 1.0}), [])


if __name__ == "__main__":
    unittest.main()
