"""Tests fuer oekosystem_pruefen.py: der Befehl laeuft durch, findet Fehler und veraendert keinen Bestand."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import oekosystem_pruefen as op


class OekosystemPruefenTest(unittest.TestCase):
    def setUp(self):
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        self.ordner = Path(ordner.name)
        umgebung = patch.dict(os.environ, {"MNEMOSYNE_HOME": str(self.ordner / "register"),
                                           "AEGIS_REGISTRY": str(self.ordner / "aegis.sqlite3")})
        umgebung.start()
        self.addCleanup(umgebung.stop)

    def test_alles_zusammen_laeuft_und_laesst_den_bestand_in_ruhe(self):
        zeilen = op.pruefe()
        status = {name: s for name, s, _ in zeilen}
        self.assertEqual([name for name, s in status.items() if s == op.FEHLER], [], op.als_text(zeilen))
        for name in ("Abendlauf", "Probelauf Aegis", "Probelauf Mnemosyne", "Probelauf Chronos",
                     "Probelauf Aegis-Spiegel", "Probelauf Prometheus", "Probelauf Kursbruecke",
                     "Probelauf gemeinsames Register"):
            self.assertEqual(status[name], op.OK, name)
        gesamt = {name: text for name, _, text in zeilen}["Probelauf gemeinsames Register"]
        self.assertIn("4 Projekte (Mnemosyne, Chronos, Aegis, Prometheus)", gesamt)
        self.assertEqual(status["Prometheus"], op.HINWEIS)
        # Ohne vorhandene Register gibt es Hinweise statt Fehler, und der Befehl legt dort nichts an.
        self.assertEqual(status["Mnemosyne Forschungsregister"], op.HINWEIS)
        self.assertEqual(status["Aegis"], op.HINWEIS)
        self.assertEqual(list(self.ordner.iterdir()), [])

    def test_schnell_ueberspringt_die_probelaeufe_und_meldet_einen_falschen_modus(self):
        import paper_trading_mt5 as lauf

        with patch.object(lauf, "AEGIS_MODUS", "beobachtn"), patch("builtins.print") as ausgabe:
            self.assertEqual(op.main(["--schnell"]), 1)
        text = ausgabe.call_args[0][0]
        self.assertIn("FEHLER", text)
        self.assertNotIn("Probelauf", text)
        with patch("builtins.print"):
            self.assertEqual(op.main(["--schnell"]), 0)

    def test_bestand_wird_gelesen_und_ein_fehlender_spiegel_gemeldet(self):
        from Aegis import lab
        from Mnemosyne.__main__ import demo

        lab.demo(self.ordner / "aegis")
        demo(self.ordner / "register")
        with patch.dict(os.environ, {"AEGIS_REGISTRY": str(self.ordner / "aegis" / "fixture.sqlite3")}):
            zeilen = {name: (s, text) for name, s, text in op.pruefe(schnell=True)}
        self.assertEqual(zeilen["Mnemosyne Uebungsregister"][0], op.OK)
        # Das Register gibt es, Prometheus hat dort aber noch nichts abgelegt: ein Hinweis, kein Fehler.
        self.assertEqual(zeilen["Prometheus"][0], op.HINWEIS)
        self.assertIn("noch keine Literaturkarte gespeichert", zeilen["Prometheus"][1])
        self.assertEqual(zeilen["Aegis"][0], op.HINWEIS)
        self.assertIn("An der Stelle des Forschungsregisters liegt aber ein Uebungsregister", zeilen["Aegis"][1])
        # Dasselbe Uebungsregister steht (durch MNEMOSYNE_HOME) auch an der Stelle des Forschungsregisters:
        # Das wird gesagt statt als Forschungsregister gemeldet.
        self.assertEqual(zeilen["Mnemosyne Forschungsregister"][0], op.HINWEIS)
        self.assertIn("liegt ein Uebungsregister", zeilen["Mnemosyne Forschungsregister"][1])

    def test_der_empfohlene_spiegelbefehl_fuellt_das_register_das_der_bestand_prueft(self):
        """Der Hinweis nennt einen Befehl. Genau dieser Befehl muss den Hinweis auch zum Verschwinden bringen."""
        import contextlib
        import io

        from Aegis import lab
        from Mnemosyne.__main__ import main as mnemosyne

        lab.demo(self.ordner / "aegis")
        umgebung = {"AEGIS_REGISTRY": str(self.ordner / "aegis" / "fixture.sqlite3")}
        with patch.dict(os.environ, umgebung), patch("Mnemosyne.storage.RUNTIME", self.ordner / "daten"):
            os.environ.pop("MNEMOSYNE_HOME")
            vorher = {name: (s, text) for name, s, text in op.pruefe(schnell=True)}["Aegis"]
            self.assertEqual(vorher[0], op.HINWEIS)
            self.assertIn("python -m Mnemosyne aegis-mirror", vorher[1])
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(mnemosyne(["aegis-mirror"]), 0)
            zeilen = {name: (s, text) for name, s, text in op.pruefe(schnell=True)}
        self.assertEqual(zeilen["Aegis"][0], op.OK, zeilen["Aegis"][1])
        self.assertEqual(zeilen["Mnemosyne Forschungsregister"][0], op.OK)
        self.assertEqual(zeilen["Mnemosyne Uebungsregister"][0], op.HINWEIS)      # das gibt es hier noch nicht

    def test_ein_spiegel_im_falschen_register_und_ein_leeres_aegis_register_werden_richtig_benannt(self):
        from Aegis import lab
        from Aegis.registry import Registry as AegisRegistry
        from Mnemosyne.aegis_mirror import mirror

        lab.demo(self.ordner / "aegis")
        aegis = self.ordner / "aegis" / "fixture.sqlite3"
        mirror(aegis, self.ordner / "register")                 # MNEMOSYNE_HOME: ein Uebungsregister
        with patch.dict(os.environ, {"AEGIS_REGISTRY": str(aegis)}):
            status, text = {name: (s, t) for name, s, t in op.pruefe(schnell=True)}["Aegis"]
        self.assertEqual(status, op.HINWEIS)
        self.assertIn("An der Stelle des Forschungsregisters liegt aber ein Uebungsregister", text)
        self.assertNotIn("Nachholen", text)                     # der Spiegelbefehl wuerde hier zu Recht ablehnen
        leer = self.ordner / "leer.sqlite3"
        AegisRegistry(leer).initialize()
        with patch.dict(os.environ, {"AEGIS_REGISTRY": str(leer), "MNEMOSYNE_HOME": str(self.ordner / "nichts")}):
            status, text = {name: (s, t) for name, s, t in op.pruefe(schnell=True)}["Aegis"]
        self.assertEqual((status, text), (op.OK, "Aegis-Register: noch keine Belege, also nichts zu spiegeln."))
        self.assertFalse((self.ordner / "nichts").exists())

    def test_prometheus_bestand_zaehlt_die_karten_und_legt_nichts_an(self):
        from Mnemosyne.core import Actor
        from Mnemosyne.registry import Registry
        from Prometheus.__main__ import BEISPIEL
        from Prometheus.integration import aufnehmen
        from Prometheus.karte import lade

        self.assertEqual(op.prometheus()[0], op.HINWEIS)             # kein Register
        self.assertEqual(list(self.ordner.iterdir()), [])
        register = self.ordner / "register"
        Registry(register, Actor("test.operator", "operator")).initialize("fixture")
        vorher = (register / "research.sqlite").read_bytes()
        self.assertEqual(op.prometheus()[0], op.HINWEIS)             # Register ohne Prometheus-Projekt
        self.assertEqual((register / "research.sqlite").read_bytes(), vorher)
        aufnehmen(lade(BEISPIEL))                                    # MNEMOSYNE_HOME: das Uebungsregister im Wegwerf-Ordner
        status, text = op.prometheus()
        self.assertEqual(status, op.OK, text)
        self.assertEqual(text, "Prometheus: Uebungsregister: 1 Literaturkarte mit 2 Behauptungen, davon 1 bestaetigt.")
        with patch.object(op, "prometheus_vorhanden", return_value=False):
            self.assertIn("bisher nur Planung", op.prometheus()[1])
        # Ein halb kopierter Ordner wird einmal und auf Deutsch gemeldet, der Probelauf dann ausgelassen.
        self.assertEqual(op.prometheus_fehlt(), [])
        with patch.object(op, "prometheus_fehlt", return_value=["Prometheus/karte.py"]):
            status, text = op.prometheus()
        self.assertEqual(status, op.FEHLER)
        self.assertIn("unvollstaendig kopiert. Es fehlt: Prometheus/karte.py.", text)
        (self.ordner / "halb" / "Prometheus").mkdir(parents=True)
        (self.ordner / "halb" / "Prometheus" / "__main__.py").write_text("", encoding="utf-8")
        with patch.object(op, "WURZEL", self.ordner / "halb"):
            self.assertEqual(op.prometheus_fehlt(), ["Prometheus/integration.py", "Prometheus/karte.py",
                                                     "Prometheus/beispiele/uebungskarte.json"])
            self.assertEqual(op.prometheus()[0], op.FEHLER)
        with patch.object(op, "WURZEL", self.ordner / "leer"):
            self.assertIn("bisher nur Planung", op.prometheus()[1])

    def test_ein_fehler_in_prometheus_trifft_nur_den_eigenen_schritt(self):
        """Die Dateien kommen einzeln auf den Laptop. Ist Prometheus dort unvollstaendig oder kaputt, bleibt der
        Rest der Pruefung gruen und zaehlt wie frueher drei Projekte."""
        with patch("Prometheus.integration.aufnehmen", side_effect=RuntimeError("kaputt")):
            zeilen = {name: (s, text) for name, s, text in op.probelauf()}
        self.assertEqual(zeilen["Probelauf Prometheus"], (op.FEHLER, "RuntimeError: kaputt"))
        self.assertEqual(zeilen["Probelauf gemeinsames Register"][0], op.OK)
        self.assertIn("3 Projekte (Mnemosyne, Chronos, Aegis)", zeilen["Probelauf gemeinsames Register"][1])
        for name in ("Probelauf Aegis", "Probelauf Mnemosyne", "Probelauf Chronos", "Probelauf Aegis-Spiegel"):
            self.assertEqual(zeilen[name][0], op.OK, name)
        # Scheitert Prometheus erst, nachdem sein Projekt im Register steht, bleibt das Register trotzdem gruen.
        with patch("Prometheus.integration.status", side_effect=RuntimeError("spaet kaputt")):
            zeilen = {name: (s, text) for name, s, text in op.probelauf()}
        self.assertEqual(zeilen["Probelauf Prometheus"], (op.FEHLER, "RuntimeError: spaet kaputt"))
        self.assertEqual(zeilen["Probelauf gemeinsames Register"][0], op.OK, zeilen["Probelauf gemeinsames Register"])
        self.assertIn("4 Projekte (Mnemosyne, Chronos, Aegis, Prometheus)", zeilen["Probelauf gemeinsames Register"][1])
        with patch.object(op, "prometheus_fehlt", return_value=["Prometheus/karte.py"]):
            self.assertNotIn("Probelauf Prometheus", [name for name, _, _ in op.probelauf()])

    def test_kursbruecke_bestand_und_halb_kopierter_ordner(self):
        wurzel = self.ordner / "laptop"
        with patch.object(op, "WURZEL", wurzel):
            self.assertIn("nicht vorhanden", op.kursbruecke()[1])
            (wurzel / "kursbruecke").mkdir(parents=True)
            (wurzel / "kursbruecke" / "lesen.py").write_text("", encoding="utf-8")
            status, text = op.kursbruecke()
            self.assertEqual(status, op.FEHLER)
            self.assertIn("unvollstaendig kopiert. Es fehlt: kursbruecke/__init__.py, kursbruecke/bauen.py", text)
            self.assertNotIn("Probelauf Kursbruecke", [name for name, _, _ in op.probelauf()])
            for teil in op.KURSBRUECKE_TEILE:
                (wurzel / "kursbruecke" / teil).write_text("", encoding="utf-8")
            status, text = op.kursbruecke()
            self.assertEqual(status, op.HINWEIS)
            self.assertIn("python -m kursbruecke demo", text)
            (wurzel / "kursbruecke" / "ausgabe").mkdir()
            (wurzel / "kursbruecke" / "ausgabe" / "bericht.md").write_text("# Bericht", encoding="utf-8")
            status, text = op.kursbruecke()
            self.assertEqual(status, op.OK)
            self.assertIn("Entwicklungsdaten SPY gebaut", text)

    def test_ein_fehler_in_der_kursbruecke_trifft_nur_den_eigenen_schritt(self):
        with patch("kursbruecke.__main__.demo", side_effect=RuntimeError("kaputt")):
            zeilen = {name: (s, text) for name, s, text in op.probelauf()}
        self.assertEqual(zeilen["Probelauf Kursbruecke"], (op.FEHLER, "RuntimeError: kaputt"))
        self.assertEqual(zeilen["Probelauf gemeinsames Register"][0], op.OK)


if __name__ == "__main__":
    unittest.main()
