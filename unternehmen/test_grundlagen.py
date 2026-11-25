"""
Tests fuer die Grundlagen: SEC-Zugang, Meldungszeitpunkte, zeitpunktgenaue Abschlusszahlen.
Kein Internet noetig (kuenstliche "Demo Corp", siehe demo_daten.py).
Start (im Ordner trading_ki):  python -m unittest unternehmen.test_grundlagen -v
"""
import json
import os
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from unternehmen import demo_daten as demo
from unternehmen import edgar
from unternehmen import fundamentaldaten as fd
from unternehmen import meldungen as ml

UA = {edgar.UMGEBUNGSVARIABLE: "Argos-Test test@example.com"}
T = pd.Timestamp


def demo_fakten():
    sub, _ = demo.demo_submissions_und_dokumente()
    return fd.fakten_tabelle(demo.demo_companyfacts(),
                             ml.zeitpunkte_je_accession(ml.meldungsliste(sub)))


class TestEdgar(unittest.TestCase):
    def test_user_agent_pflicht(self):
        with mock.patch.dict(os.environ, {edgar.UMGEBUNGSVARIABLE: ""}):
            with self.assertRaises(edgar.SecFehler):
                edgar.user_agent()
        with mock.patch.dict(os.environ, {edgar.UMGEBUNGSVARIABLE: "nur ein Name"}):
            with self.assertRaises(edgar.SecFehler):          # ohne Mailadresse
                edgar.user_agent()
        with mock.patch.dict(os.environ, UA):
            self.assertIn("@", edgar.user_agent())

    def test_user_agent_wird_mitgeschickt_und_cache_wirkt(self):
        gesehen = []

        def abruf(url, kopf):
            gesehen.append(kopf["User-Agent"])
            return demo.demo_abruf(url, kopf)

        with tempfile.TemporaryDirectory() as ordner, mock.patch.dict(os.environ, UA):
            c = edgar.SecClient(ordner, abruf=abruf)
            self.assertEqual(c.cik_von("demo"), demo.CIK)
            self.assertEqual(c.cik_von("9999999"), demo.CIK)            # Zahl braucht keine Abfrage
            c.companyfacts(demo.CIK)
            c.companyfacts(demo.CIK)                                     # zweites Mal aus dem Cache
            self.assertEqual(c.anfragen, 2)
            self.assertEqual(set(gesehen), {"Argos-Test test@example.com"})
            with self.assertRaises(edgar.SecFehler):
                c.cik_von("GIBTSNICHT")

    def test_wiederholung_bei_ueberlastung_und_404(self):
        versuche = []

        def wackelig(url, kopf):
            versuche.append(url)
            if len(versuche) < 3:
                raise urllib.error.HTTPError(url, 503, "busy", {}, None)
            return b'{"ok": 1}'

        with mock.patch.dict(os.environ, UA):
            c = edgar.SecClient(None, abruf=wackelig, pause=0)
            self.assertEqual(c.hole_json("https://data.sec.gov/x.json"), {"ok": 1})
            self.assertEqual(len(versuche), 3)
            c404 = edgar.SecClient(None, abruf=demo.demo_abruf, pause=0)
            with self.assertRaises(edgar.SecFehler):
                c404.hole("https://data.sec.gov/gibtsnicht.json")

    def test_gzip_wird_entpackt(self):
        import gzip
        self.assertEqual(edgar._entpacken(gzip.compress(b"abc"), "gzip"), b"abc")
        self.assertEqual(edgar._entpacken(b"abc", None), b"abc")

    def test_aeltere_meldungsseiten_werden_angehaengt(self):
        haupt = {"filings": {"recent": {"accessionNumber": ["a2"], "form": ["10-Q"]},
                             "files": [{"name": "CIK0000000001-submissions-001.json"}]}}
        alt = {"accessionNumber": ["a1"], "form": ["10-K"]}

        def abruf(url, kopf):
            return json.dumps(alt if "submissions-001" in url else haupt).encode()

        with mock.patch.dict(os.environ, UA):
            s = edgar.SecClient(None, abruf=abruf).submissions(1)
        self.assertEqual(s["filings"]["recent"]["accessionNumber"], ["a2", "a1"])


