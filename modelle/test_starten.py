"""
Tests fuer den Bericht der Prognosemodelle (modelle/starten.py).
Start:  python -m unittest modelle.test_starten

Geprueft wird vor allem eines: Der Bericht darf nicht vom Holdout abhaengen (den letzten 20 % der Zeit).
"""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import signale as s
import validierung as v
from modelle import starten


def lauf(daten: dict) -> list[str]:
    """Der ganze Bericht (schnelle Fassung) mit diesen Daten. Rueckgabe: die Zeilen des Berichts."""
    with tempfile.TemporaryDirectory() as ordner, mock.patch.object(s, "demo_daten", return_value=daten), \
            contextlib.redirect_stdout(io.StringIO()):
        starten.main(["--demo", "--schnell", "--bericht", str(Path(ordner) / "bericht.txt")])
    return list(starten.bericht)


class TestHoldoutBleibtZu(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daten = s.demo_daten(tage=1500)
        _, cls.grenze = v.teile_holdout(cls.daten, starten.HOLDOUT_ANTEIL)
        cls.bericht = lauf(cls.daten)
        cls.heute = cls.bericht.index("9  Heute")

    def test_bericht_bis_abschnitt_8_haengt_nicht_am_holdout(self):
        """Fund der zweiten Gegenpruefung (hoch): Der Bericht lief ueber die ganze Zeit und zeigte damit bei
        jedem Lauf, wie die Modelle in den letzten 20 % abgeschnitten haben. Hier werden alle Kurse im Holdout
        verfaelscht. Bis Abschnitt 8 muss der Bericht Zeile fuer Zeile gleich bleiben."""
        falsch = {}
        for name, df in self.daten.items():
            df = df.copy()
            spaet = df.index >= self.grenze
            welle = 3.0 + np.sin(np.arange(spaet.sum()) / 7.0)           # anderes Niveau UND andere Renditen
            for spalte in ("Open", "High", "Low", "Close"):
                df.loc[spaet, spalte] = df.loc[spaet, spalte].to_numpy() * welle
            falsch[name] = df
        anders = lauf(falsch)
        self.assertEqual(anders[:self.heute], self.bericht[:self.heute])
        self.assertGreater(self.heute, 40)                               # es wurde wirklich etwas verglichen

    def test_bericht_sagt_wo_der_holdout_beginnt_und_zeigt_keinen_tag_danach(self):
        text = "\n".join(self.bericht[:self.heute])
        self.assertIn(f"Der Holdout (alles ab {self.grenze.date()}) bleibt zu", text)
        letzter = self.daten[s.GOLD].index[self.daten[s.GOLD].index < self.grenze][-1]
        self.assertIn(f"bis {letzter.date()}", self.bericht[2])          # Kopfzeile: Zeitraum endet vor der Grenze
        for jahr in range(self.grenze.year + 1, self.daten[s.GOLD].index[-1].year + 1):
            self.assertNotIn(f"{jahr}-", text)                           # kein Datum aus den Jahren danach

    def test_abschnitt_heute_zeigt_nur_das_signal_von_heute(self):
        """Abschnitt 9 darf alle Kurse nutzen, zeigt aber keine Treffer frueherer Prognosen: Die stammen
        zum Teil aus dem Holdout."""
        heute = "\n".join(self.bericht[self.heute:])
        self.assertIn(str(self.daten[s.GOLD].index[-1].date()), heute)   # der letzte Kurstag, nicht die Grenze
        self.assertNotIn("Treffer", heute)
        self.assertNotIn("untere Grenze", heute)
        self.assertIn("python regeln_pruefen.py --holdout", heute)


class TestHeuteOhneBelege(unittest.TestCase):
    def test_satz_nennt_signal_und_wahrscheinlichkeit_aber_keine_belege(self):
        import pandas as pd
        index = pd.bdate_range("2024-03-04", periods=2)
        e = pd.DataFrame({"signal": [0, 1], "p": [0.5, 0.61], "grund": ["zu wenig Belege", "Signal"],
                          "detail": ["x", ""], "beleg_quote": [0.4, 0.58], "beleg_unten": [0.3, 0.52],
                          "beleg_n": [10.0, 80.0]}, index=index)
        self.assertEqual(starten.heute_ohne_belege(e), "2024-03-05: Signal STEIGT (p=61.0%)")
        self.assertEqual(starten.heute_ohne_belege(e.iloc[:1]), "2024-03-04: KEIN Signal - zu wenig Belege; p=50.0%")


if __name__ == "__main__":
    unittest.main()
