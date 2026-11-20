"""
Tests fuer die Holdout-Grenze in den Lern-Programmen und im Reiter "Backtest & Risiko" der Oberflaeche.
Start:  python -m unittest test_oberflaeche_daten.py -v

Fund der zweiten Gegenpruefung: erster_backtest.py, backtest_mit_risiko.py und der Reiter "Backtest & Risiko"
zeigten SMA 200 mit echten Kursen bis heute, also mitten durch den Holdout. Dieselbe Regel steht als
"SMA 200 (SPY)" in der Regel-Zentrale. Ihre Schlusspruefung waere so nicht mehr blind gewesen.
Hier laeuft alles mit kuenstlichen Kursen. Der Kurs-Lader wird ersetzt, das Internet bleibt aus.
"""
import unittest
from unittest import mock

import pandas as pd

import backtest_mit_risiko as b
import erster_backtest as eb
import oberflaeche_daten as od
import validierung as v


class TestHoldoutGrenze(unittest.TestCase):
    def test_ohne_holdout_schneidet_an_derselben_grenze_wie_die_regel_zentrale(self):
        daten = b.demo_daten(["SPY"], "2005-01-03", tage=5001, seed=7)
        entwicklung, start = v.teile_holdout(daten, 0.2)
        kurs, start_hier = eb.ohne_holdout(daten["SPY"]["Close"])
        self.assertEqual(start_hier, start)
        self.assertTrue(kurs.index.equals(entwicklung["SPY"].index))
        self.assertEqual(len(kurs), 4000)                    # 80 % von 5001 Tagen, abgerundet
        self.assertLess(kurs.index[-1], start)

    def test_seite_backtest_endet_mit_echten_kursen_vor_dem_holdout(self):
        kurs = b.demo_daten(["SPY"], "2005-01-03", tage=5000, seed=7)["SPY"]["Close"]
        with mock.patch.object(eb, "lade_kurse", return_value=kurs) as lader:
            echt = od.abschnitt_backtest(demo=False)
        lader.assert_called_once()
        grenze = kurs.index[4000]
        self.assertEqual(echt["holdout_ab"], str(grenze.date()))
        self.assertEqual(echt["bis"], str(kurs.index[3999].date()))
        for linie in ("kurve", "kurs"):                      # kein Punkt einer Linie liegt im Holdout
            self.assertLess(max(pd.Timestamp(p["datum"]) for p in echt[linie]), grenze)
        # Mit kuenstlichen Kursen gibt es nichts zu schuetzen: Dort bleibt alles wie bisher
        demo = od.abschnitt_backtest(demo=True)
        self.assertIsNone(demo["holdout_ab"])

    def test_seite_risiko_endet_mit_echten_kursen_vor_dem_holdout(self):
        daten = b.demo_daten(list(b.WERTE), "2015-01-01")
        tage = next(iter(daten.values())).index
        grenze = tage[int(len(tage) * 0.8)]
        with mock.patch.object(b, "lade_ohlc", return_value=daten):
            echt = od.abschnitt_risiko(demo=False)
        self.assertEqual(echt["holdout_ab"], str(grenze.date()))
        self.assertLess(pd.Timestamp(echt["bis"]), grenze)
        for linie in ("kurve", "drawdown"):
            self.assertLess(max(pd.Timestamp(p["datum"]) for p in echt[linie]), grenze)


if __name__ == "__main__":
    unittest.main()
