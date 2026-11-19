"""
Tests fuer klassifikation.py (Idee 42). Laufen ohne Internet.
Start:  python -m unittest nachrichten.test_klassifikation -v

Ehrlicher Hinweis: Die Beispiel-Schlagzeilen unten sind selbst geschrieben, angelehnt an typische
Meldungen. Sie zeigen, dass die Regeln grundsaetzlich funktionieren - wie gut sie auf echten
GDELT-Titeln sind, musst du mit eigenen, von Hand eingeordneten Beispielen messen (bewerte()).
"""
import unittest

from nachrichten import klassifikation as kl
from nachrichten.meldung import Meldung

BEISPIELE = [
    ("Fed hebt Leitzins um 0,25 Prozentpunkte an", "zinspolitik"),
    ("EZB senkt die Zinsen zum dritten Mal in Folge", "zinspolitik"),
    ("Fed leaves interest rates unchanged, signals cuts later this year", "zinspolitik"),
    ("Powell: FOMC sees no rush to cut rates", "zinspolitik"),
    ("Bank of England holds rates as inflation eases", "zinspolitik"),
    ("US consumer prices rise 3.2% in October, CPI above forecast", "inflation_konjunktur"),
    ("Inflation in Deutschland sinkt auf 2,1 Prozent", "inflation_konjunktur"),
    ("Nonfarm payrolls beat expectations as unemployment rate falls", "inflation_konjunktur"),
    ("Deutsche Wirtschaft rutscht in die Rezession", "inflation_konjunktur"),
    ("Microsoft agrees to buy gaming company in $20bn deal", "uebernahme"),
    ("Siemens uebernimmt US-Softwarefirma fuer 10 Milliarden Dollar", "uebernahme"),
    ("Pfizer completes acquisition of biotech firm", "uebernahme"),
    ("Fusion von zwei Grossbanken geplatzt", "uebernahme"),
    ("Retailer files for Chapter 11 bankruptcy protection", "insolvenz"),
    ("Modehaendler meldet Insolvenz an", "insolvenz"),
    ("Immobilienkonzern ist zahlungsunfaehig", "insolvenz"),
    ("Apple quarterly earnings beat estimates on strong iPhone sales", "quartalszahlen"),
    ("SAP legt Quartalszahlen vor: Umsatz steigt um 9 Prozent", "quartalszahlen"),
    ("Tesla misses estimates as revenue falls", "quartalszahlen"),
    ("Chiphersteller senkt Prognose fuer das Gesamtjahr", "prognose"),
    ("Company cuts forecast, shares tumble", "prognose"),
    ("BASF veroeffentlicht Gewinnwarnung", "prognose"),
    ("Russian missile strike hits energy infrastructure", "konflikt"),
    ("Israel und Hamas vereinbaren Waffenruhe", "konflikt"),
    ("Troops mass at border as tensions escalate", "konflikt"),
    ("EU verhaengt neue Sanktionen gegen Russland", "sanktionen_handel"),
    ("US imposes 25% tariffs on steel imports", "sanktionen_handel"),
    ("Strafzoelle auf chinesische E-Autos beschlossen", "sanktionen_handel"),
    ("New export controls on advanced chips to China", "sanktionen_handel"),
    ("Kartellamt verhaengt Bussgeld gegen Lebensmittelhaendler", "regulierung_recht"),
    ("Google loses antitrust lawsuit", "regulierung_recht"),
    ("Oil prices jump after OPEC+ agrees output cut", "rohstoffe_energie"),
    ("Goldpreis steigt auf Rekordhoch von 2.700 Dollar je Feinunze", "rohstoffe_energie"),
    ("Brent crude falls below $70 a barrel", "rohstoffe_energie"),
    ("Erdgaspreis in Europa steigt kraeftig", "rohstoffe_energie"),
    ("Volkswagen-Vorstandschef tritt zurueck", "management"),
    ("CEO steps down after accounting scandal", "management"),
    ("Schweres Erdbeben erschuettert Japan", "katastrophe"),
    ("Hurricane forces refineries to shut on Gulf Coast", "katastrophe"),
    ("Apple announces $110 billion share buyback", "kapitalmassnahme"),
    ("Allianz plant Aktienrueckkauf und hoehere Dividende", "kapitalmassnahme"),
    ("Wetter am Wochenende: sonnig und mild", kl.UNKLAR),
    ("Fussball: Bayern gewinnt gegen Dortmund", kl.UNKLAR),
]


