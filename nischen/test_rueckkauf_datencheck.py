"""Tests fuer nischen/rueckkauf_datencheck.py. Nur kuenstliche Daten, ohne Netz, nichts im Projektordner."""
import tempfile
import unittest
from pathlib import Path

from nischen import rueckkauf_datencheck as rc

LISTE = """Form Type   Company Name                 CIK      Date Filed  File Name
---------------------------------------------------------------------------
SC TO-C          ANDERE FORM INC              11       2020-01-02  edgar/data/11/a.txt
SC TO-I          ALPHA HOLDINGS INC           12       2020-01-03  edgar/data/12/b.txt
SC TO-I/A        ALPHA HOLDINGS INC           12       2020-01-20  edgar/data/12/c.txt
SC TO-I          BETA FUND, INC.              13       2020-02-04  edgar/data/13/d.txt
SC TO-T          FREMDES ANGEBOT CORP         14       2020-02-05  edgar/data/14/e.txt
"""


class TestListe(unittest.TestCase):
    def test_nur_die_form_ohne_nachtraege(self):
        m = rc.meldungen_aus_liste(LISTE)
        self.assertEqual([x["datei"] for x in m], ["edgar/data/12/b.txt", "edgar/data/13/d.txt"])
        self.assertEqual(m[0], {"firma": "ALPHA HOLDINGS INC", "cik": "12", "tag": "2020-01-03",
                                "datei": "edgar/data/12/b.txt"})
        self.assertEqual(m[1]["firma"], "BETA FUND, INC.")

    def test_kein_quartal_nach_2022(self):
        self.assertEqual((rc.QUARTALE[0], rc.QUARTALE[-1], len(rc.QUARTALE)), ((2016, 1), (2022, 4), 28))
        adressen = []

        class Merker(rc.DemoSec):
            def hole(self, url, unveraenderlich=False):
                adressen.append(url)
                return super().hole(url, unveraenderlich)
        alle, verlauf = rc.alle_meldungen(Merker(), melden=lambda z: None)
        self.assertEqual((len(alle), len(verlauf), len(adressen)), (28 * 40, 28, 28))
        self.assertTrue(all("/2023/" not in a and "/2024/" not in a for a in adressen))
        self.assertEqual(max(m["tag"] for m in alle)[:4], "2022")
        self.assertEqual([m["tag"] for m in alle], sorted(m["tag"] for m in alle))

    def test_kaputtes_quartal_wird_gemeldet_statt_verschwiegen(self):
        class Luecke(rc.DemoSec):
            def hole(self, url, unveraenderlich=False):
                if "/2019/QTR2/" in url:
                    raise RuntimeError("SEC nicht erreichbar")
                return super().hole(url, unveraenderlich)
        alle, verlauf = rc.alle_meldungen(Luecke(), melden=lambda z: None)
        self.assertEqual(len(alle), 27 * 40)
        schlecht = [v for v in verlauf if v["hinweis"]]
        self.assertEqual(schlecht, [{"quartal": "2019q2", "anzahl": 0, "hinweis": "SEC nicht erreichbar"}])
        self.assertIn("2019q2 (SEC nicht erreichbar)", rc.bericht_text(alle, [], verlauf, False))


class TestStichprobe(unittest.TestCase):
    def test_fest_und_in_reihenfolge(self):
        m = [{"tag": f"2020-01-{i % 28 + 1:02d}", "datei": str(i)} for i in range(1000)]
        a, b = rc.stichprobe(m), rc.stichprobe(m)
        self.assertEqual(a, b)
        self.assertEqual(len(a), rc.STICHPROBE)
        self.assertEqual(len({x["datei"] for x in a}), rc.STICHPROBE)
        self.assertEqual([int(x["datei"]) for x in a], sorted(int(x["datei"]) for x in a))
        self.assertEqual(rc.stichprobe(m[:20]), m[:20])               # weniger als die Stichprobe: alle


class TestText(unittest.TestCase):
    def test_erkennung(self):
        vorrang = "Odd lots: holders of fewer than 100 shares will be accepted first, before any proration."
        self.assertEqual(rc.text_pruefen(vorrang), {"kleinstmenge": True, "vorrang": True, "fonds": False})
        self.assertEqual(rc.text_pruefen("Proration will not apply to odd-lot holders."),
                         {"kleinstmenge": True, "vorrang": True, "fonds": False})
        self.assertEqual(rc.text_pruefen("There is no odd lot. The Fund is a closed-end fund."),
                         {"kleinstmenge": True, "vorrang": False, "fonds": True})
        self.assertEqual(rc.text_pruefen("Offer to purchase for cash."),
                         {"kleinstmenge": False, "vorrang": False, "fonds": False})

    def test_abruffehler_wird_gezaehlt(self):
        class Kaputt:
            def hole(self, url, unveraenderlich=False):
                raise RuntimeError("abgelehnt (403)\nzweite Zeile")
        m = {"firma": "A", "cik": "1", "tag": "2020-01-03", "datei": "edgar/data/1/a.txt"}
        e = rc.meldung_pruefen(Kaputt(), m)
        self.assertEqual((e["fehler"], e["vorrang"]), ("abgelehnt (403)", False))
        gut = rc.meldung_pruefen(rc.DemoSec(), dict(m, datei="edgar/data/15/a.txt"))      # 15: Vorrang und Fonds
        self.assertEqual((gut["fehler"], gut["vorrang"], gut["fonds"]), ("", True, True))
        s = rc.zusammenfassung([m, m], [e, gut])
        self.assertEqual((s["geprueft"], s["lesbar"], s["fehler"], s["erster_fehler"]), (2, 1, 1, "abgelehnt (403)"))
        self.assertEqual((s["vorrang"], s["vorrang_fonds"], s["vorrang_firmen"]), (1, 1, 0))

    def test_hochrechnung(self):
        m = [{"tag": f"{2016 + i % 7}-03-01", "datei": str(i)} for i in range(700)]       # 100 pro Jahr
        g = [dict(x, kleinstmenge=i < 30, vorrang=i < 20, fonds=i < 10, fehler="") for i, x in enumerate(m[:100])]
        s = rc.zusammenfassung(m, g)
        self.assertEqual((s["kleinstmenge"], s["vorrang"], s["vorrang_firmen"]), (30, 20, 10))
        self.assertAlmostEqual(s["hochgerechnet_je_jahr"], 10.0)                          # 10 % von 100 pro Jahr
        self.assertEqual(rc.zusammenfassung([], [])["hochgerechnet_je_jahr"], 0.0)


class TestAblauf(unittest.TestCase):
    def test_demo_schreibt_nur_den_demo_bericht(self):
        with tempfile.TemporaryDirectory() as ordner:
            self.assertEqual(rc.main(["--demo", "--ausgabe", ordner]), 0)
            self.assertEqual([p.name for p in Path(ordner).iterdir()], ["rueckkauf_datencheck_demo.md"])
            text = (Path(ordner) / "rueckkauf_datencheck_demo.md").read_text(encoding="utf-8")
            self.assertIn("KÜNSTLICHE DATEN", text)
            self.assertIn("Rückkaufangebote insgesamt: 1120", text)
            self.assertIn("Keine Renditen, keine Kurse", text)


if __name__ == "__main__":
    unittest.main()
