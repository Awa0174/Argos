"""
Tests fuer meldung.py (45) und sammler.py (41). Laufen ohne Internet.
Start (im Hauptordner):  python -m unittest nachrichten.test_meldung_sammler -v
"""
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

import pandas as pd

from nachrichten import meldung as ml
from nachrichten import sammler as sa
from nachrichten.textwerkzeuge import zahlen, normalisiere


def m(titel="Fed hebt Zinsen", quelle="reuters.com", zeit="2026-11-19T14:00:00Z", **kw):
    return ml.Meldung(titel=titel, quelle=quelle, veroeffentlicht=zeit, **kw)


class Zeit(unittest.TestCase):
    def test_ohne_zeitzone_gibt_fehler(self):
        with self.assertRaises(ValueError):
            ml.zeit_utc("2026-11-19 08:30")

    def test_zeitzone_wird_umgerechnet(self):
        z = ml.zeit_utc("2026-11-19 08:30", naiv_ist="America/New_York")
        self.assertEqual((z.hour, z.minute), (13, 30))
        self.assertEqual(ml.zeit_utc("20261119T083000Z").hour, 8)

    def test_verfuegbar_ist_der_spaetere_zeitpunkt(self):
        a = m(erfasst="2026-11-19T14:40:00Z")
        self.assertEqual(ml.verfuegbar_ab(a), ml.zeit_utc("2026-11-19T14:40:00Z"))
        b = m(erfasst="2026-11-19T13:00:00Z")          # angeblich vor Erscheinen gesehen
        self.assertEqual(ml.verfuegbar_ab(b), ml.zeit_utc("2026-11-19T14:00:00Z"))
        self.assertTrue(any("VOR" in w for w in ml.zeitqualitaet(b)))

    def test_aktualisierung_zaehlt_fuer_den_text(self):
        a = m(text="neue Fassung", aktualisiert="2026-11-19T18:00:00Z")
        self.assertEqual(ml.verfuegbar_ab(a).hour, 18)
        self.assertEqual(ml.verfuegbar_ab(a, nur_titel=True).hour, 14)

    def test_nur_datum_erst_am_tagesende(self):
        a = m(zeit="2026-11-19T00:00:00Z", nur_datum=True)
        self.assertEqual((ml.verfuegbar_ab(a).hour, ml.verfuegbar_ab(a).minute), (23, 59))
        self.assertTrue(any("00:00" in w for w in ml.zeitqualitaet(m(zeit="2026-11-19T00:00:00Z"))))

    def test_verzoegerung(self):
        self.assertEqual(ml.verfuegbar_ab(m(), timedelta(minutes=15)).minute, 15)

    def test_spaet_erfasst_warnt(self):
        self.assertTrue(any("spaet" in w for w in ml.zeitqualitaet(m(erfasst="2026-11-19T17:00:00Z"))))

    def test_handelstage(self):
        tage = pd.bdate_range("2026-11-16", periods=10)
        zp = [ml.zeit_utc(z) for z in ("2026-11-19T20:30:00Z",   # 15:30 New York -> selber Tag
                                       "2026-11-19T21:05:00Z",   # 16:05 New York -> naechster Tag
                                       "2026-11-21T12:00:00Z",   # Samstag -> Montag
                                       "2027-01-01T12:00:00Z")]  # nach dem letzten Tag -> NaT
        erg = ml.auf_handelstage(zp, tage)
        self.assertEqual([str(x.date()) if not pd.isna(x) else None for x in erg],
                         ["2026-11-19", "2026-11-20", "2026-11-23", None])

    def test_lookahead_pruefung_findet_blick_in_die_zukunft(self):
        meldungen = [m(titel=f"Meldung {i}", zeit=f"2026-11-{10 + i:02d}T12:00:00Z") for i in range(8)]
        ehrlich = lambda ms, t: sum(1 for x in ms if ml.verfuegbar_ab(x) <= t)
        betrug = lambda ms, t: len(ms)                                         # zaehlt alles
        zeitpunkte = ["2026-11-12T13:00:00Z", "2026-11-15T13:00:00Z"]
        self.assertEqual(ml.pruefe_nachrichten_lookahead(ehrlich, meldungen, zeitpunkte), [])
        self.assertEqual(len(ml.pruefe_nachrichten_lookahead(betrug, meldungen, zeitpunkte)), 2)


class Kennung(unittest.TestCase):
    def test_url_ohne_tracking(self):
        a = ml.url_normalisieren("https://www.Reuters.com/markets/gold/?utm_source=tw&id=5#oben")
        self.assertEqual(a, "reuters.com/markets/gold?id=5")
        self.assertEqual(ml.meldungs_id("https://reuters.com/x?utm_medium=a"), ml.meldungs_id("http://www.reuters.com/x/"))

    def test_id_ohne_url_aus_inhalt(self):
        self.assertNotEqual(m(titel="A").id, m(titel="B").id)
        self.assertEqual(m(titel="A").id, m(titel="A").id)


