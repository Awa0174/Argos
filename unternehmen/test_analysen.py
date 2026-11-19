"""
Tests fuer 61 (Filing-Vergleich), 66 (Schulden), 67 (Margen), 68 (Investitionen).
Kleine, von Hand nachrechenbare Tabellen plus die kuenstliche Demo Corp. Kein Internet noetig.
Start:  python -m unittest unternehmen.test_analysen -v
"""
import unittest

import numpy as np
import pandas as pd

from unternehmen import demo_daten as demo
from unternehmen import filing_vergleich as fv
from unternehmen import fundamental_warnungen as fw
from unternehmen import fundamentaldaten as fd
from unternehmen import meldungen as ml
from unternehmen.hinweise import Hinweis, sortiert

T = pd.Timestamp
ENDEN = pd.to_datetime(["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31",
                        "2025-03-31", "2025-06-30", "2025-09-30", "2025-12-31"])


def tabelle(**spalten):
    t = pd.DataFrame({k: list(map(float, v)) for k, v in spalten.items()}, index=ENDEN)
    t.index.name = "quartalsende"
    return t


def nummern(hinweise):
    return [(h.nr, h.stufe) for h in hinweise]


class TestFilingVergleich(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sub, _ = demo.demo_submissions_und_dokumente()
        cls.fakten = fd.fakten_tabelle(demo.demo_companyfacts(),
                                       ml.zeitpunkte_je_accession(ml.meldungsliste(sub)))

    def test_vergleich_vorjahr_und_vorquartal(self):
        t = tabelle(umsatz=[100, 100, 100, 100, 130, 100, 100, 110],
                    operatives_ergebnis=[10, 10, 10, 10, 10, 10, 10, -5],
                    kasse=[50, 50, 50, 50, 50, 50, 100, 60])
        v = fv.vergleich(t)
        self.assertAlmostEqual(v.loc["umsatz", "veraenderung"], 0.10)        # gegen Vorjahr (100)
        self.assertFalse(v.loc["umsatz", "auffaellig"])
        self.assertAlmostEqual(v.loc["kasse", "veraenderung"], -0.40)         # gegen Vorquartal (100)
        self.assertTrue(v.loc["kasse", "auffaellig"])
        self.assertIn("Gewinn -> Verlust", v.loc["operatives_ergebnis", "hinweis"])
        self.assertAlmostEqual(v.loc["operative_marge", "veraenderung"], -5 / 110 * 100 - 10, places=6)
        # aelteres Quartal waehlbar
        self.assertAlmostEqual(fv.vergleich(t, "2025-03-31").loc["umsatz", "veraenderung"], 0.30)

    def test_neue_posten_nur_zum_zeitpunkt_bekannt(self):
        alles = fv.neue_posten(self.fakten)
        self.assertEqual(set(alles[alles["warnung"]]["konzept"]),
                         {"GoodwillImpairmentLoss", "RestructuringCharges"})
        frueh = fv.neue_posten(self.fakten, stand="2025-06-01")       # vor der Firmenwertabschreibung
        self.assertEqual(list(frueh["konzept"]), ["RestructuringCharges"])
        self.assertTrue(fv.neue_posten(self.fakten, stand="2024-06-01").empty)

    def test_revision_wird_gefunden(self):
        r = fv.revisionen(self.fakten)
        self.assertEqual(len(r), 1)
        self.assertAlmostEqual(r.loc[0, "aenderung"], -0.03, places=6)
        self.assertEqual(r.loc[0, "ende"], T("2024-03-31"))
        self.assertTrue(fv.revisionen(self.fakten, stand=r.loc[0, "bekannt_ab"] - pd.Timedelta(days=1)).empty)

    def test_hinweise_demo(self):
        t = fd.quartalstabelle(self.fakten, fassung="letzt")
        h = fv.hinweise(t, self.fakten)
        texte = " | ".join(x.text for x in h)
        self.assertIn("Firmenwertabschreibung", texte)
        self.assertIn("Korrektur", texte)
        self.assertIn("operative_marge", texte)


class TestMargen(unittest.TestCase):
    def test_margen_und_warnungen(self):
        u = [100] * 8
        t = tabelle(umsatz=[100, 100, 100, 100, 110, 110, 110, 110],
                    bruttogewinn=[40] * 4 + [40, 39, 38, 37],
                    operatives_ergebnis=[20] * 4 + [19, 18, 17, 16],
                    nettogewinn=[15] * 8)
        m = fw.margen(t)
        e = ENDEN[-1]
        self.assertAlmostEqual(m.loc[e, "operativ_marge"], 16 / 110 * 100)
        self.assertAlmostEqual(m.loc[e, "operativ_marge_vj_pp"], 16 / 110 * 100 - 20)
        self.assertAlmostEqual(m.loc[e, "operativ_marge_ttm"], 70 / 440 * 100)
        self.assertTrue(np.isnan(m.loc[ENDEN[2], "operativ_marge_ttm"]))     # noch keine 4 Quartale
        h = fw.margen_hinweise(t)
        self.assertIn((67, "warnung"), nummern(h))                             # ttm -4,1 Pp.
        self.assertTrue(any("4 Quartale in Folge" in x.text for x in h))
        self.assertTrue(any("trotz Umsatzwachstum" in x.text for x in h))

    def test_keine_warnung_bei_stabilen_margen(self):
        t = tabelle(umsatz=[100 + i for i in range(8)], bruttogewinn=[40 + 0.4 * i for i in range(8)],
                    operatives_ergebnis=[20 + 0.2 * i for i in range(8)], nettogewinn=[15] * 8)
        self.assertEqual(fw.margen_hinweise(t), [])


class TestSchulden(unittest.TestCase):
    def grund(self, **aenderung):
        werte = dict(operatives_ergebnis=[25] * 8, abschreibungen=[5] * 8, zinsaufwand=[5] * 8,
                     operativer_cashflow=[20] * 8, kasse=[50] * 8, finanzschulden=[400] * 8,
                     schulden_faellig_12m=[40] * 8, umlaufvermoegen=[200] * 8,
                     kurzfr_verbindlichkeiten=[100] * 8, bilanzsumme=[1000] * 8,
                     gewinnruecklagen=[300] * 8, eigenkapital=[500] * 8, verbindlichkeiten=[500] * 8)
        werte.update(aenderung)
        return tabelle(**werte)

    def test_kennzahlen_von_hand(self):
        s = fw.schulden(self.grund()).iloc[-1]
        self.assertAlmostEqual(s["zinsdeckung"], 100 / 20)
        self.assertAlmostEqual(s["netto_zu_ebitda"], 350 / 120)
        self.assertAlmostEqual(s["liquiditaet_1"], 2.0)
        self.assertAlmostEqual(s["deckung_12m"], (50 + 80) / 40)
        z = 6.56 * 0.1 + 3.26 * 0.3 + 6.72 * 0.1 + 1.05 * 1.0
        self.assertAlmostEqual(s["altman_z"], z)
        self.assertEqual([h.stufe for h in fw.schulden_hinweise(self.grund())], [])

    def test_warnungen(self):
        t = self.grund(operatives_ergebnis=[6] * 8, finanzschulden=[400] * 4 + [900] * 4,
                       schulden_faellig_12m=[40] * 4 + [500] * 4)
        h = fw.schulden_hinweise(t)
        texte = " | ".join(map(str, h))
        self.assertIn("Zinsdeckung nur 1.2x", texte)
        self.assertIn("x EBITDA", texte)
        self.assertIn("nur zu", texte)
        self.assertIn("Finanzschulden +125%", texte)
        self.assertEqual(sortiert(h)[0].stufe, "ernst")

    def test_tilgungsplan(self):
        t = self.grund()
        t["tilgung_jahr1"] = np.nan
        t.loc[ENDEN[3], "tilgung_jahr1"] = 40.0
        self.assertEqual(fw.tilgungsplan(t)["tilgung_jahr1"], 40.0)
        self.assertTrue(fw.tilgungsplan(tabelle(umsatz=[1] * 8)).empty)


class TestInvestitionen(unittest.TestCase):
    def test_kennzahlen_und_rueckblick(self):
        enden = pd.date_range("2021-03-31", periods=16, freq="QE")
        t = pd.DataFrame({"umsatz": [100.0 + 5 * i for i in range(16)],
                          "capex": [10.0] * 16, "abschreibungen": [8.0] * 16,
                          "operativer_cashflow": [12.0] * 16}, index=enden)
        inv = fw.investitionen(t).iloc[-1]
        self.assertAlmostEqual(inv["capex_quote"], 40 / sum(100 + 5 * i for i in range(12, 16)))
        self.assertAlmostEqual(inv["capex_zu_abschr"], 1.25)
        self.assertAlmostEqual(inv["free_cashflow_ttm"], 8)
        rb = fw.investitions_rueckblick(t)
        # Umsatz ttm waechst je Quartal um 4 x 5 = 20; ueber 8 Quartale 160; investiert 80 -> 2 USD je USD
        self.assertAlmostEqual(rb["mehrumsatz_je_dollar"].dropna().iloc[-1], 2.0)
        self.assertEqual(rb.index[-1], enden[-9])                     # nur Quartale mit bekannter Zukunft

    def test_hinweise(self):
        enden = pd.date_range("2021-03-31", periods=16, freq="QE")
        t = pd.DataFrame({"umsatz": [100.0] * 16, "capex": [5.0] * 8 + [15.0] * 8,
                          "abschreibungen": [8.0] * 16, "operativer_cashflow": [12.0] * 16}, index=enden)
        texte = " | ".join(map(str, fw.investitions_hinweise(t)))
        self.assertIn("Ausbauphase", texte)
        self.assertIn("Free Cashflow (12 M.) negativ", texte)


class TestHinweis(unittest.TestCase):
    def test_stufe_wird_geprueft(self):
        with self.assertRaises(ValueError):
            Hinweis(61, "dramatisch", "x")


if __name__ == "__main__":
    unittest.main()
