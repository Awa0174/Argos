"""Tests fuer 85 Source-Grounded Research AI. Ohne Internet (Claude simuliert)."""
import json
import tempfile
import unittest
from pathlib import Path

from modelle import belege as bl
from modelle.test_ereignisse import ErsatzClient

FED = ("Federal Reserve issues FOMC statement\n\n"
       "The Committee decided to raise the target range for the federal funds rate to 4-1/2 to 4-3/4 percent.\n\n"
       "Inflation remains elevated. The Committee is strongly committed to returning inflation to its 2 percent objective.")
PRESSE = ("Fed erhoeht erneut\n\nDie Notenbank hob den Zins wie erwartet an. Analysten rechnen mit weiteren Schritten.")
SPAETER = "Federal Reserve cuts rates\n\nThe Committee decided to lower the target range by 50 basis points."


class TestBelege(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.archiv = bl.QuellenArchiv(self.tmp.name)
        self.fed = self.archiv.speichern(FED, "FOMC", "primaer", "2026-03-18 18:00", herausgeber="Fed")
        self.presse = self.archiv.speichern(PRESSE, "Presse", "sekundaer", "2026-03-18 19:00")
        self.spaeter = self.archiv.speichern(SPAETER, "FOMC spaeter", "primaer", "2026-09-17 18:00")

    def tearDown(self):
        self.tmp.cleanup()

    def test_archiv_dubletten_und_stichtag(self):
        self.assertEqual(self.archiv.speichern(FED, "x", "primaer", "2026-03-18"), self.fed)
        self.assertEqual(len(self.archiv.alle()), 3)
        self.assertEqual(len(self.archiv.alle(stichtag="2026-06-01")), 2)
        with self.assertRaises(ValueError):
            self.archiv.speichern("x", "x", "blog", "2026-01-01")

    def test_suche(self):
        f = bl.suche(self.archiv, "federal funds rate target range", k=3)
        self.assertEqual(f[0].doc_id, self.fed)
        self.assertNotIn(self.spaeter, {x.doc_id for x in bl.suche(self.archiv, "target range", stichtag="2026-06-01")})

    def test_pruefung(self):
        b = [
            bl.Behauptung("Die Fed hat erhoeht.", [bl.Beleg(self.fed, "decided to raise the target range")]),
            bl.Behauptung("Die Fed hat erhoeht (Presse).", [bl.Beleg(self.presse, "hob den Zins wie erwartet an")]),
            bl.Behauptung("Die Fed plant drei Senkungen.", [bl.Beleg(self.fed, "plans three cuts this year")]),
            bl.Behauptung("Ohne Beleg.", []),
            bl.Behauptung("Die Fed senkt.", [bl.Beleg(self.spaeter, "decided to lower the target range")]),
        ]
        t = bl.pruefe(b, self.archiv, stichtag="2026-06-01", primaer_noetig=True)
        self.assertEqual(list(t["status"]), ["belegt", "nur sekundaer", "ungueltig", "unbelegt", "ungueltig"])
        self.assertEqual(list(t["ok"]), [True, False, False, False, False])
        self.assertIn("nach Stichtag", t.loc[4, "probleme"])
        self.assertIn("nicht woertlich", t.loc[2, "probleme"])

    def test_veraendertes_dokument(self):
        datei = Path(self.tmp.name) / f"{self.fed}.json"
        d = json.loads(datei.read_text(encoding="utf-8"))
        d["text"] = d["text"].replace("raise", "lower")
        datei.write_text(json.dumps(d), encoding="utf-8")
        t = bl.pruefe([bl.Behauptung("x", [bl.Beleg(self.fed, "decided to lower the target range")])], self.archiv)
        self.assertIn("Pruefsumme", t.loc[0, "probleme"])

    def test_claude_recherche(self):
        antwort = {"aussagen": [
            {"satz": "Die Fed hat den Zielkorridor angehoben.",
             "belege": [{"doc_id": self.fed, "zitat": "decided to raise the target range for the federal funds rate"}]},
            {"satz": "Die Fed wird im Juni senken.",
             "belege": [{"doc_id": self.fed, "zitat": "will cut in June"}]},
            {"satz": "Gold steigt deshalb.", "belege": [{"doc_id": "D000000000000", "zitat": "gold rises"}]},
        ], "offen": ["Wann die naechste Sitzung ist"]}
        c = ErsatzClient(antwort)
        r = bl.ClaudeRecherche(self.archiv, c, cache=None).frage("Was hat die Fed zum federal funds rate entschieden?",
                                                                 stichtag="2026-06-01")
        self.assertEqual(r.belegte, ["Die Fed hat den Zielkorridor angehoben."])
        self.assertIn("XX Die Fed wird im Juni senken.", r.text())
        self.assertIn("Wann die naechste Sitzung ist", r.text())
        gesendet = c.aufrufe[0]["messages"][0]["content"]
        self.assertNotIn("lower the target range", gesendet)          # Dokument aus der Zukunft nicht gezeigt


if __name__ == "__main__":
    unittest.main()
