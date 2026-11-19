"""
Tests fuer primaerquellen.py (46), marktreaktion.py (47), stimmung.py (49) und sprachen.py (50).
Laufen ohne Internet, mit kuenstlichen Meldungen und Kursen.
Start:  python -m unittest nachrichten.test_pruefen_stimmung_sprachen -v
"""
import unittest

import numpy as np
import pandas as pd

from nachrichten import marktreaktion as mr
from nachrichten import primaerquellen as pq
from nachrichten import sprachen as sp
from nachrichten import stimmung as st
from nachrichten.meldung import Meldung, zeit_utc


def m(titel, quelle, zeit, text="", sprache="en"):
    return Meldung(titel=titel, quelle=quelle, veroeffentlicht=zeit, text=text, sprache=sprache)


FED = m("Federal Reserve issues FOMC statement", "federalreserve.gov", "2026-11-18T19:00:00Z",
        "The Committee decided to raise the target range for the federal funds rate by 1/4 percentage point "
        "to 5-1/4 to 5-1/2 percent. Inflation remains elevated.")


class Primaerquellen(unittest.TestCase):
    def tabelle(self, ms, **kw):
        return pq.pruefe_meldungen(ms, **kw).set_index("id")["status"]

    def test_status(self):
        richtig = m("Fed raises rates by 25 basis points", "a.com", "2026-11-18T19:10:00Z",
                    "The Federal Reserve raised the federal funds rate target range by 25 basis points, citing elevated inflation.")
        falsch = m("Fed raises rates by 0.75 point", "b.com", "2026-11-18T19:12:00Z",
                   "The Federal Reserve raised the federal funds rate by 0.75 percentage point, citing elevated inflation.")
        geruecht = m("Apple to buy startup, sources say", "c.com", "2026-11-18T19:12:00Z")
        s = self.tabelle([FED, richtig, falsch, geruecht])
        self.assertEqual([s[x.id] for x in (FED, richtig, falsch, geruecht)],
                         ["ist_primaerquelle", "bestaetigt", "zahlen_abweichend", "unbestaetigt"])

    def test_spaetere_bestaetigung_nur_in_der_forschung(self):
        frueh = m("Fed set to raise rates by quarter point, sources say", "a.com", "2026-11-18T15:00:00Z",
                  "The Federal Reserve is set to raise the federal funds rate target range, sources said.")
        self.assertEqual(self.tabelle([frueh, FED])[frueh.id], "unbestaetigt")
        self.assertEqual(self.tabelle([frueh, FED], nur_vergangenheit=False)[frueh.id], "bestaetigt")

    def test_brueche_und_basispunkte(self):
        self.assertEqual(pq._bruchzahlen("by 1/4 point to 5-1/4 to 5-1/2 percent"), {0.25, 5.25, 5.5})
        self.assertIn(0.25, pq.zahlen_mit_umrechnung("Zinsen steigen um 25 Basispunkte", "de"))

    def test_subdomain_zaehlt(self):
        self.assertTrue(pq.ist_primaerquelle(m("x", "press.ecb.europa.eu", "2026-11-18T10:00:00Z")))
        self.assertFalse(pq.ist_primaerquelle(m("x", "fake-federalreserve.gov.example.com", "2026-11-18T10:00:00Z")))


