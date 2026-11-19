"""
Tests fuer geopolitik/handel.py (Ideen 51 Zoelle, 52 Sanktionen, 53 Exportkontrollen).
Start aus dem Ordner trading_ki:  python -m unittest geopolitik.test_handel -v
"""
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from geopolitik import handel as h
from geopolitik.grundlagen import Verknuepfungen

BEISPIEL = Path(__file__).parent / "beispieldaten"
T = pd.Timestamp


def register(*zeilen):
    spalten = ["id", "angekuendigt", "wirksam_ab", "aufgehoben_ab", "art", "von", "gegen", "produkt",
               "satz", "schaerfe"]
    return h.lade_massnahmen(pd.DataFrame(zeilen, columns=spalten))


class TestRegister(unittest.TestCase):
    def test_beispieldatei_laedt(self):
        r = h.lade_massnahmen(BEISPIEL / "massnahmen.csv")
        self.assertGreaterEqual(len(r), 9)
        self.assertTrue(r["angekuendigt"].is_monotonic_increasing)

    def test_fehler_werden_gemeldet(self):
        with self.assertRaises(ValueError) as f:
            register(("a", "2025-01-01", "", "", "zoll", "US", "CN", "X", "", ""),           # Zoll ohne Satz
                     ("b", "2025-01-01", "2025-02-01", "2025-01-15", "sanktion", "US", "RU", "*", "", "0.5"))
        self.assertIn("Zeile 2", str(f.exception))
        self.assertIn("Zeile 3", str(f.exception))

    def test_angekuendigt_aber_noch_nicht_in_kraft(self):
        r = register(("a", "2025-03-03 21:30", "2025-04-01", "", "zoll", "US", "CN", "X", "25", ""))
        self.assertEqual(len(h.gueltige_massnahmen(r, "2025-03-02", nur_in_kraft=False)), 0)
        self.assertEqual(len(h.gueltige_massnahmen(r, "2025-03-03", nur_in_kraft=False)), 1)
        self.assertEqual(len(h.gueltige_massnahmen(r, "2025-03-31", nur_in_kraft=True)), 0)
        self.assertEqual(len(h.gueltige_massnahmen(r, "2025-04-01", nur_in_kraft=True)), 1)

    def test_neue_massnahmen_vorlauf(self):
        r = h.lade_massnahmen(BEISPIEL / "massnahmen.csv")
        neu = h.neue_massnahmen(r, "2025-06-01", "2025-06-30")
        self.assertEqual(sorted(neu["id"]), ["uebung_solar_2", "uebung_solar_3"])
        self.assertEqual(set(neu["vorlauf_tage"]), {21})

    def test_als_ereignisse(self):
        e = h.als_ereignisse(h.lade_massnahmen(BEISPIEL / "massnahmen.csv"))
        solar2 = next(x for x in e if x.id == "uebung_solar_2")
        self.assertEqual(solar2.art, "zoll")
        self.assertAlmostEqual(solar2.staerke, 1.0)           # 50 Prozentpunkte -> gedeckelt bei 1


class TestZoelle(unittest.TestCase):                           # 51
    def setUp(self):
        self.r = h.lade_massnahmen(BEISPIEL / "massnahmen.csv")
        self.importe = h.lade_importe(BEISPIEL / "importe.csv")

    def test_zoelle_addieren_und_aufheben(self):
        self.assertEqual(h.zusatzzoll(self.r, "US", "CN", "Solarmodule", "2025-03-31"), 0.0)
        self.assertEqual(h.zusatzzoll(self.r, "US", "CN", "Solarmodule", "2025-04-01"), 25.0)
        self.assertEqual(h.zusatzzoll(self.r, "US", "CN", "Solarmodule", "2025-07-01"), 60.0)   # 50 + 10, 25 aufgehoben
        self.assertEqual(h.zusatzzoll(self.r, "US", "VN", "Solarmodule", "2025-07-01"), 10.0)
        self.assertEqual(h.zusatzzoll(self.r, "US", h.INLAND, "Solarmodule", "2025-07-01"), 0.0)
        self.assertEqual(h.zusatzzoll(self.r, "EU", "CN", "Solarmodule", "2025-07-01"), 0.0)

    def test_gewinner_und_verlierer(self):
        w = h.zoll_wirkung(self.importe, self.r, "2025-07-01").set_index("lieferland")
        # Konkurrenz von CN: VN 0.25*10 + MY 0.20*10 + INLAND 0.25*0 = 4.5 / 0.70 = 6.43 -> Vorteil 6.43 - 60
        self.assertAlmostEqual(w.loc["CN", "relativer_vorteil"], 4.5 / 0.7 - 60)
        self.assertEqual(w.loc["CN", "rolle"], "Verlierer")
        self.assertEqual(w.loc["VN", "rolle"], "Gewinner")
        self.assertEqual(w.loc["INLAND", "rolle"], "Gewinner")
        self.assertAlmostEqual(w.loc["GESAMT", "aenderung"], 0.30 * 60 + 0.45 * 10)

    def test_firmen_ueber_netz(self):
        netz = Verknuepfungen.lade(BEISPIEL / "verknuepfungen.csv")
        gv = h.gewinner_verlierer(h.zoll_wirkung(self.importe, self.r, "2025-07-01"), netz)
        firmen = gv[gv["typ"] == "unternehmen"].set_index("name")["vorteil"]
        self.assertGreater(firmen["Beispiel Solar VN GmbH"], 0)
        self.assertLess(firmen["Beispiel Solar AG"], 0)                  # 70 % in CN
        self.assertEqual(gv.iloc[0]["name"], "INLAND")                    # groesster Gewinner zuerst

    def test_anteile_muessen_eins_ergeben(self):
        with self.assertRaises(ValueError):
            h.lade_importe(pd.DataFrame({"importeur": ["US", "US"], "produkt": ["X", "X"],
                                         "lieferland": ["CN", "VN"], "anteil": [0.5, 0.3]}))


