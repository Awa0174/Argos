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

    def test_ein_gesperrtes_register_wird_verstaendlich_gemeldet(self):
        import sqlite3

        with patch("Prometheus.integration.aufnehmen", side_effect=sqlite3.OperationalError("database is locked")):
            code, _, fehler = befehl("demo", "--home", self.probe)
        self.assertEqual(code, 2)
        self.assertIn("Prometheus: Das Register lässt sich gerade nicht lesen oder schreiben", fehler)


if __name__ == "__main__":
    unittest.main()
