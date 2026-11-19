"""
Tests fuer 64 (8-K-Ereignisse, Ereignisstudie) und 65 (Insidertransaktionen).
Kein Internet noetig. Start:  python -m unittest unternehmen.test_ereignisse_insider -v
"""
import os
import unittest
from unittest import mock

import numpy as np
import pandas as pd

from unternehmen import demo_daten as demo
from unternehmen import edgar
from unternehmen import ereignisse as er
from unternehmen import insider as ins
from unternehmen import meldungen as ml

T = pd.Timestamp
UA = {edgar.UMGEBUNGSVARIABLE: "Argos-Test test@example.com"}

# Form 4 im Stil aelterer Meldungen: true/false statt 1/0, kein aff10b5One, Plan nur in Fussnote,
# zwei Transaktionen, Fussnoten-Verweise im Wert
FORM4_ALT = b"""<?xml version="1.0"?>
<ownershipDocument>
  <documentType>4</documentType>
  <reportingOwner>
    <reportingOwnerId><rptOwnerName>Alt Otto</rptOwnerName></reportingOwnerId>
    <reportingOwnerRelationship><isDirector>false</isDirector><isOfficer>true</isOfficer>
      <officerTitle>Chief Financial Officer</officerTitle></reportingOwnerRelationship>
  </reportingOwner>
  <nonDerivativeTable>
    <nonDerivativeTransaction>
      <transactionDate><value>2022-05-02</value></transactionDate>
      <transactionCoding><transactionCode>S</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>1,000</value><footnoteId id="F1"/></transactionShares>
        <transactionPricePerShare><value>20.5</value></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
      <ownershipNature><directOrIndirectOwnership><value>I</value></directOrIndirectOwnership></ownershipNature>
    </nonDerivativeTransaction>
    <nonDerivativeTransaction>
      <transactionDate><value>2022-05-03</value></transactionDate>
      <transactionCoding><transactionCode>M</transactionCode></transactionCoding>
      <transactionAmounts>
        <transactionShares><value>500</value></transactionShares>
        <transactionPricePerShare><footnoteId id="F2"/></transactionPricePerShare>
        <transactionAcquiredDisposedCode><value>A</value></transactionAcquiredDisposedCode>
      </transactionAmounts>
    </nonDerivativeTransaction>
  </nonDerivativeTable>
  <footnotes><footnote id="F1">Sold pursuant to a Rule 10b5-1 trading plan adopted on 1 March 2022.</footnote></footnotes>
</ownershipDocument>"""


