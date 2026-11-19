"""
Tests fuer geopolitik/grundlagen.py (Zeitlogik, Ereignisse, Verknuepfungen).
Start aus dem Ordner trading_ki:  python -m unittest geopolitik.test_grundlagen -v
"""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from geopolitik import grundlagen as g

T = pd.Timestamp
# Mo 07.04.2025 bis Fr 11.04.2025, dann Mo 14.04. (Wochenende dazwischen)
HANDELSTAGE = pd.DatetimeIndex(["2025-04-07", "2025-04-08", "2025-04-09", "2025-04-10",
                                "2025-04-11", "2025-04-14"])


class TestZeitlogik(unittest.TestCase):
    def test_vor_und_nach_boersenschluss(self):
        # 13:00 UTC = 09:00 New York (Sommerzeit) -> gleicher Tag
        # 21:00 UTC = 17:00 New York -> naechster Handelstag
        tage = g.handelstag_fuer(["2025-04-08 13:00", "2025-04-08 21:00"], HANDELSTAGE)
        self.assertEqual(list(tage), [T("2025-04-08"), T("2025-04-09")])

    def test_genau_16_uhr_zaehlt_als_nach_schluss(self):
        tage = g.handelstag_fuer(["2025-04-08 20:00"], HANDELSTAGE)         # 16:00 New York
        self.assertEqual(tage[0], T("2025-04-09"))

    def test_wochenende_und_unbekannte_uhrzeit(self):
        self.assertEqual(g.handelstag_fuer(["2025-04-12 10:00"], HANDELSTAGE)[0], T("2025-04-14"))
        # nur Datum bekannt: vorsichtig der naechste Handelstag, auch wenn es ein Handelstag war
        self.assertEqual(g.handelstag_fuer(["2025-04-08"], HANDELSTAGE, uhrzeit_bekannt=False)[0],
                         T("2025-04-09"))

    def test_zeitzone_wird_beachtet(self):
        # 15:30 Berlin (Sommerzeit) = 09:30 New York -> gleicher Tag
        t = pd.Timestamp("2025-04-08 15:30", tz="Europe/Berlin")
        self.assertEqual(g.handelstag_fuer([t], HANDELSTAGE)[0], T("2025-04-08"))

    def test_nach_letztem_handelstag_nat(self):
        self.assertTrue(pd.isna(g.handelstag_fuer(["2025-04-14 21:00"], HANDELSTAGE)[0]))

    def test_ereignis_vor_der_liste_faellt_weg(self):
        tage = g.handelstag_fuer(["2025-04-03 13:00", "2025-04-04 13:00", "2025-04-04 21:00",
                                  "2025-04-05 10:00"], HANDELSTAGE)
        self.assertTrue(pd.isna(tage[0]) and pd.isna(tage[1]))       # Do/Fr vor Boersenschluss
        self.assertEqual(list(tage[2:]), [T("2025-04-07")] * 2)        # Fr Abend, Samstag -> Montag

    def test_zustand_vor_der_liste_gilt_weiter(self):
        werte = pd.Series([1.0, 2.0], index=["2025-03-20 13:00", "2025-04-09 21:00"])
        s = g.zustand_auf_handelstage(werte, HANDELSTAGE)
        self.assertEqual(s.tolist(), [1.0, 1.0, 1.0, 2.0, 2.0, 2.0])
        self.assertTrue(g.zustand_auf_handelstage(pd.Series([1.0], index=["2025-04-10 21:00"]),
                                                  HANDELSTAGE).iloc[:4].isna().all())

    def test_auf_handelstage_summiert(self):
        werte = pd.Series([0.5, 0.25, 1.0], index=["2025-04-08 13:00", "2025-04-08 14:00", "2025-04-12 09:00"])
        s = g.auf_handelstage(werte, HANDELSTAGE)
        self.assertEqual(s[T("2025-04-08")], 0.75)
        self.assertEqual(s[T("2025-04-14")], 1.0)
        self.assertEqual(s[T("2025-04-07")], 0.0)


EREIGNIS_CSV = """id,zeitpunkt,art,titel,akteur,ziel,rohstoffe,staerke,primaerquelle
e1,2025-04-02 20:15,zoll,Neue Zoelle,US,CN;EU,,0.9,ja
e2,2025-04-04,exportkontrolle,Seltene Erden,CN,US,Dysprosium;Terbium,0.6,
"""


