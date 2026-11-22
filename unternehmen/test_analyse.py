"""
Gesamttest: Bericht fuer die Demo Corp, mit und ohne Stichtag. Kein Internet noetig.
Start:  python -m unittest unternehmen.test_analyse -v
"""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import pandas as pd

from unternehmen import analyse, demo_daten, edgar
from unternehmen import ueberraschung as ue

UA = {edgar.UMGEBUNGSVARIABLE: "Argos-Test test@example.com"}


def demo_client():
    return edgar.SecClient(None, abruf=demo_daten.demo_abruf)


class TestAnalyse(unittest.TestCase):
    def setUp(self):
        # Die eigene Konsens-Liste (unternehmen/konsens.csv, nur auf dem Laptop) bleibt aussen vor: Eine Datei in
        # einem anderen Format liess sonst drei Tests scheitern (Fund der Gegenpruefung vom 22.11.2026)
        ordner = tempfile.TemporaryDirectory()
        self.addCleanup(ordner.cleanup)
        konsens = mock.patch.object(ue, "KONSENS_DATEI", Path(ordner.name) / "konsens.csv")
        konsens.start()
        self.addCleanup(konsens.stop)

    def test_alle_bausteine_im_bericht(self):
        with mock.patch.dict(os.environ, UA):
            e = analyse.analysiere(demo_client(), "DEMO")
        nummern = {h.nr for h in e["hinweise"]}
        self.assertTrue({61, 62, 64, 66, 67, 68} <= nummern, nummern)
        # Prognosesenkungen zaehlen 120 Tage; Ende November 2025 ist die Senkung vom Oktober frisch
        with mock.patch.dict(os.environ, UA):
            herbst = analyse.analysiere(demo_client(), "DEMO", stand="2025-11-30")
        self.assertIn(63, {h.nr for h in herbst["hinweise"]})
        text = analyse.bericht(e)
        for teil in ("=== 61", "=== 62", "=== 63", "=== 64", "=== 65", "=== 66", "=== 67", "=== 68"):
            self.assertIn(teil, text)

    def test_stichtag_kennt_keine_zukunft(self):
        stand = pd.Timestamp("2025-03-31")
        with mock.patch.dict(os.environ, UA):
            e = analyse.analysiere(demo_client(), "DEMO", stand=stand)
        self.assertTrue((e["meldungen"]["verfuegbar_ab"] <= stand).all())
        self.assertTrue((e["tabelle"]["bekannt_ab"] <= stand).all())
        self.assertTrue((e["insider"]["verfuegbar_ab"] <= stand).all())
        self.assertTrue((e["guidance"]["verfuegbar_ab"] <= stand).all())
        texte = " ".join(h.text for h in e["hinweise"])
        self.assertNotIn("4.02", texte)                      # kam erst am 28.04.2025
        self.assertNotIn("Firmenwertabschreibung", texte)    # kam erst im Herbst 2025
        self.assertIn("Cluster", texte)                      # Insiderkaeufe im Maerz 2025 schon bekannt

    def test_kommandozeile_demo(self):
        with tempfile.TemporaryDirectory() as ordner, mock.patch.object(analyse, "BERICHT_ORDNER", Path(ordner)):
            ausgabe = io.StringIO()
            with redirect_stdout(ausgabe):
                self.assertEqual(analyse.main(["--demo", "--ohne-insider", "--ohne-guidance"]), 0)
            self.assertTrue((Path(ordner) / "DEMO_bericht.txt").exists())
            self.assertIn("UNTERNEHMENSANALYSE DEMO", ausgabe.getvalue())

    def test_fehlender_user_agent_gibt_verstaendliche_meldung(self):
        # Mit leerem Zwischenspeicher und Bericht-Ordner auf Zeit: Bis zum 22.11.2026 nahm der Test den echten
        # unternehmen/sec_cache. Lag dort eine frische Abfrage (auf dem Laptop nach einer echten Analyse), brauchte
        # main() keinen User-Agent, gab 0 zurueck und schrieb einen Bericht in den Projektordner (Fund der
        # Gegenpruefung)
        with tempfile.TemporaryDirectory() as ordner:
            class SecClientAufZeit(edgar.SecClient):
                def __init__(self, cache_ordner=None, **k):
                    super().__init__(Path(ordner) / "sec_cache", **k)
            with mock.patch.dict(os.environ, {edgar.UMGEBUNGSVARIABLE: ""}), \
                    mock.patch.object(edgar, "SecClient", SecClientAufZeit), \
                    mock.patch.object(analyse, "BERICHT_ORDNER", Path(ordner) / "berichte"):
                with redirect_stdout(io.StringIO()), mock.patch("sys.stderr", new_callable=io.StringIO) as fehler:
                    self.assertEqual(analyse.main(["AAPL"]), 1)
            self.assertIn("SEC_USER_AGENT", fehler.getvalue())
            self.assertFalse((Path(ordner) / "berichte").exists())


if __name__ == "__main__":
    unittest.main()