class TestMeldungen(unittest.TestCase):
    def test_verfuegbar_ab(self):
        self.assertEqual(ml.verfuegbar_ab("2025-01-30", "2025-01-30T08:01:00"), T("2025-01-30"))
        self.assertEqual(ml.verfuegbar_ab("2025-01-30", "2025-01-30T16:00:00"), T("2025-01-31"))
        self.assertEqual(ml.verfuegbar_ab("2025-01-31", "2025-01-31T17:00:00"), T("2025-02-03"))  # Fr -> Mo
        self.assertEqual(ml.verfuegbar_ab("2025-01-30"), T("2025-01-31"))      # ohne Uhrzeit vorsichtig

    def test_sec_zeit_ist_utc(self):
        """acceptanceDateTime ist UTC. Sommerzeit: New York = UTC-4, Winterzeit: UTC-5."""
        def liste(tag, zeit):
            return ml.meldungsliste({"filings": {"recent": {
                "accessionNumber": ["a"], "form": ["8-K"], "filingDate": [tag], "reportDate": [tag],
                "acceptanceDateTime": [zeit], "items": [""], "primaryDocument": ["x.htm"],
                "primaryDocDescription": ["8-K"]}}}).iloc[0]
        # Sommer (Mittwoch): 19:42 UTC = 15:42 New York, vor Boersenschluss -> derselbe Tag
        s = liste("2025-05-07", "2025-05-07T19:42:10.000Z")
        self.assertEqual(s["angenommen"], T("2025-05-07 15:42:10"))
        self.assertEqual(s["verfuegbar_ab"], T("2025-05-07"))
        # Sommer: 20:05 UTC = 16:05 New York, nach Boersenschluss -> naechster Tag
        self.assertEqual(liste("2025-05-07", "2025-05-07T20:05:00.000Z")["verfuegbar_ab"], T("2025-05-08"))
        # Winter (Mittwoch): 20:42 UTC = 15:42 New York -> derselbe Tag; 21:05 UTC = 16:05 -> naechster Tag
        w = liste("2025-01-15", "2025-01-15T20:42:00.000Z")
        self.assertEqual(w["angenommen"], T("2025-01-15 15:42:00"))
        self.assertEqual(w["verfuegbar_ab"], T("2025-01-15"))
        self.assertEqual(liste("2025-01-15", "2025-01-15T21:05:00.000Z")["verfuegbar_ab"], T("2025-01-16"))
        # Frueh am Morgen bleibt derselbe Tag: 11:30 UTC = 06:30 New York im Winter
        self.assertEqual(liste("2025-01-15", "2025-01-15T11:30:00.000Z")["verfuegbar_ab"], T("2025-01-15"))
        # Fehlende oder unlesbare Uhrzeit: vorsichtig der naechste Werktag
        self.assertEqual(liste("2025-01-15", "")["verfuegbar_ab"], T("2025-01-16"))
        self.assertEqual(liste("2025-01-15", "kaputt")["verfuegbar_ab"], T("2025-01-16"))
        # Ein Wert mit Zeitzone wird umgerechnet, nicht abgeschnitten
        self.assertEqual(ml.verfuegbar_ab("2025-05-07", pd.Timestamp("2025-05-07T19:42:00Z")), T("2025-05-07"))

    def test_meldungsliste(self):
        sub, _ = demo.demo_submissions_und_dokumente()
        t = ml.meldungsliste(sub)
        self.assertTrue(t["eingereicht"].is_monotonic_decreasing)
        pm = t[t["items"].str.contains("2.02")].iloc[0]
        self.assertEqual(pm["verfuegbar_ab"], pm["eingereicht"])               # 07:00 Uhr -> gleicher Tag
        self.assertTrue((t["verfuegbar_ab"] >= t["eingereicht"]).all())