class TestEreignisse(unittest.TestCase):
    def schreibe(self, inhalt: str) -> Path:
        d = Path(tempfile.mkdtemp())
        (d / "e.csv").write_text(inhalt, encoding="utf-8")
        return d / "e.csv"

    def test_laden(self):
        e = g.lade_ereignisse(self.schreibe(EREIGNIS_CSV))
        self.assertEqual([x.id for x in e], ["e1", "e2"])
        self.assertEqual(e[0].ziel, ["CN", "EU"])
        self.assertTrue(e[0].primaerquelle and e[0].uhrzeit_bekannt)
        self.assertFalse(e[1].uhrzeit_bekannt)
        self.assertEqual(e[1].rohstoffe, ["Dysprosium", "Terbium"])
        self.assertEqual(str(e[0].zeitpunkt.tz), "UTC")

    def test_fehler_mit_zeilennummer(self):
        kaputt = EREIGNIS_CSV + "e3,2025-04-05,putsch,Falsche Art,,,,0.5,\ne1,2025-04-06,zoll,doppelt,,,,2,\n"
        with self.assertRaises(ValueError) as f:
            g.lade_ereignisse(self.schreibe(kaputt))
        self.assertIn("Zeile 4", str(f.exception))          # unbekannte Art
        self.assertIn("Zeile 5", str(f.exception))          # doppelte id

    def test_staerke_ausserhalb_bereich(self):
        with self.assertRaises(ValueError):
            g.Ereignis("x", "2025-01-01", "zoll", "t", staerke=3)

    def test_ereignis_reihe(self):
        e = g.lade_ereignisse(self.schreibe(EREIGNIS_CSV))
        tage = pd.DatetimeIndex(["2025-04-02", "2025-04-03", "2025-04-04", "2025-04-07"])
        s = g.ereignis_reihe(e, tage)
        # e1 um 20:15 UTC = 16:15 New York -> erst 03.04.; e2 nur Datum (Freitag) -> Montag 07.04.
        self.assertEqual(s.tolist(), [0.0, 0.9, 0.0, 0.6])
        self.assertEqual(g.ereignis_reihe(e, tage, art="zoll").sum(), 0.9)


class TestNachrichtenSchnittstelle(unittest.TestCase):
    def test_art_erkennen(self):
        self.assertEqual(g.art_erkennen("USA erhöhen Importzölle auf Stahl"), "zoll")
        self.assertEqual(g.art_erkennen("EU beschließt neues Sanktionspaket"), "sanktion")
        self.assertEqual(g.art_erkennen("China tightens export controls on gallium"), "exportkontrolle")
        self.assertEqual(g.art_erkennen("Tanker attacked in the Red Sea"), "engpass")
        self.assertEqual(g.art_erkennen("Weather warning for Berlin"), "sonstiges")    # 'war' in warning
        self.assertEqual(g.art_erkennen("Große Auswahl an Äpfeln"), "sonstiges")       # 'wahl' in Auswahl

    def test_aus_nachrichten_nimmt_erstveroeffentlichung(self):
        m = pd.DataFrame({"zeitpunkt": ["2025-04-09 12:00", "2025-04-09 13:00"],
                          "erstveroeffentlichung": ["2025-04-08 09:00", "2025-04-09 13:00"],
                          "titel": ["New tariffs on steel", "Football results"],
                          "quelle": ["Agentur", "Sport"]})
        e = g.aus_nachrichten(m)
        self.assertEqual(len(e), 1)                          # Sport faellt raus
        self.assertEqual(e[0].art, "zoll")
        self.assertEqual(e[0].zeitpunkt, T("2025-04-08 09:00", tz="UTC"))

    def test_vorklassifiziert(self):
        m = pd.DataFrame({"zeitpunkt": ["2025-04-09 12:00"], "titel": ["Irgendwas"], "kategorie": ["wahl"]})
        self.assertEqual(g.aus_nachrichten(m, art_spalte="kategorie")[0].art, "wahl")


class TestVerknuepfungen(unittest.TestCase):
    def netz(self):
        return g.Verknuepfungen(pd.DataFrame([
            ("land", "CN", "rohstoff", "Gallium", 0.98),
            ("rohstoff", "Gallium", "branche", "Halbleiter", 0.5),
            ("land", "CN", "branche", "Halbleiter", 0.2),
            ("branche", "Halbleiter", "unternehmen", "FirmaX", 0.8),
            ("unternehmen", "FirmaX", "land", "CN", 0.3),        # Kreis zurueck nach CN
        ], columns=["von_typ", "von", "nach_typ", "nach", "gewicht"]))

    def test_staerkster_pfad(self):
        b = self.netz().betroffen("land", "CN").set_index("name")
        self.assertAlmostEqual(b.loc["Halbleiter", "betroffenheit"], 0.49)       # 0.98*0.5 > 0.2
        self.assertAlmostEqual(b.loc["FirmaX", "betroffenheit"], 0.392)
        self.assertNotIn("CN", b.index)                                           # Kreis ignoriert

    def test_mehrere_ausloeser_addieren(self):
        n = self.netz()
        n.hinzufuegen(pd.DataFrame([("land", "RU", "unternehmen", "FirmaX", 0.4)],
                                   columns=["von_typ", "von", "nach_typ", "nach", "gewicht"]))
        b = n.betroffen_von_vielen({("land", "CN"): 1.0, ("land", "RU"): 1.0}).set_index("name")
        self.assertAlmostEqual(b.loc["FirmaX", "betroffenheit"], 0.792)

    def test_gewicht_pruefen(self):
        with self.assertRaises(ValueError):
            g.Verknuepfungen(pd.DataFrame([("land", "CN", "rohstoff", "X", 1.5)],
                                          columns=["von_typ", "von", "nach_typ", "nach", "gewicht"]))


if __name__ == "__main__":
    unittest.main()
