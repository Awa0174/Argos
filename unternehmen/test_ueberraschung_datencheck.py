"""Tests fuer den Datencheck der Gewinnueberraschungen. Alles kuenstlich, in Ordnern auf Zeit, ohne Netz."""
import datetime as dt
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

import pandas as pd

from unternehmen import insider_datencheck as ic
from unternehmen import ueberraschung_datencheck as uc

DEMO_VON, DEMO_BIS = pd.Timestamp("2023-01-01"), pd.Timestamp("2026-12-31")


def _zip(zeilen) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        z.writestr("SUBMISSION.tsv", "\n".join("\t".join(x) for x in [ic.TABELLEN["SUBMISSION"], *zeilen]))
    return puffer.getvalue()


class TestUniversum(unittest.TestCase):
    def test_firmen_eines_quartals(self):
        inhalt = _zip([("A1", "05-JAN-2020", "4", "0000000012", "abc"), ("A2", "06-JAN-2020", "4", "12", "ABC"),
                       ("A3", "07-JAN-2020", "3", "12", "XYZ"), ("A4", "07-JAN-2020", "4", "34", "NONE"),
                       ("A5", "07-JAN-2020", "5", "56", "nyse:brk-b")])
        self.assertEqual(uc.firmen_aus_zip(inhalt), {"12": "ABC", "56": "BRK.B"})      # haeufigstes Kuerzel, NONE faellt weg

    def test_kaputtes_quartal_steht_im_verlauf(self):
        class Sec:
            def hole(self, adresse, unveraenderlich=False):
                if "2017q1" in adresse:
                    return b"kein zip"
                return _zip([("A1", "05-JAN-2020", "4", "12", "ABC")])
        firmen, verlauf = uc.universum(Sec(), melden=lambda t: None)
        self.assertEqual(len(verlauf), 27)
        self.assertEqual([v["quartal"] for v in verlauf if v["hinweis"]], ["2017q1"])
        self.assertEqual(len(firmen["12"]), 26)
        self.assertEqual(uc.je_jahr(firmen)[2016], 1)

    def test_stichprobe_fest_und_nur_firmen_mit_genug_quartalen(self):
        firmen = {str(i): {f"201{6 + j // 4}q{j % 4 + 1}": "T" for j in range(i % 8)} for i in range(200)}
        a, b = uc.stichprobe(firmen, 30), uc.stichprobe(dict(reversed(list(firmen.items()))), 30)
        self.assertEqual(a, b)
        self.assertEqual(len(a), 30)
        self.assertTrue(all(len(firmen[c]) >= 4 for c in a))

    def test_kuerzel_zum_tag(self):
        q = {"2017q1": "ALT", "2019q3": "NEU"}
        self.assertEqual(uc.ticker_am(q, pd.Timestamp("2018-05-01")), "ALT")
        self.assertEqual(uc.ticker_am(q, pd.Timestamp("2019-08-01")), "NEU")
        self.assertEqual(uc.ticker_am(q, pd.Timestamp("2016-05-01")), "ALT")          # vor dem ersten: das erste


class TestFirma(unittest.TestCase):
    def test_zaehlt_ueberraschungen_im_zeitraum(self):
        e = uc.firma_pruefen(uc._DemoSec(), "1001", DEMO_VON, DEMO_BIS)
        self.assertEqual(e["fehler"], "")
        self.assertGreater(e["quartale"], e["ereignisse"])                            # fruehe Quartale haben noch keine SUE
        self.assertEqual(e["ereignisse"], len(e["tage"]))
        self.assertEqual(e["mit_pressetag"], e["ereignisse"])                         # Demo meldet immer vorab per 8-K
        self.assertTrue(e["ab_2"] <= e["ab_1"] <= e["ereignisse"])
        self.assertTrue(all(DEMO_VON <= t <= DEMO_BIS for t in e["tage"]))
        echt = uc.firma_pruefen(uc._DemoSec(), "1001")                               # echter Zeitraum endet 09/2022
        self.assertLess(echt["ereignisse"], e["ereignisse"])
        self.assertTrue(all(t <= uc.BIS for t in echt["tage"]))

    def test_firma_ohne_zahlen_bricht_nichts_ab(self):
        e = uc.firma_pruefen(uc._DemoSec(), "1000", DEMO_VON, DEMO_BIS)
        self.assertIn("404", e["fehler"])
        self.assertEqual(e["ereignisse"], 0)

    def test_kursprobe_fragt_nichts_aus_dem_holdout(self):
        anfragen = []

        def abrufen(ticker, von, bis, stand):
            anfragen.append(bis)
            return []
        alt = uc.firma_pruefen
        uc.firma_pruefen = lambda client, cik: {"cik": cik, "fehler": "", "ereignisse": 1, "tage": [pd.Timestamp("2022-09-29")]}
        try:
            proben = uc.firmen_pruefen(None, {"1": {"2022q3": "ABC"}}, ["1"], abrufen, melden=lambda t: None)
        finally:
            uc.firma_pruefen = alt
        self.assertEqual(proben[0]["kurs"]["ticker"], "ABC")
        self.assertTrue(all(b <= dt.date(2022, 12, 31) for b in anfragen))


class TestAblauf(unittest.TestCase):
    def test_demo_schreibt_bericht_ohne_netz(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(uc.main(["--demo", "--ausgabe", d]), 0)
            text = (Path(d) / "ueberraschung_datencheck_demo.md").read_text(encoding="utf-8")
        self.assertIn("KÜNSTLICHE DATEN", text)
        self.assertIn("keine Renditen", text)
        self.assertIn("| Firmen mit Gewinn je Aktie bei der SEC | 8 |", text)
        self.assertIn("27 von 27 Quartalen", text)
        self.assertEqual((uc.VON, uc.BIS), (pd.Timestamp("2016-04-01"), pd.Timestamp("2022-09-30")))   # zurueckgestellt

    def test_ohne_kurse(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(uc.main(["--demo", "--ohne-kurse", "--ausgabe", d]), 0)
            text = (Path(d) / "ueberraschung_datencheck_demo.md").read_text(encoding="utf-8")
        self.assertIn("Nicht geprüft (Start mit --ohne-kurse)", text)


if __name__ == "__main__":
    unittest.main()
