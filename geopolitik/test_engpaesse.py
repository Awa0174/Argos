"""
Tests fuer geopolitik/engpaesse.py (Idee 58). Mit KUENSTLICHEN Durchfahrtszahlen.
Start aus dem Ordner trading_ki:  python -m unittest geopolitik.test_engpaesse -v
"""
import unittest

import numpy as np
import pandas as pd

from geopolitik import engpaesse as e
from geopolitik.grundlagen import Ereignis

T = pd.Timestamp


def kuenstliche_transits(einbruch_ab="2024-01-01", rueckgang=0.5, seed=1):
    """Suezkanal ~70 Schiffe/Tag mit Wochenrhythmus und Rauschen; ab 'einbruch_ab' faellt er um
    'rueckgang'. Panamakanal bleibt ruhig."""
    rng = np.random.default_rng(seed)
    tage = pd.date_range("2023-01-01", "2024-03-31", freq="D")
    woche = 1 + 0.08 * np.sin(2 * np.pi * np.asarray(tage.dayofweek) / 7)
    suez = 70 * woche + rng.normal(0, 4, len(tage))
    suez[tage >= T(einbruch_ab)] *= (1 - rueckgang)
    panama = 35 * woche + rng.normal(0, 3, len(tage))
    return pd.DataFrame({"date": list(tage) * 2, "portname": ["Suez Canal"] * len(tage) + ["Panama Canal"] * len(tage),
                         "n_total": np.r_[suez, panama].round(), "n_tanker": np.r_[suez, panama].round() // 4})


class TestTransits(unittest.TestCase):
    def setUp(self):
        self.t = e.lade_transits(kuenstliche_transits(),
                                 namen={"Suez Canal": "Suezkanal", "Panama Canal": "Panamakanal"})
        self.a = e.transit_anomalien(self.t)

    def test_portwatch_spalten_erkannt(self):
        self.assertEqual(set(self.t.columns), {"datum", "engpass", "durchfahrten", "tanker"})
        self.assertEqual(set(self.t["engpass"]), {"Suezkanal", "Panamakanal"})

    def test_einbruch_wird_erkannt(self):
        suez = self.a[self.a["engpass"] == "Suezkanal"].set_index("datum")
        self.assertFalse(suez.loc[:"2023-12-31", "stoerung"].any())              # vorher kein Fehlalarm
        erste = suez.index[suez["stoerung"]].min()
        self.assertLessEqual(erste, T("2024-01-10"))                              # nach wenigen Tagen erkannt
        self.assertGreaterEqual(erste, T("2024-01-03"))                           # nicht vor dem Einbruch
        self.assertAlmostEqual(suez.loc["2024-01-20", "abweichung"], -0.5, delta=0.08)

    def test_ruhiger_kanal_ohne_alarm(self):
        panama = self.a[self.a["engpass"] == "Panamakanal"]
        self.assertFalse(panama["stoerung"].any())

    def test_kein_blick_in_die_zukunft(self):
        # Mit Daten nur bis 05.01. muss fuer den 05.01. dasselbe herauskommen wie mit allen Daten
        kurz = e.transit_anomalien(self.t[self.t["datum"] <= T("2024-01-05")])
        a = self.a.set_index(["engpass", "datum"]).loc[("Suezkanal", T("2024-01-05"))]
        b = kurz.set_index(["engpass", "datum"]).loc[("Suezkanal", T("2024-01-05"))]
        self.assertAlmostEqual(a["z"], b["z"])
        self.assertEqual(a["stoerung"], b["stoerung"])

    def test_reihe_mit_verzoegerung(self):
        tage = pd.bdate_range("2024-01-01", "2024-02-15")
        s = e.stoerungs_reihe(self.a, tage, "Suezkanal", verzoegerung_tage=7)
        erste_stoerung = self.a[(self.a["engpass"] == "Suezkanal") & self.a["stoerung"]]["datum"].min()
        erster_handelstag = s.index[s == 1.0].min()
        self.assertGreaterEqual(erster_handelstag, erste_stoerung + pd.Timedelta(days=8))

    def test_lage_und_rohstoffe(self):
        lage = e.engpass_lage(self.a, am="2024-02-01").set_index("engpass")
        self.assertTrue(lage.loc["Suezkanal", "stoerung"])
        self.assertAlmostEqual(lage.loc["Suezkanal", "oel_fehlt_mio_barrel_tag"], 4.5, delta=1.0)
        self.assertEqual(lage.loc["Suezkanal", "umweg"], "Kap der Guten Hoffnung")
        r = e.betroffene_rohstoffe(lage.reset_index()).set_index("name")
        self.assertAlmostEqual(r.loc["Rohoel", "betroffenheit"], 0.5 * 9 / e.WELT_OELVERBRAUCH, delta=0.01)


class TestMeldungen(unittest.TestCase):
    def test_stichwoerter(self):
        self.assertEqual(e.engpass_erkennen("Houthi attack on tanker in the Red Sea"), ["Bab el-Mandeb"])
        self.assertEqual(e.engpass_erkennen("Iran droht mit Schließung der Straße von Hormus"), ["Hormus"])
        self.assertEqual(e.engpass_erkennen("Ruhiger Tag an der Börse"), [])

    def test_meldungen_je_engpass(self):
        ev = [Ereignis("1", "2024-01-12 10:00", "konflikt", "Angriffe im Roten Meer, Umleitung über Suez fraglich",
                       staerke=0.8)]
        m = e.meldungen_je_engpass(ev)
        self.assertEqual(sorted(m["engpass"]), ["Bab el-Mandeb", "Suezkanal"])

    def test_referenztabelle(self):
        r = e.lade_engpaesse()
        self.assertIn("Hormus", set(r["engpass"]))
        netz = e.als_verknuepfungen(r)
        self.assertAlmostEqual(netz.betroffen("engpass", "Hormus").set_index("name").loc["LNG", "betroffenheit"], 0.2)


if __name__ == "__main__":
    unittest.main()
