"""
Tests fuer 62 (Ueberraschungen) und 63 (Prognoseaenderungen). Kein Internet noetig.
Start:  python -m unittest unternehmen.test_ueberraschung_guidance -v
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from unternehmen import demo_daten as demo
from unternehmen import edgar
from unternehmen import fundamentaldaten as fd
from unternehmen import guidance as gd
from unternehmen import meldungen as ml
from unternehmen import ueberraschung as ue

T = pd.Timestamp
UA = {edgar.UMGEBUNGSVARIABLE: "Argos-Test test@example.com"}


class TestSue(unittest.TestCase):
    def test_trend_ist_keine_ueberraschung(self):
        enden = pd.date_range("2020-03-31", periods=16, freq="QE")
        r = pd.Series([1.0 + 0.1 * i + 0.03 * np.sin(1.3 * i) for i in range(16)], index=enden)
        s = ue.sue(r)
        self.assertTrue(s.dropna().abs().max() < 2)
        r2 = r.copy()
        r2.iloc[-1] += 1.0                                      # echter Sprung im letzten Quartal
        self.assertGreater(ue.sue(r2).iloc[-1], 10)
        self.assertAlmostEqual(ue.sue(r2).iloc[-2], s.iloc[-2])  # fruehere Werte aendern sich nicht

    def test_bekanntgabe_vor_quartalsbericht(self):
        sub, _ = demo.demo_submissions_und_dokumente()
        liste = ml.meldungsliste(sub)
        t = fd.quartalstabelle(fd.fakten_tabelle(demo.demo_companyfacts(), ml.zeitpunkte_je_accession(liste)))
        u = ue.ueberraschungen(t, liste)
        self.assertEqual(u.loc[T("2025-12-31"), "bekanntgabe"], T("2026-02-23"))   # 8-K 2.02
        self.assertEqual(u.loc[T("2025-12-31"), "verfuegbar_ab"], T("2026-03-03"))  # 10-K
        self.assertTrue((u["bekanntgabe"] <= u["verfuegbar_ab"]).all())
        h = ue.ueberraschung_hinweise(u)
        self.assertEqual(h[0].nr, 62)
        self.assertEqual(h[0].stufe, "warnung")

    def test_konsens_datei(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "konsens.csv"
            pfad.write_text("ticker;quartalsende;kennzahl;konsens\nDEMO;2025-12-31;EPS;0.70\n"
                            "ANDERE;2025-12-31;eps;9\n", encoding="utf-8")
            k = ue.lade_konsens(pfad, "demo")
            self.assertEqual(len(k), 1)
            t = pd.DataFrame({"eps_verwaessert": [0.77], "umsatz": [1e9]}, index=[T("2025-12-31")])
            u = ue.ueberraschungen(t, konsens=k)
            self.assertAlmostEqual(u.iloc[0]["ueberraschung_eps"], 0.1)
            self.assertTrue(ue.lade_konsens(Path(ordner) / "fehlt.csv").empty)

    def test_drift_studie(self):
        tage = pd.bdate_range("2023-01-02", periods=400)
        kurse = pd.Series(np.linspace(100, 140, 400), index=tage)
        u = pd.DataFrame({"sue_eps": [3.0, -3.0, 0.1], "verfuegbar_ab": [tage[50], tage[150], tage[250]]})
        d = ue.drift_studie(u, kurse, nach=20)
        self.assertEqual(list(d.index), ["positiv", "negativ", "neutral"])
        self.assertEqual(d.loc["positiv", "anzahl"], 1)


class TestGuidance(unittest.TestCase):
    def test_saetze_erkennen(self):
        f = gd.finde_guidance("Revenue was $1.5 billion. For fiscal 2025, the Company now expects revenue "
                              "of $6.1 billion to $6.3 billion and diluted EPS of $2.40 to $2.50.")
        self.assertEqual({(x["kennzahl"], x["zeitraum"], x["von"], x["bis"]) for x in f},
                         {("umsatz", "GJ 2025", 6.1e9, 6.3e9), ("eps", "GJ 2025", 2.4, 2.5)})

    def test_quartal_marge_und_einzelwert(self):
        f = gd.finde_guidance("Fourth Quarter 2025 Outlook: The company anticipates net sales between "
                              "$1.70 billion and $1.75 billion, gross margin of 31% to 32%, and earnings "
                              "per diluted share of $0.60 - $0.65.")
        werte = {x["kennzahl"]: (x["zeitraum"], x["von"], x["bis"]) for x in f}
        self.assertEqual(werte["umsatz"], ("Q4 2025", 1.70e9, 1.75e9))
        self.assertEqual(werte["bruttomarge"], ("Q4 2025", 31.0, 32.0))
        self.assertEqual(werte["eps"], ("Q4 2025", 0.60, 0.65))
        g = gd.finde_guidance("Acme reaffirms its 2025 outlook: adjusted EPS of $2.45.")
        self.assertEqual((g[0]["von"], g[0]["aktion"]), (2.45, "bestaetigt"))

    def test_keine_falschen_funde(self):
        self.assertEqual(gd.finde_guidance("Revenue was $1.5 billion, up 8% from last year."), [])
        self.assertEqual(gd.finde_guidance("We expect revenue growth of 5% to 7% for the full year 2026."), [])
        w = gd.finde_guidance("Due to uncertainty, the Company is withdrawing its full year 2025 guidance.")
        self.assertEqual((w[0]["kennzahl"], w[0]["aktion"]), ("prognose", "zurueckgezogen"))

    def test_html_und_exhibit(self):
        self.assertEqual(gd.html_zu_text("<p>A&amp;B&nbsp;<b>x</b></p><script>y</script>"), "A&B x")
        self.assertEqual(gd.exhibit_name(["a.htm", "ex99-2.htm", "d123dex991.htm"]), "d123dex991.htm")
        self.assertIsNone(gd.exhibit_name(["a.htm"]))

    def test_aenderungen_demo(self):
        with mock.patch.dict(os.environ, UA):
            c = edgar.SecClient(None, abruf=demo.demo_abruf)
            liste = ml.meldungsliste(c.submissions(demo.CIK))
            texte = gd.lade_texte(c, demo.CIK, liste, ab="2025-01-01")
        a = gd.aenderungen(gd.guidance_tabelle(texte))
        eps = a[a["kennzahl"] == "eps"]
        self.assertEqual(list(eps["richtung"]), ["neu", "bestaetigt", "gesenkt", "gesenkt"])
        self.assertAlmostEqual(eps.iloc[2]["aenderung"], 2.7 / 3.5 - 1)
        vorher = gd.guidance_hinweise(a, stand="2025-07-27", tage=365)
        self.assertEqual(vorher, [])                            # Senkung erst ab 28.07. bekannt
        self.assertTrue(any("gesenkt" in h.text for h in gd.guidance_hinweise(a, stand="2025-07-28")))


if __name__ == "__main__":
    unittest.main()