class TestSanktionen(unittest.TestCase):                       # 52
    def test_betroffenheit(self):
        r = h.lade_massnahmen(BEISPIEL / "massnahmen.csv")
        netz = Verknuepfungen.lade(BEISPIEL / "verknuepfungen.csv")
        b = h.sanktions_betroffenheit(r, netz, "2025-02-01").set_index("name")
        self.assertAlmostEqual(b.loc["Palladium", "betroffenheit"], 0.6 * 0.40)
        self.assertAlmostEqual(b.loc["Beispiel Logistik AG", "betroffenheit"], 0.4)
        self.assertAlmostEqual(b.loc["Beispiel Handels AG", "betroffenheit"], 0.6 * 0.3)
        vorher = h.sanktions_betroffenheit(r, netz, "2025-01-14")
        self.assertNotIn("Beispiel Logistik AG", set(vorher["name"]))     # Listung erst am 15.01.

    def test_ofac_datei_und_aenderungen(self):
        d = Path(tempfile.mkdtemp())
        alt = ('36,"AEROCARIBBEAN AIRLINES",-0- ,"CUBA",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n'
               '173,"ANGLO-CARIBBEAN CO., LTD.",-0- ,"CUBA",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- \n')
        neu = alt + ('99001,"BEISPIEL TRADING LLC",-0- ,"RUSSIA-EO14024] [IRAN",-0- ,-0- ,-0- ,-0- ,-0- ,'
                     '-0- ,-0- ,"Erfunden."\n99002,"MUSTERMANN, Max","individual","DPRK3",-0- ,-0- ,-0- ,'
                     '-0- ,-0- ,-0- ,-0- ,-0- \n\x1a\n')
        (d / "alt.csv").write_text(alt, encoding="latin-1")
        (d / "neu.csv").write_text(neu, encoding="latin-1")
        a, n = h.lade_ofac_sdn(d / "alt.csv"), h.lade_ofac_sdn(d / "neu.csv")
        self.assertEqual(len(n), 4)
        self.assertEqual(n.loc[2, "laender"], ["IR", "RU"])
        self.assertEqual(n.loc[3, "typ"], "individual")
        aend = h.sdn_aenderungen(a, n)
        self.assertEqual(sorted(aend["neu"]["ent_num"]), [99001, 99002])
        self.assertEqual(len(aend["entfernt"]), 0)
        self.assertEqual(aend["je_land"]["KP"], 1)


class TestExportkontrollen(unittest.TestCase):                 # 53
    def test_hhi(self):
        self.assertAlmostEqual(h.hhi([1.0]), 10000)
        self.assertAlmostEqual(h.hhi([0.5, 0.5]), 5000)
        self.assertAlmostEqual(h.hhi([30, 30, 40]), 3400)      # wird auf Summe 1 gebracht

    def test_angebotsrisiko(self):
        r = h.lade_massnahmen(BEISPIEL / "massnahmen.csv")
        netz = Verknuepfungen.lade(BEISPIEL / "verknuepfungen.csv")
        vorher = h.angebotsrisiko(r, netz, "2023-07-02")
        self.assertNotIn("Gallium", set(vorher["produkt"]))
        a = h.angebotsrisiko(r, netz, "2023-07-03").set_index("produkt")       # Tag der Ankuendigung
        self.assertAlmostEqual(a.loc["Gallium", "betroffen"], 0.98 * 0.3)
        self.assertEqual(a.loc["Gallium", "stufe"], "mittel")
        welt = h.angebotsrisiko(r, netz, "2024-12-03").set_index("produkt")    # Verbot nur gegen US
        self.assertAlmostEqual(welt.loc["Gallium", "betroffen"], 0.98 * 0.3)
        us = h.angebotsrisiko(r, netz, "2024-12-03", kaeufer="US").set_index("produkt")
        self.assertAlmostEqual(us.loc["Gallium", "betroffen"], 0.98)
        self.assertEqual(us.loc["Gallium", "stufe"], "hoch")
        self.assertEqual(us.loc["Gallium", "groesster_rest"], "ANDERE")
        self.assertNotIn("Palladium", set(us.index))          # EU-Sanktion bindet keine US-Kaeufer
        b = welt
        self.assertAlmostEqual(b.loc["Palladium", "betroffen"], 0.40 * 0.6)   # EU-Sanktion gegen RU
        nur_export = h.angebotsrisiko(r, netz, "2024-12-03", arten=("exportkontrolle",))
        self.assertNotIn("Palladium", set(nur_export["produkt"]))

    def test_folgen_fuer_branchen(self):
        r = h.lade_massnahmen(BEISPIEL / "massnahmen.csv")
        netz = Verknuepfungen.lade(BEISPIEL / "verknuepfungen.csv")
        f = h.folgen_fuer_branchen(h.angebotsrisiko(r, netz, "2023-08-01"), netz).set_index("name")
        self.assertAlmostEqual(f.loc["Halbleiter", "betroffenheit"], 0.98 * 0.3 * 0.5)
        self.assertIn("Beispiel Chip AG", f.index)


if __name__ == "__main__":
    unittest.main()