def kunstkurse(tage=300, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2025-01-01", periods=tage)
    rendite = rng.normal(0, 0.01, tage)
    return idx, rendite


class Marktreaktion(unittest.TestCase):
    def test_bestaetigt_widerspruch_eingepreist(self):
        idx, r = kunstkurse()
        r[200] = 0.05          # Nachricht A (gut): Kurs steigt stark am Tag der Nachricht
        r[220] = -0.05         # Nachricht B (gut): Kurs faellt stark -> Widerspruch
        r[239] = 0.05          # Nachricht C (gut): Kurs lief am Tag VORHER schon
        r[240] = 0.0
        kurse = pd.Series(100 * np.exp(np.cumsum(r)), index=idx)

        def zeit(i):      # 15:00 New York am Tag i -> gehoert zum Schluss desselben Tages
            return zeit_utc(f"{idx[i].date()} 15:00", naiv_ist="America/New_York")

        ereignisse = pd.DataFrame({"zeit": [zeit(200), zeit(220), zeit(240), zeit(5)], "erwartung": [1, 1, 1, 1],
                                   "kategorie": ["a", "b", "c", "d"]})
        tab = mr.marktreaktion(ereignisse, kurse)
        self.assertEqual(list(tab["status"]), ["bestaetigt", "widerspruch", "eingepreist", "zu_wenig_daten"])
        self.assertGreater(tab.loc[0, "z"], 3)

    def test_nach_handelsschluss_zaehlt_der_naechste_tag(self):
        idx, r = kunstkurse()
        r[201] = 0.05
        kurse = pd.Series(100 * np.exp(np.cumsum(r)), index=idx)
        spaet = zeit_utc(f"{idx[200].date()} 17:00", naiv_ist="America/New_York")
        tab = mr.marktreaktion(pd.DataFrame({"zeit": [spaet], "erwartung": [1]}), kurse)
        self.assertEqual(tab.loc[0, "tag"], idx[201])
        self.assertEqual(tab.loc[0, "status"], "bestaetigt")

    def test_zusammenfassung_und_wilson(self):
        tab = pd.DataFrame({"status": ["widerspruch"] * 3 + ["bestaetigt"] * 7, "kategorie": "x"})
        z = mr.zusammenfassung(tab)
        self.assertAlmostEqual(z.loc["x", "anteil_widerspruch"], 0.3)
        unten, oben = mr.wilson_intervall(3, 10)
        self.assertLess(unten, 0.3)
        self.assertGreater(oben, 0.3)
        self.assertEqual((z.loc["x", "widerspruch_von"], z.loc["x", "widerspruch_bis"]), (unten, oben))

    def test_erwartung(self):
        self.assertEqual(mr.erwartung_aus_stimmung(0.5), 1)
        self.assertEqual(mr.erwartung_aus_stimmung(0.5, umkehren=True), -1)
        self.assertEqual(mr.erwartung_aus_stimmung(0.1), 0)


class Stimmung(unittest.TestCase):
    def test_einzelne_saetze(self):
        self.assertGreater(st.stimmung_text("Goldpreis steigt auf Rekordhoch")[0], 0)
        self.assertLess(st.stimmung_text("Gold prices slump as investors fear recession")[0], 0)
        self.assertEqual(st.stimmung_text("Fed meeting on Wednesday"), (0.0, 0, 0))

    def test_verneinung(self):
        self.assertLess(st.stimmung_text("Earnings did not beat estimates")[0], 0)
        self.assertGreater(st.stimmung_text("Keine Sorge um die Konjunktur")[0], 0)

    def test_thema_filter(self):
        ms = [m("Goldpreis steigt", "a.de", "2026-11-18T10:00:00Z"), m("Oil falls", "b.com", "2026-11-18T10:00:00Z")]
        self.assertEqual(len(st.erwaehnt(ms, r"\bgold")), 1)

    def test_verlauf_und_wandel(self):
        rng = np.random.default_rng(0)
        ms = []
        tage = pd.bdate_range("2026-01-01", periods=160)
        for i, tag in enumerate(tage):
            for k in range(3):
                gut = rng.random() < (0.5 if i < 130 else 0.95)          # ab Tag 130 deutlich besser
                titel = "Gold steigt kraeftig" if gut else "Gold faellt deutlich"
                ms.append(m(titel, f"q{k}.de", f"{tag.date()}T{10 + k}:00:00Z", sprache="de"))
        tab = st.bewerte_stimmung(ms)
        verlauf = st.stimmungsverlauf(tab, handelstage=tage)
        self.assertEqual(len(verlauf), len(tage))
        self.assertTrue((verlauf["anzahl"] == 3).all())
        self.assertAlmostEqual(verlauf["stimmung"].abs().max(), 3 / 5)     # gedaempft: 3 / (3 + 2)
        wandel = st.stimmungswandel(verlauf)
        self.assertTrue((wandel["wandel"].iloc[:20] == 0).all())           # zu wenig Geschichte
        self.assertEqual(wandel["wandel"].iloc[131:140].max(), 1)          # Aufhellung erkannt
        self.assertLess(wandel["wandel"].iloc[30:125].abs().mean(), 0.1)  # sonst selten Alarm
        teil = st.stimmungswandel(st.stimmungsverlauf(tab[tab["verfuegbar_ab"] < pd.Timestamp(tage[100], tz="UTC")],
                                                      handelstage=tage[:100]))
        pd.testing.assert_series_equal(teil["z"].iloc[:99], wandel["z"].iloc[:99], check_names=False)

    def test_tage_ohne_meldung_sind_nan(self):
        tab = st.bewerte_stimmung([m("Gold steigt", "a.de", "2026-11-16T10:00:00Z")])
        v = st.stimmungsverlauf(tab, handelstage=pd.bdate_range("2026-11-16", periods=3))
        self.assertEqual(list(v["anzahl"]), [1, 0, 0])
        self.assertTrue(v["stimmung"].iloc[1:].isna().all())


class Sprachen(unittest.TestCase):
    def test_konzepte_sprachuebergreifend(self):
        de = sp.konzepte("EZB hebt die Zinsen um 0,25 Prozentpunkte an")
        en = sp.konzepte("ECB raises rates by 0.25 points")
        fr = sp.konzepte("La BCE annonce une hausse des taux de 0,25 point")
        for k in ("ezb", "zinserhoehung"):
            self.assertTrue(k in de and k in en and k in fr, k)

    def test_sprache_erkennen(self):
        self.assertEqual(sp.erkenne_sprache("Die Zinsen sind nicht gestiegen und das ist gut"), "de")
        self.assertEqual(sp.erkenne_sprache("La huelga en la mina de cobre es la mayor del año"), "es")
        self.assertEqual(sp.erkenne_sprache("Gold"), "")

    def test_vorsprung_und_ohne_englisch(self):
        ms = [m("Huelga en la mina de cobre Escondida en Chile", "x.cl", "2026-11-19T10:00:00Z", sprache="es"),
              m("Trabajadores inician huelga en mina de cobre chilena", "y.cl", "2026-11-19T10:30:00Z", sprache="es"),
              m("Strike at Chilean copper mine Escondida", "reuters.com", "2026-11-19T12:00:00Z"),
              m("Grève dans une mine de cuivre au Chili", "z.fr", "2026-11-19T12:30:00Z", sprache="fr"),
              m("Sciopero a Fiat: produzione ferma a Torino", "w.it", "2026-11-19T09:00:00Z", sprache="it"),
              m("Sciopero Fiat, lavoratori in piazza a Torino", "v.it", "2026-11-19T09:30:00Z", sprache="it"),
              m("Gold rises", "k.com", "2026-11-19T12:00:00Z")]
        g = sp.sprachuebergreifende_geschichten(ms).set_index("id")["geschichte"]
        self.assertEqual(len({g[x.id] for x in ms[:4]}), 1)
        self.assertNotEqual(g[ms[4].id], g[ms[0].id])
        tab, z = sp.sprachvergleich(ms)
        mine = tab.loc[ms[0].id]
        self.assertEqual(mine["erste_sprache"], "es")
        self.assertEqual(mine["vorsprung_minuten"], 120)
        self.assertEqual(mine["anzahl_sprachen"], 3)
        self.assertTrue(tab.loc[g[ms[4].id], "ohne_referenz"])
        self.assertEqual(z["geschichten_mit_mehreren_meldungen"], 2)
        self.assertEqual(z["anteil_ohne_referenz"], 0.5)
        self.assertEqual(z["anteil_zuerst_nicht_referenz"], 1.0)


if __name__ == "__main__":
    unittest.main()