class Archiv(unittest.TestCase):
    def test_speichern_laden_und_fruehestes_erfasst_bleibt(self):
        with tempfile.TemporaryDirectory() as d:
            pfad = Path(d) / "archiv.jsonl"
            a = m(url="https://x.com/1", erfasst="2026-11-19T14:05:00Z", text="Fassung 1")
            self.assertEqual(ml.speichere_archiv([a], pfad), 1)
            spaeter = ml.Meldung(titel=a.titel, quelle=a.quelle, veroeffentlicht=a.veroeffentlicht, url=a.url,
                                 erfasst="2026-11-19T16:00:00Z", text="Fassung 1")
            self.assertEqual(ml.speichere_archiv([spaeter], pfad), 0)
            geladen = ml.lade_archiv(pfad)
            self.assertEqual(len(geladen), 1)
            self.assertEqual(geladen[0].erfasst.hour, 14)

    def test_neue_textfassung_gilt_erst_ab_neuem_abruf(self):
        a = m(url="https://x.com/1", erfasst="2026-11-19T14:05:00Z", text="Fassung 1")
        b = ml.Meldung(titel=a.titel, quelle=a.quelle, veroeffentlicht=a.veroeffentlicht, url=a.url,
                       erfasst="2026-11-19T16:00:00Z", text="Fassung 2 mit Korrektur")
        z = ml.zusammenfuehren(a, b)
        self.assertEqual(z.text, "Fassung 2 mit Korrektur")
        self.assertEqual(ml.verfuegbar_ab(z).hour, 16)

    def test_tabelle_hin_und_zurueck(self):
        ms = [m(titel="A"), m(titel="B", erfasst="2026-11-19T15:00:00Z")]
        df = ml.als_tabelle(ms)
        self.assertEqual(list(df["titel"]), ["A", "B"])
        self.assertEqual([x.id for x in ml.aus_tabelle(df)], [x.id for x in ms])


GDELT_BEISPIEL = {"articles": [
    {"url": "https://www.reuters.com/a?utm_source=x", "title": "Gold rises", "seendate": "20261119T021500Z",
     "domain": "reuters.com", "language": "English", "sourcecountry": "United Kingdom"},
    {"url": "https://www.wsj.com/b", "title": "Gold story", "seendate": "20261119T021500Z",
     "domain": "wsj.com", "language": "English", "sourcecountry": "United States"},
    {"url": "https://www.faz-beispiel.de/c", "title": "Goldpreis steigt", "seendate": "20261119T023000Z",
     "domain": "faz-beispiel.de", "language": "German", "sourcecountry": "Germany"},
]}

RSS_BEISPIEL = """<?xml version="1.0"?><rss version="2.0"><channel><title>Fed</title>
<item><title>Federal Reserve issues FOMC statement</title><link>https://www.federalreserve.gov/a.htm</link>
<description>&lt;p&gt;The Committee decided to raise the target range by 1/4 percentage point.&lt;/p&gt;</description>
<pubDate>Wed, 18 Nov 2026 19:00:00 GMT</pubDate></item>
<item><title>Ohne Datum</title><link>https://www.federalreserve.gov/b.htm</link></item>
</channel></rss>"""

ATOM_BEISPIEL = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"><title>X</title>
<entry><title>Press release</title><link href="https://www.ecb.europa.eu/p1.html"/>
<published>2026-11-19T13:15:00+01:00</published><updated>2026-11-19T15:00:00+01:00</updated>
<summary>Monetary policy decisions</summary></entry></feed>"""


class Sammler(unittest.TestCase):
    def test_gdelt_parsen(self):
        ms = sa.gdelt_parsen(GDELT_BEISPIEL)
        self.assertEqual(len(ms), 3)
        self.assertEqual(ms[0].sprache, "en")
        self.assertEqual(ms[2].sprache, "de")
        self.assertEqual(ms[0].erfasst, ms[0].veroeffentlicht)
        self.assertEqual(ms[0].herkunft, "gdelt")

    def test_sperrliste_und_doppelte(self):
        ms = sa.gdelt_parsen(GDELT_BEISPIEL)
        erg, stat = sa.sammle(ms, ms)
        self.assertEqual(stat["gesperrt"], 2)          # wsj.com zweimal
        self.assertEqual(stat["doppelte_url"], 2)
        self.assertEqual(len(erg), 2)
        self.assertFalse(any("wsj" in x.quelle for x in erg))
        self.assertTrue(sa.ist_gesperrt("https://eu.wsj.com/x"))

    def test_gdelt_url(self):
        u = sa.gdelt_url('"interest rate"', start="2026-11-01T00:00:00Z", ende="2026-11-02T00:00:00Z", max_treffer=999)
        self.assertIn("startdatetime=20261101000000", u)
        self.assertIn("maxrecords=250", u)

    def test_rss(self):
        jetzt = ml.zeit_utc("2026-11-18T19:20:00Z")
        ms = sa.rss_parsen(RSS_BEISPIEL, abgerufen=jetzt)
        self.assertEqual(len(ms), 1)                   # Eintrag ohne Datum wird verworfen
        self.assertEqual(ms[0].quelle, "federalreserve.gov")
        self.assertIn("1/4 percentage point", ms[0].text)
        self.assertNotIn("<p>", ms[0].text)
        self.assertEqual(ml.verfuegbar_ab(ms[0]), jetzt)

    def test_atom(self):
        ms = sa.rss_parsen(ATOM_BEISPIEL, abgerufen=ml.zeit_utc("2026-11-19T15:00:00Z"))
        self.assertEqual(ms[0].veroeffentlicht.hour, 12)          # +01:00 -> UTC
        self.assertEqual(ms[0].aktualisiert.hour, 14)


class Textwerkzeuge(unittest.TestCase):
    def test_zahlen_deutsch_und_englisch(self):
        self.assertEqual(zahlen("um 0,25 Prozentpunkte, 1.500 Stellen, 2,5 Mrd. im Jahr 2026", "de"), {0.25, 1500.0, 2.5})
        self.assertEqual(zahlen("by 0.25 points, 1,500 jobs, 3.5bn in 2026", "en"), {0.25, 1500.0, 3.5})

    def test_normalisieren(self):
        self.assertEqual(normalisiere("Leitzins-Erhöhung: +0,25 %! Café"), "leitzins erhoehung 0,25 cafe")


if __name__ == "__main__":
    unittest.main()
