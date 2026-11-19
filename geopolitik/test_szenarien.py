"""
Tests fuer geopolitik/szenarien.py (Idee 60).
Start aus dem Ordner trading_ki:  python -m unittest geopolitik.test_szenarien -v
"""
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from geopolitik import szenarien as sz


def beispiel(id="zoll_2025") -> sz.Analyse:
    """Erfundenes Beispiel: Wie geht der Zollstreit bis Jahresende weiter?"""
    return sz.Analyse(
        id=id, frage="Zollstreit US-CN bis 31.12.2025?", erstellt="2025-06-01", frist="2025-12-31",
        szenarien=[
            sz.Szenario("eskalation", 0.3, [sz.Bedingung("zoll_us_cn", ">=", 100, "2025-12-31")],
                        {"GLD": 5.0, "SPY": -8.0}),
            sz.Szenario("einigung", 0.4, [sz.Bedingung("abkommen", "==", "unterzeichnet", "2025-12-31")],
                        {"GLD": -2.0, "SPY": 6.0}),
            sz.Szenario("hängepartie", 0.3, [], {"GLD": 1.0, "SPY": 0.0}, rest=True),
        ],
        hinweise=[sz.Hinweis("gespraeche", "==", "abgebrochen", {"eskalation": 3.0, "einigung": 0.3},
                             "Gespraeche abgebrochen")])


def beob(*zeilen) -> pd.DataFrame:
    return sz.lade_beobachtungen(pd.DataFrame(zeilen, columns=["datum", "indikator", "wert"]))


class TestPruefen(unittest.TestCase):
    def test_gute_analyse(self):
        self.assertEqual(sz.pruefe(beispiel())["fehler"], [])

    def test_fehler_werden_gefunden(self):
        a = beispiel()
        a.szenarien[0].wahrscheinlichkeit = 0.5                       # Summe 1.2
        a.szenarien[1].bedingungen = []                               # nicht ueberpruefbar
        a.szenarien[0].bedingungen[0].frist = "2026-06-30"            # nach Frist der Analyse
        f = " | ".join(sz.pruefe(a)["fehler"])
        self.assertIn("ergeben 1.200", f)
        self.assertIn("keine Bedingung", f)
        self.assertIn("nach der Frist", f)

    def test_warnung_ohne_rest(self):
        a = beispiel()
        a.szenarien = a.szenarien[:2]
        a.szenarien[0].wahrscheinlichkeit, a.szenarien[1].wahrscheinlichkeit = 0.4, 0.6
        self.assertTrue(sz.pruefe(a)["warnungen"])


class TestAuswerten(unittest.TestCase):
    def test_status_und_zeit(self):
        a = beispiel()
        b = beob(("2025-09-01", "zoll_us_cn", "125"))
        self.assertEqual(sz.szenario_status(a, b, "2025-08-31")["eskalation"], "offen")   # noch nicht passiert
        st = sz.szenario_status(a, b, "2025-09-01")
        self.assertEqual(st["eskalation"], "eingetreten")
        self.assertEqual(st["hängepartie"], "ausgeschlossen")
        p = sz.aktuelle_wahrscheinlichkeiten(a, b, "2025-09-01").set_index("szenario")["jetzt"]
        self.assertAlmostEqual(p["eskalation"], 1.0)

    def test_rest_tritt_nach_frist_ein(self):
        st = sz.szenario_status(beispiel(), beob(("2025-07-01", "zoll_us_cn", "60")), "2026-01-01")
        self.assertEqual(st.to_dict(), {"eskalation": "ausgeschlossen", "einigung": "ausgeschlossen",
                                        "hängepartie": "eingetreten"})

    def test_hinweis_verschiebt_gewichte(self):
        b = beob(("2025-07-10", "gespraeche", "abgebrochen"))
        p = sz.aktuelle_wahrscheinlichkeiten(beispiel(), b, "2025-07-10").set_index("szenario")
        roh = {"eskalation": 0.3 * 3, "einigung": 0.4 * 0.3, "hängepartie": 0.3}
        summe = sum(roh.values())
        self.assertAlmostEqual(p.loc["eskalation", "jetzt"], roh["eskalation"] / summe)
        self.assertIn("x3", p.loc["eskalation", "hinweise"])
        vorher = sz.aktuelle_wahrscheinlichkeiten(beispiel(), b, "2025-07-09").set_index("szenario")
        self.assertAlmostEqual(vorher.loc["eskalation", "jetzt"], 0.3)        # Hinweis noch nicht bekannt

    def test_erwartete_wirkung(self):
        w = sz.erwartete_wirkung(beispiel()).set_index("wert")
        self.assertAlmostEqual(w.loc["GLD", "erwartet"], 0.3 * 5 + 0.4 * -2 + 0.3 * 1)
        self.assertEqual(w.loc["SPY", "schlechtester_fall"], -8.0)


class TestBuch(unittest.TestCase):
    def setUp(self):
        self.pfad = Path(tempfile.mkdtemp()) / "buch.json"

    def test_speichern_versiegelt(self):
        buch = sz.SzenarioBuch(self.pfad)
        buch.speichern(beispiel())
        with self.assertRaises(ValueError):
            buch.speichern(beispiel())                                       # gleiche id nicht ueberschreiben
        self.assertEqual(sz.SzenarioBuch(self.pfad).pruefe_unveraendert(), [])
        # Jemand rechnet nachtraeglich schoen:
        d = json.loads(self.pfad.read_text(encoding="utf-8"))
        d["analysen"]["zoll_2025"]["analyse"]["szenarien"][0]["wahrscheinlichkeit"] = 0.9
        self.pfad.write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual(sz.SzenarioBuch(self.pfad).pruefe_unveraendert(), ["zoll_2025"])

    def test_fehlerhafte_analyse_wird_nicht_gespeichert(self):
        a = beispiel()
        a.szenarien[0].wahrscheinlichkeit = 0.9
        with self.assertRaises(ValueError):
            sz.SzenarioBuch(self.pfad).speichern(a)

    def test_aufloesen_und_kalibrierung(self):
        buch = sz.SzenarioBuch(self.pfad)
        buch.speichern(beispiel("a1"))
        buch.speichern(beispiel("a2"))
        erledigt = buch.automatisch_aufloesen(beob(("2025-10-01", "abkommen", "Unterzeichnet")), "2025-10-02")
        self.assertEqual(sorted(erledigt), ["a1", "a2"])                   # Text ohne Gross/klein vergleichen
        k = sz.SzenarioBuch(self.pfad).kalibrierung()
        brier = 0.3 ** 2 + 0.6 ** 2 + 0.3 ** 2
        naiv = 2 * (1 / 3) ** 2 + (2 / 3) ** 2
        self.assertEqual(k["anzahl"], 2)
        self.assertAlmostEqual(k["brier"], brier)
        self.assertAlmostEqual(k["skill"], 1 - brier / naiv)
        with self.assertRaises(ValueError):
            buch.aufloesen("a1", "eskalation", "2025-11-01")               # nur einmal aufloesbar


if __name__ == "__main__":
    unittest.main()