class Regeln(unittest.TestCase):
    def test_beispiele_mindestens_90_prozent(self):
        vorhersage = [kl.klassifiziere_text(t).haupt for t, _ in BEISPIELE]
        wahrheit = [k for _, k in BEISPIELE]
        falsch = [(t, v, w) for (t, w), v in zip(BEISPIELE, vorhersage) if v != w]
        quote = 1 - len(falsch) / len(BEISPIELE)
        self.assertGreaterEqual(quote, 0.9, f"Falsch eingeordnet: {falsch}")
        tab = kl.bewerte(vorhersage, wahrheit)
        self.assertAlmostEqual(tab.loc["gesamt", "genauigkeit"], round(quote, 3), places=3)

    def test_titel_zaehlt_doppelt_und_schwacher_begriff_allein_reicht_nicht(self):
        self.assertEqual(kl.klassifiziere_text("Neues vom Tage", "Ein Gericht tagt.").haupt, kl.UNKLAR)
        self.assertEqual(kl.klassifiziere_text("Gericht entscheidet").haupt, "regulierung_recht")

    def test_mehrere_kategorien(self):
        e = kl.klassifiziere_text("Oil jumps after missile strike on refinery")
        self.assertEqual(set(e.kategorien), {"rohstoffe_energie", "konflikt"})
        self.assertGreater(e.sicherheit, 0)
        self.assertLessEqual(e.sicherheit, 1)

    def test_verneinung_aendert_thema_nicht(self):
        self.assertEqual(kl.klassifiziere_text("Keine Zinserhoehung durch die EZB").haupt, "zinspolitik")

    def test_umlaute_und_woertteile(self):
        self.assertEqual(kl.klassifiziere_text("Leitzinserhöhung überrascht Märkte").haupt, "zinspolitik")

    def test_tabelle(self):
        ms = [Meldung(titel=t, quelle="x.com", veroeffentlicht="2026-11-19T10:00:00Z") for t, _ in BEISPIELE[:3]]
        tab = kl.klassifiziere_alle(ms)
        self.assertEqual(list(tab["kategorie"]), ["zinspolitik"] * 3)


class Lernen(unittest.TestCase):
    def test_naive_bayes_lernt_einfache_unterscheidung(self):
        zins = ["central bank raises rates", "rate decision by the central bank", "bank lifts rates again",
                "rates held by central bank", "central bank cuts rates"] * 4
        gold = ["gold price climbs", "gold hits record price", "price of gold falls", "gold demand rises",
                "gold ounce price jumps"] * 4
        texte, kats = zins + gold, ["zins"] * 20 + ["gold"] * 20
        modell = kl.LernenderKlassifikator().lerne(texte, kats)
        self.assertEqual(modell.vorhersage(["the central bank may cut rates", "gold record"]), ["zins", "gold"])
        p = modell.wahrscheinlichkeiten("gold")
        self.assertAlmostEqual(sum(p.values()), 1.0)
        self.assertGreaterEqual(kl.kreuzvalidierung(texte, kats).loc["gesamt", "genauigkeit"], 0.95)

    def test_ohne_lernen_fehler(self):
        with self.assertRaises(RuntimeError):
            kl.LernenderKlassifikator().vorhersage(["x"])

    def test_bewerte_rechnet_richtig(self):
        tab = kl.bewerte(["a", "a", "b", "b"], ["a", "b", "b", "b"])
        self.assertAlmostEqual(tab.loc["a", "genauigkeit"], 0.5)
        self.assertAlmostEqual(tab.loc["b", "trefferquote"], 2 / 3, places=3)


if __name__ == "__main__":
    unittest.main()
