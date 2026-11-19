"""
Tests fuer unabhaengigkeit.py (Idee 44) und neuigkeit.py (Idee 48). Laufen ohne Internet.
Start:  python -m unittest nachrichten.test_unabhaengigkeit_neuigkeit -v
"""
import unittest

from nachrichten import neuigkeit as ne
from nachrichten import unabhaengigkeit as un
from nachrichten.meldung import Meldung

T = "The Federal Reserve raised its benchmark interest rate by 0.25 percentage points to 5.5 percent on Wednesday."


def m(titel, quelle, zeit, text="", sprache="en"):
    return Meldung(titel=titel, quelle=quelle, veroeffentlicht=zeit, text=text, sprache=sprache)


def fed_geschichte():
    return [
        m("Fed raises rates", "reuters.com", "2026-11-19T19:00:00Z", T),                       # Agentur selbst
        m("Fed raises rates", "yahoo.com", "2026-11-19T19:05:00Z", "(Reuters) " + T),           # Kopie
        m("Fed hikes interest rate again", "cnbc.com", "2026-11-19T19:20:00Z",
          "The Fed raised the interest rate to 5.5 percent, Reuters reported."),                # nennt Agentur
        m("Fed raises rate; Powell warns", "zeitung-a.com", "2026-11-19T19:40:00Z",
          'The Federal Reserve raised its interest rate. "We are prepared to raise rates further if '
          'appropriate", Powell said. Mortgage rates rose to 7.8 percent.'),                    # eigene Belege
        m("Fed lifts its interest rate", "blog-b.com", "2026-11-19T20:00:00Z",
          "The Federal Reserve lifted its interest rate on Wednesday."),                        # nacherzaehlt
        m("Gold hits record high", "kitco.com", "2026-11-19T19:30:00Z", "Gold rose to 2,700 dollars an ounce."),
    ]


class Unabhaengigkeit(unittest.TestCase):
    def setUp(self):
        self.ms = fed_geschichte()
        self.tab = un.analysiere_unabhaengigkeit(self.ms).set_index("id")

    def status(self, i):
        return self.tab.loc[self.ms[i].id, "status"]

    def test_geschichten(self):
        g = un.finde_geschichten(self.ms).set_index("id")["geschichte"]
        fed = {g[x.id] for x in self.ms[:5]}
        self.assertEqual(fed, {self.ms[0].id})
        self.assertEqual(g[self.ms[5].id], self.ms[5].id)

    def test_status(self):
        self.assertEqual([self.status(i) for i in range(4)], ["erstmeldung", "kopie", "agentur", "eigene_belege"])
        # Kurzer Satz aus denselben Wendungen: Kopie oder Nacherzaehlung - in beiden Faellen abhaengig
        self.assertIn(self.status(4), {"kopie", "nacherzaehlung"})
        self.assertFalse(self.tab.loc[self.ms[4].id, "unabhaengig"])

    def test_wurzeln_und_unabhaengige_quellen(self):
        self.assertEqual(self.tab.loc[self.ms[1].id, "wurzel"], "agentur:reuters")
        self.assertEqual(self.tab.loc[self.ms[2].id, "wurzel"], "agentur:reuters")
        ueb = un.geschichten_uebersicht(self.tab.reset_index())
        self.assertEqual(ueb.loc[self.ms[0].id, "meldungen"], 5)
        self.assertEqual(ueb.loc[self.ms[0].id, "unabhaengige_quellen"], 2)      # Reuters + eigene Recherche
        self.assertEqual(ueb.loc[self.ms[5].id, "unabhaengige_quellen"], 1)

    def test_agentur_erkennung(self):
        self.assertEqual(un.zitierte_agenturen(m("x", "a.com", "2026-11-19T10:00:00Z", "Berlin (dpa) - Die ...")), {"dpa"})
        self.assertEqual(un.zitierte_agenturen(self.ms[0]), set())          # Reuters nennt sich selbst

    def test_ergebnis_haengt_nicht_von_spaeteren_meldungen_ab(self):
        voll = un.finde_geschichten(self.ms).set_index("id")["geschichte"]
        frueh = [x for x in self.ms if x.veroeffentlicht.minute <= 20 and x.veroeffentlicht.hour == 19]
        teil = un.finde_geschichten(frueh).set_index("id")["geschichte"]
        for i in teil.index:
            self.assertEqual(teil[i], voll[i])

    def test_unbekannte_geschichte_ohne_agentur_hat_eigene_wurzel(self):
        x = m("Local factory closes", "lokal.de", "2026-11-19T10:00:00Z", "The plant closes.")
        tab = un.analysiere_unabhaengigkeit([x])
        self.assertEqual(tab.loc[0, "wurzel"], x.id)


class Neuigkeit(unittest.TestCase):
    def setUp(self):
        self.ms = [
            m("Fed could raise rates in December", "a.com", "2026-11-10T10:00:00Z"),
            m("Fed may raise rates in December, officials say", "b.com", "2026-11-12T10:00:00Z"),
            m("US inflation rises to 3.2 percent", "c.com", "2026-11-13T13:30:00Z"),
            m("US inflation rises to 3.2 percent", "c2.com", "2026-11-13T13:40:00Z"),
            m("Fed raises rates by 0.25 points", "d.com", "2026-12-10T19:00:00Z"),
        ]
        self.tab = ne.bewerte_neuigkeit(self.ms).set_index("id")

    def wert(self, i):
        return self.tab.loc[self.ms[i].id, "neuigkeit"]

    def test_erste_meldung_ist_neu(self):
        self.assertEqual(self.wert(0), 1.0)

    def test_wiederholung_ist_wenig_neu(self):
        self.assertLess(self.wert(1), 0.5)
        self.assertEqual(self.tab.loc[self.ms[1].id, "aehnlichste_id"], self.ms[0].id)

    def test_wortgleiche_kopie_ist_null(self):
        self.assertEqual(self.wert(3), 0.0)

    def test_ausserhalb_des_fensters_wieder_neu(self):
        self.assertGreater(self.wert(4), 0.8)          # Ankuendigung liegt > 7 Tage zurueck

    def test_gleichzeitige_meldungen_sind_beide_neu(self):
        a = m("Oil jumps after OPEC cut", "a.com", "2026-11-19T10:00:00Z")
        b = m("Oil jumps after OPEC cut", "b.com", "2026-11-19T10:00:00Z")
        tab = ne.bewerte_neuigkeit([a, b])
        self.assertTrue((tab["neuigkeit"] == 1.0).all())

    def test_kein_blick_in_die_zukunft(self):
        teil = ne.bewerte_neuigkeit(self.ms[:3]).set_index("id")
        for i in teil.index:
            self.assertEqual(teil.loc[i, "neuigkeit"], self.tab.loc[i, "neuigkeit"])


if __name__ == "__main__":
    unittest.main()