class TestAchtK(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sub, _ = demo.demo_submissions_und_dokumente()
        cls.ml = ml.meldungsliste(sub)

    def test_items_werden_zerlegt_und_bewertet(self):
        e = er.ereignisse_8k(self.ml)
        e402 = e[e["item"] == "4.02"].iloc[0]
        self.assertEqual(e402["gewicht"], 3)
        self.assertEqual(e402["verfuegbar_ab"], T("2025-04-28"))           # 08:05 Uhr -> gleicher Tag
        e101 = e[e["item"] == "1.01"].iloc[0]
        self.assertEqual(e101["verfuegbar_ab"], T("2025-07-08"))           # 17:15 Uhr -> naechster Tag
        self.assertNotIn("9.01", set(er.ereignisse_8k(self.ml, min_gewicht=1)["item"]))

    def test_hinweise_nur_bis_stand(self):
        alle = er.ereignis_hinweise(self.ml, stand="2025-12-31")
        self.assertEqual([h.stufe for h in alle], ["beobachten", "ernst"])
        vorher = er.ereignis_hinweise(self.ml, stand="2025-04-27")
        self.assertFalse(any("4.02" in h.text for h in vorher))

    def test_unbekanntes_item_und_nachtrag(self):
        t = pd.DataFrame(dict(form=["8-K/A"], items=["9.99"], verfuegbar_ab=[T("2025-01-02")],
                              angenommen=[pd.NaT], accession=["x"]))
        e = er.ereignisse_8k(t)
        self.assertIn("Unbekanntes Item", e.loc[0, "beschreibung"])
        self.assertIn("Nachtrag", e.loc[0, "beschreibung"])


class TestEreignisstudie(unittest.TestCase):
    def setUp(self):
        tage = pd.bdate_range("2025-01-01", periods=60)
        self.kurse = pd.Series(100.0, index=tage)
        self.markt = pd.Series(100.0, index=tage)
        self.tage = tage
        # Ereignistag 20: Sprung +10 %, danach noch +2 % Drift; Markt steigt am selben Tag 1 %
        self.kurse.iloc[20:] = 110.0
        self.kurse.iloc[22:] = 112.2
        self.markt.iloc[20:] = 101.0

    def test_vorboerslich_reaktion_am_selben_tag(self):
        tag = self.tage[20]
        s = er.ereignisstudie([tag], self.kurse, self.markt, angenommen=[tag + pd.Timedelta(hours=7)], nach=3)
        self.assertEqual(s.loc[0, "tag0"], tag)
        self.assertAlmostEqual(s.loc[0, "reaktion"], 0.122 - 0.01, places=6)
        self.assertAlmostEqual(s.loc[0, "danach"], 0.02, places=6)         # nur die Drift war handelbar

    def test_nach_boersenschluss(self):
        # Meldung am Vortag 18:00, verfuegbar_ab = Tag 20 -> Reaktion faellt auf Tag 20
        tag = self.tage[20]
        s = er.ereignisstudie([tag], self.kurse, None, angenommen=[self.tage[19] + pd.Timedelta(hours=18)], nach=1)
        self.assertEqual(s.loc[0, "tag0"], tag)
        self.assertAlmostEqual(s.loc[0, "reaktion"], 0.10, places=6)

    def test_rand_und_zusammenfassung(self):
        s = er.ereignisstudie([self.tage[0], self.tage[-1], self.tage[20]], self.kurse, nach=3)
        self.assertEqual(len(s), 1)                                        # Randereignisse fallen weg
        z = er.studie_zusammenfassen(s)
        self.assertEqual(z.loc["reaktion", "anzahl"], 1)
        self.assertTrue(np.isnan(z.loc["reaktion", "t_wert"]))


class TestInsider(unittest.TestCase):
    def test_lese_form4_alt(self):
        t = ins.lese_form4(FORM4_ALT)
        self.assertEqual(len(t), 2)
        self.assertEqual(t[0]["rolle"], "Chief Financial Officer")
        self.assertEqual(t[0]["stueck"], 1000)
        self.assertEqual(t[0]["wert"], 20500)
        self.assertTrue(t[0]["plan_10b5_1"])                                # aus der Fussnote
        self.assertFalse(t[0]["direkt"])
        self.assertTrue(np.isnan(t[1]["preis"]))                            # Preis nur als Fussnote
        self.assertTrue(t[1]["erworben"])

    def test_roh_dokument(self):
        self.assertEqual(ins.roh_dokument("xslF345X05/wf-form4_123.xml"), "wf-form4_123.xml")
        self.assertEqual(ins.roh_dokument("form4.xml"), "form4.xml")

    def test_ueber_client_und_cluster(self):
        with mock.patch.dict(os.environ, UA):
            c = edgar.SecClient(None, abruf=demo.demo_abruf)
            liste = ml.meldungsliste(c.submissions(demo.CIK))
            tx = ins.insider_transaktionen(c, demo.CIK, liste)
        self.assertEqual(len(tx), len(demo.INSIDER))
        self.assertTrue(tx.loc[tx["code"] == "S", "plan_10b5_1"].all())
        a = ins.auswertung(tx, stand="2025-03-31")
        self.assertTrue(a["cluster"])
        self.assertEqual(a["kaeufer"], 3)
        self.assertEqual(a["cluster_bekannt_ab"], T("2025-03-19"))         # Meldetag des dritten Kaufs
        self.assertFalse(ins.auswertung(tx, stand="2025-03-18")["cluster"])  # davor nur zwei Kaeufer
        self.assertEqual(ins.auswertung(tx, stand="2024-09-01")["verkaufswert_plan"], 1_220_000)
        self.assertEqual(ins.insider_hinweise(tx, stand="2024-09-01"), [])   # Planverkauf: kein Hinweis
        self.assertIn("Cluster", ins.insider_hinweise(tx, stand="2025-03-31")[0].text)

    def test_verkauf_ohne_plan(self):
        tx = ins.tabelle([dict(verfuegbar_ab=T("2025-01-10"), datum=T("2025-01-08"), name="A", rolle="CEO",
                               code="S", stueck=1000, preis=50.0, wert=50_000.0, plan_10b5_1=False)])
        h = ins.insider_hinweise(tx)
        self.assertEqual(h[0].stufe, "beobachten")


if __name__ == "__main__":
    unittest.main()
