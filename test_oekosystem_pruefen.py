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
                     "Probelauf Aegis-Spiegel", "Probelauf gemeinsames Register"):
            self.assertEqual(status[name], op.OK, name)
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
        self.assertEqual(zeilen["Aegis"][0], op.HINWEIS)
        self.assertIn("noch nicht im Forschungsregister", zeilen["Aegis"][1])


if __name__ == "__main__":
    unittest.main()
