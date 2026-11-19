"""
Rauchtest: Laeuft der ganze Lagebericht mit den Beispieldaten durch?
Start aus dem Ordner trading_ki:  python -m unittest geopolitik.test_starten -v
"""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from geopolitik import geopolitik_starten as gs


class TestStarten(unittest.TestCase):
    def test_demo_bericht(self):
        ziel = Path(tempfile.mkdtemp()) / "bericht.txt"
        with contextlib.redirect_stdout(io.StringIO()):
            gs.main(["--demo", "--bericht", str(ziel)])
        text = ziel.read_text(encoding="utf-8")
        for abschnitt in ("51-53", "54  Gesetze", "57  Diplomatische", "58  Engpaesse", "59  Medienvergleich",
                          "55 + 60", "56  Konflikt-Index"):
            self.assertIn(abschnitt, text)
        self.assertIn("Suezkanal", text)
        self.assertNotIn("Traceback", text)

    def test_fehlende_dateien_werden_uebersprungen(self):
        leer = Path(tempfile.mkdtemp())
        ziel = leer / "bericht.txt"
        with contextlib.redirect_stdout(io.StringIO()):
            gs.main(["--daten", str(leer), "--am", "2025-01-01", "--bericht", str(ziel)])
        text = ziel.read_text(encoding="utf-8")
        self.assertIn("massnahmen.csv fehlt", text)
        self.assertIn("gdelt_tage.csv fehlt", text)


if __name__ == "__main__":
    unittest.main()