class TestFundamentaldaten(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fakten = demo_fakten()
        cls.wahr = demo._wahre_quartalszahlen()

    def test_einzelquartale_aus_ytd_und_jahr(self):
        t = fd.quartalstabelle(self.fakten, fassung="letzt")
        # Kapitalfluss gibt es nur seit Jahresanfang, Q4 nur im Jahresbericht -> trotzdem exakt
        for spalte, wahr in (("operativer_cashflow", "ocf"), ("capex", "capex"), ("umsatz", "umsatz")):
            abw = (t[spalte] - self.wahr[wahr]).drop(T("2024-03-31")).abs().max()
            self.assertLess(abw, 2, spalte)
        q = fd.quartale(self.fakten, fd.ZEITRAUM_KONZEPTE["capex"])
        self.assertTrue(q.loc[T("2025-12-31"), "abgeleitet"])

    def test_restatement_erst_und_letzt(self):
        erst = fd.quartalstabelle(self.fakten, fassung="erst").loc[T("2024-03-31"), "umsatz"]
        letzt = fd.quartalstabelle(self.fakten, fassung="letzt").loc[T("2024-03-31"), "umsatz"]
        self.assertAlmostEqual(letzt / erst, 0.97, places=6)
        # vor dem Bericht, der die Korrektur brachte, kennt auch "letzt" nur den alten Wert
        frueh = fd.quartalstabelle(self.fakten, stand="2025-04-01", fassung="letzt")
        self.assertAlmostEqual(frueh.loc[T("2024-03-31"), "umsatz"], erst, places=0)

    def test_bekannt_ab_ist_erstmeldung_auch_bei_letzter_fassung(self):
        letzt = fd.quartalstabelle(self.fakten, fassung="letzt")
        erst = fd.quartalstabelle(self.fakten, fassung="erst")
        self.assertTrue(letzt["bekannt_ab"].equals(erst["bekannt_ab"]))
        self.assertLess(letzt.loc[T("2024-03-31"), "bekannt_ab"], T("2024-06-01"))  # nicht der Korrekturtag 2025

    def test_kein_blick_in_die_zukunft(self):
        # Jahresbericht 2024 eingereicht Mo 03.03.2025 16:20 -> erst ab 04.03. verwendbar
        vorher = fd.quartalstabelle(self.fakten, stand="2025-03-03")
        nachher = fd.quartalstabelle(self.fakten, stand="2025-03-04")
        self.assertNotIn(T("2024-12-31"), vorher.index)
        self.assertIn(T("2024-12-31"), nachher.index)
        self.assertEqual(nachher.loc[T("2024-12-31"), "bekannt_ab"], T("2025-03-04"))

    def test_merkmal_zeitreihe_und_handelstage(self):
        letzter_umsatz = fd.merkmal_zeitreihe(self.fakten, lambda t: t["umsatz"].iloc[-1], ab="2025-01-01")
        self.assertEqual(letzter_umsatz.index[0], T("2025-03-04"))
        tage = pd.bdate_range("2025-03-01", "2025-03-10")
        h = fd.auf_handelstage(letzter_umsatz, tage)
        self.assertTrue(np.isnan(h[T("2025-03-03")]))                 # vor der Meldung: unbekannt
        self.assertAlmostEqual(h[T("2025-03-05")], self.wahr.loc[T("2024-12-31"), "umsatz"], places=-1)

    def test_geschaeftsjahr_bis_september_mit_52_wochen(self):
        # Geschaeftsjahr 01.10.2023 bis 28.09.2024 (wie bei Apple), Quartale zu 13 Wochen
        def f(start, ende, wert, accn, filed):
            return {"start": start, "end": ende, "val": wert, "accn": accn, "form": "10-Q" if accn != "k" else "10-K",
                    "filed": filed}
        werte = [f("2023-10-01", "2023-12-30", 100, "q1", "2024-02-01"),
                 f("2023-10-01", "2024-03-30", 210, "q2", "2024-05-02"),
                 f("2023-10-01", "2024-06-29", 330, "q3", "2024-08-01"),
                 f("2023-10-01", "2024-09-28", 460, "k", "2024-11-01")]
        cf = {"facts": {"us-gaap": {"NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": werte}}}}}
        q = fd.quartale(fd.fakten_tabelle(cf), fd.ZEITRAUM_KONZEPTE["operativer_cashflow"])
        self.assertEqual(list(q["wert"]), [100, 110, 120, 130])
        self.assertEqual(q.index[-1], T("2024-09-28"))
        self.assertEqual(fd.ttm(q["wert"]).iloc[-1], 460)

    def test_ttm_nur_ohne_luecken(self):
        r = pd.Series([1.0, 2, 3, 4, 5], index=pd.to_datetime(
            ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31", "2025-03-31"]))
        self.assertEqual(fd.ttm(r).iloc[-1], 14)
        mit_luecke = r.drop(T("2024-09-30"))
        self.assertTrue(fd.ttm(mit_luecke).isna().all())
        self.assertEqual(fd.vorjahr(r)[T("2025-03-31")], 1)

    def test_bilanz_und_schulden(self):
        t = fd.quartalstabelle(self.fakten)
        e = T("2025-12-31")
        self.assertAlmostEqual(t.loc[e, "finanzschulden"],
                               self.wahr.loc[e, "schulden_lang"] + self.wahr.loc[e, "schulden_kurz"], places=-1)
        self.assertAlmostEqual(t.loc[e, "verbindlichkeiten"],
                               self.wahr.loc[e, "bilanz"] - self.wahr.loc[e, "eigenkapital"], places=-1)
        self.assertAlmostEqual(t.loc[e, "eps_verwaessert"],
                               self.wahr.loc[e, "netto"] / 200e6, places=6)    # Q4-Naeherung


if __name__ == "__main__":
    unittest.main()
