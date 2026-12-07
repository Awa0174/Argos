"""Tests für die Befehle von Prometheus, so wie sie in der Anleitung stehen."""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from Prometheus.__main__ import BEISPIEL, main


def befehl(*argumente):
    """Führt einen Befehl aus und liefert Rückgabewert, Ausgabe und Fehlerausgabe."""
    aus, fehler = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(aus), contextlib.redirect_stderr(fehler):
        code = main([str(argument) for argument in argumente])
    return code, aus.getvalue(), fehler.getvalue()


class BefehleTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        self.probe = self.ordner / "probe"
        # Kein Test darf je das wirkliche gemeinsame Register berühren.
        for stelle in (patch.dict(os.environ), patch("Mnemosyne.storage.RUNTIME", self.ordner / "daten")):
            stelle.start()
            self.addCleanup(stelle.stop)
        os.environ.pop("MNEMOSYNE_HOME", None)

    def karte(self, **aenderungen):
        """Die Übungskarte mit Änderungen als neue Datei."""
        inhalt = json.loads(BEISPIEL.read_text(encoding="utf-8"))
        inhalt.update(aenderungen)
        datei = self.ordner / "karte.json"
        datei.write_text(json.dumps(inhalt, ensure_ascii=False), encoding="utf-8")
        return datei

    def test_check_zeigt_eine_gueltige_karte_mit_hinweisen_und_speichert_nichts(self):
        code, aus, fehler = befehl("check", BEISPIEL)
        self.assertEqual((code, fehler), (0, ""))
        self.assertIn("PRO-UEB-0001, Fassung 1: gültig.", aus)
        self.assertIn("Behauptungen: 2 (1 bestätigt, 1 Entwurf, 0 verworfen)", aus)
        self.assertIn("  - C02: noch nicht von einem Menschen bestätigt (Entwurf).", aus)
        self.assertIn("Es wurde nichts gespeichert.", aus)
        code, aus, _ = befehl("check", BEISPIEL, "--json")
        ergebnis = json.loads(aus)
        self.assertEqual((code, ergebnis["valid"], ergebnis["locator"]), (0, True, "urn:argos:uebung:PRO-UEB-0001"))
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_check_nennt_alle_fehler_und_endet_mit_rueckgabewert_zwei(self):
        code, aus, fehler = befehl("check", self.karte(year="2020", edition="heft"))
        self.assertEqual((code, aus), (2, ""))
        self.assertTrue(fehler.startswith("Prometheus: Die Karte hat 2 Fehler:\n"), fehler)
        self.assertIn("  - year: muss ein Jahr zwischen", fehler)
        self.assertIn("  - edition: erlaubt ist nur:", fehler)
        code, _, fehler = befehl("check", self.ordner / "fehlt.json")
        self.assertEqual(code, 2)
        self.assertIn("Prometheus: Die Kartendatei", fehler)
        (self.ordner / "kaputt.json").write_text('{"id": "x",}', encoding="utf-8")
        code, _, fehler = befehl("check", self.ordner / "kaputt.json")
        self.assertEqual(code, 2)
        self.assertRegex(fehler, r"kein gültiges JSON \(Zeile 1, Spalte 1[12]\)")     # je nach Python-Version

    def test_demo_speichert_die_uebungskarte_einmal(self):
        code, aus, fehler = befehl("demo", "--home", self.probe)
        self.assertEqual((code, fehler), (0, ""))
        erst = json.loads(aus)
        self.assertEqual((erst["status"], erst["id"], erst["profile"]), ("created", "PRO-UEB-0001", "fixture"))
        self.assertEqual(Path(erst["register"]), self.probe)
        noch = json.loads(befehl("demo", "--home", self.probe)[1])
        self.assertEqual((noch["status"], noch["publication_ref"]), ("unchanged", erst["publication_ref"]))
        code, aus, _ = befehl("demo")                                  # ohne Ordner: das gemeinsame Übungsregister
        self.assertEqual((code, Path(json.loads(aus)["register"])), (0, self.ordner / "daten" / "pilot"))

    def test_add_speichert_und_jede_ablehnung_ist_eine_zeile_mit_rueckgabewert_zwei(self):
        code, aus, _ = befehl("add", BEISPIEL, "--home", self.probe)
        self.assertEqual((code, json.loads(aus)["status"]), (0, "created"))
        code, aus, fehler = befehl("add", self.karte(year=2021), "--home", self.probe)
        self.assertEqual((code, aus), (2, ""))
        self.assertTrue(fehler.startswith("Prometheus: Fassung 1 von PRO-UEB-0001 ist im Übungsregister schon"), fehler)
        code, _, fehler = befehl("add", BEISPIEL, "--forschung")
        self.assertEqual(code, 2)
        self.assertIn("Eine erfundene Übungskarte gehört nicht ins Forschungsregister", fehler)
        code, _, fehler = befehl("add", self.karte(abstract="x"), "--home", self.ordner / "neu")
        self.assertEqual(code, 2)
        self.assertIn("Prometheus: Die Karte hat einen Fehler:", fehler)
        self.assertFalse((self.ordner / "neu").exists())

    def test_abgekuerzte_schalter_gibt_es_nicht(self):
        """Sonst schriebe "add DATEI --f" dauerhaft ins Forschungsregister."""
        for argumente in (("add", BEISPIEL, "--f"), ("check", BEISPIEL, "--j"), ("list", "--forsch"),
                          ("show", "PRO-UEB-0001", "--forsch"), ("demo", "--ho", self.probe)):
            with self.assertRaises(SystemExit) as ende, contextlib.redirect_stderr(io.StringIO()):
                main([str(argument) for argument in argumente])
            self.assertEqual(ende.exception.code, 2)
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_json_bleibt_auch_in_einem_fenster_ohne_utf8_unverfaelscht(self):
        """Ein umgeleitetes Windows-Fenster kennt nicht jedes Zeichen. Der Inhalt darf dabei nie zu "?" werden."""
        titel = "Ľuboš und Łukasz: σ ≥ 2"
        roh = io.BytesIO()
        fenster = io.TextIOWrapper(roh, encoding="cp1252")
        with contextlib.redirect_stdout(fenster):
            self.assertEqual(main(["check", str(self.karte(title=titel)), "--json"]), 0)
            fenster.flush()
        text = roh.getvalue().decode("cp1252")
        self.assertNotIn("?", text)
        self.assertEqual(json.loads(text)["title"], titel)
        self.assertEqual(json.loads(befehl("check", self.karte(title=titel), "--json")[1])["title"], titel)
        self.assertIn(titel, befehl("check", self.karte(title=titel), "--json")[1])       # UTF-8 bleibt lesbar
        self.assertEqual(befehl("add", self.karte(title=titel), "--home", self.probe)[0], 0)
        roh = io.BytesIO()
        fenster = io.TextIOWrapper(roh, encoding="cp1252")
        with contextlib.redirect_stdout(fenster):
            self.assertEqual(main(["show", "PRO-UEB-0001", "--karte", "--home", str(self.probe)]), 0)
            fenster.flush()
        self.assertEqual(json.loads(roh.getvalue().decode("cp1252"))["title"], titel)

    def test_ein_gesperrtes_register_wird_verstaendlich_gemeldet(self):
        import sqlite3

        with patch("Prometheus.integration.aufnehmen", side_effect=sqlite3.OperationalError("database is locked")):
            code, _, fehler = befehl("demo", "--home", self.probe)
        self.assertEqual(code, 2)
        self.assertIn("Prometheus: Das Register lässt sich gerade nicht lesen oder schreiben", fehler)

    def test_list_und_show_lesen_nur_und_legen_nichts_an(self):
        code, aus, fehler = befehl("list", "--home", self.probe)
        self.assertEqual((code, fehler), (0, ""))
        self.assertIn("Das Übungsregister gibt es noch nicht", aus)
        self.assertEqual(json.loads(befehl("list", "--home", self.probe, "--json")[1])["karten"], [])
        code, _, fehler = befehl("show", "PRO-UEB-0001", "--home", self.probe)
        self.assertEqual(code, 2)
        self.assertIn("PRO-UEB-0001 ist im Übungsregister", fehler)
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_list_und_show_zeigen_gespeicherte_karten_auf_deutsch(self):
        befehl("demo", "--home", self.probe)
        code, aus, _ = befehl("list", "--home", self.probe)
        self.assertEqual(code, 0)
        self.assertIn("1 Literaturkarte im Übungsregister", aus)
        self.assertIn("PRO-UEB-0001  Fassung 1  2020  A. Muster: Ein erfundener Artikel zum Üben", aus)
        self.assertIn("[Behauptungen: 2 (1 bestätigt, 1 Entwurf, 0 verworfen)]", aus)
        code, aus, _ = befehl("show", "PRO-UEB-0001", "--home", self.probe)
        self.assertEqual(code, 0)
        for stueck in ("PRO-UEB-0001, Fassung 1 von 1 (Übungsregister)", "Fundort:      urn:argos:uebung:PRO-UEB-0001",
                       "Nachgerechnet: nein (Stufe 1 rechnet nichts nach)", "PRO-UEB-0001-C01  [bestätigt]  empirical",
                       "Fundstelle:            Seite 12, Tabelle 3", "Mehrertrag pro Jahr = 2.5 Prozentpunkte",
                       "Zeitraum der Autoren:  1990 bis 2015", "Handelskosten:         ohne Handelskosten",
                       "Geprüft:               Argos Pruefung am 2026-12-07", "PRO-UEB-0001-C02  [Entwurf]  empirical",
                       "Zeitraum der Autoren:  nicht berichtet", "  - C02: Handelskosten nicht berichtet."):
            self.assertIn(stueck, aus)
        # Wer das Forschungsregister meint, bekommt nicht stillschweigend das Übungsregister gezeigt.
        code, _, fehler = befehl("list", "--forschung", "--home", self.probe)
        self.assertEqual(code, 2)
        self.assertIn("liegt ein Übungsregister, kein Forschungsregister", fehler)
        self.assertEqual(befehl("show", "PRO-UEB-0001", "--forschung", "--home", self.probe)[0], 2)

    def test_list_in_einem_register_ohne_karten(self):
        from Mnemosyne.core import Actor
        from Mnemosyne.registry import Registry

        Registry(self.ordner / "daten" / "archiv", Actor("test.operator", "operator")).initialize("research")
        code, aus, _ = befehl("list", "--forschung")
        self.assertEqual(code, 0)
        self.assertIn("Noch keine Literaturkarten im Forschungsregister", aus)

    def test_show_gibt_jede_fassung_als_kartendatei_zurueck(self):
        befehl("demo", "--home", self.probe)
        zweite = json.loads(BEISPIEL.read_text(encoding="utf-8"))
        zweite.update(version=2, change_note="Jahr des erfundenen Artikels berichtigt.", year=2021)
        datei = self.ordner / "zweite.json"
        datei.write_text(json.dumps(zweite, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(json.loads(befehl("add", datei, "--home", self.probe)[1])["status"], "versioned")
        aus = befehl("show", "PRO-UEB-0001", "--home", self.probe)[1]
        self.assertIn("PRO-UEB-0001, Fassung 2 von 2", aus)
        self.assertIn("Änderung:     Jahr des erfundenen Artikels berichtigt.", aus)
        self.assertIn("PRO-UEB-0001, Fassung 1 von 2", befehl("show", "PRO-UEB-0001", "--version", 1, "--home",
                                                              self.probe)[1])
        eintrag = json.loads(befehl("show", "PRO-UEB-0001", "--version", 1, "--json", "--home", self.probe)[1])
        self.assertEqual((eintrag["version"], eintrag["latest_version"], eintrag["body"]["year"]), (1, 2, 2020))
        # Die alte Fassung kommt als gültige Kartendatei zurück, in UTF-8, und überschreibt nichts.
        ziel = self.ordner / "fassung1.json"
        code, aus, _ = befehl("show", "PRO-UEB-0001", "--version", 1, "--karte", "--output", ziel, "--home", self.probe)
        self.assertEqual(code, 0)
        self.assertEqual(befehl("check", ziel)[0], 0)
        self.assertEqual(json.loads(befehl("add", ziel, "--home", self.probe)[1])["status"], "unchanged")
        self.assertEqual(json.loads(befehl("show", "PRO-UEB-0001", "--karte", "--home", self.probe)[1])["version"], 2)
        code, _, fehler = befehl("show", "PRO-UEB-0001", "--karte", "--output", ziel, "--home", self.probe)
        self.assertEqual(code, 2)
        self.assertIn("gibt es schon", fehler)
        code, _, fehler = befehl("show", "PRO-UEB-0001", "--version", 3, "--home", self.probe)
        self.assertEqual(code, 2)
        self.assertIn("Von PRO-UEB-0001 gibt es hier die Fassungen 1 bis 2.", fehler)
        self.assertEqual(befehl("show", "PRO-UEB-0001", "--output", ziel, "--home", self.probe)[0], 2)
        code, _, fehler = befehl("show", "PRO-UEB-0001", "--karte", "--output", self.ordner / "fehlt" / "x.json",
                                 "--home", self.probe)
        self.assertEqual(code, 2)
        self.assertIn("Prometheus: Eine Datei oder ein Ordner lässt sich nicht lesen oder schreiben", fehler)

    def test_show_nennt_die_fundstelle_in_fester_reihenfolge(self):
        from Prometheus.tests.test_karte import echte_karte

        karte = echte_karte()
        karte["claims"][0]["source_locations"] = [{"note": "Zählung der Autorenfassung", "equation": "2",
                                                   "section": "4", "page_label": "12"}]
        datei = self.ordner / "echt.json"
        datei.write_text(json.dumps(karte, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(befehl("add", datei, "--home", self.probe)[0], 0)
        aus = befehl("show", "PRO-PUB-0007", "--home", self.probe)[1]
        self.assertIn("Fundstelle:            Seite 12, Abschnitt 4, Gleichung 2, Anmerkung Zählung der Autorenfassung", aus)


if __name__ == "__main__":
    unittest.main()
