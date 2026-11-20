"""
Tests fuer die Risiko-Diagnose (risiko_diagnose.py) und die Schalter im Backtest mit Risiko-Schicht.
Start:  python -m unittest test_risiko_diagnose

Alles mit kuenstlichen Kursen. Geprueft wird, dass die Diagnose richtig MISST - nicht, was sie auf
echten Daten ergibt.
"""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import backtest_mit_risiko as b
import risiko_diagnose as rd
import validierung as v
import validierung_starten as vs
from risiko import Order, RisikoEinstellungen, RisikoManager

SPERRE = "Wiedereinstiegs-Sperre nach Stop"


def wellen(tage: int = 900) -> dict:
    """Zwei Werte, die in Wellen steigen. Nur aus Formeln gerechnet, ohne Zufallszahlen: Die Kurse sind auf
    jedem Rechner dieselben. Es gibt mehrere Kaeufe, Stops und Sperren nach einem Stop."""
    index = pd.bdate_range("2012-01-02", periods=tage)
    x = np.arange(tage)
    daten = {}
    for t, (periode, drift) in {"SPY": (170, 0.0004), "GLD": (230, 0.0002)}.items():
        close = 100 * np.exp(drift * x + 0.12 * np.sin(2 * np.pi * x / periode))
        open_ = np.r_[close[0], close[:-1]]
        daten[t] = pd.DataFrame({"Open": open_, "High": np.maximum(open_, close) * 1.003,
                                 "Low": np.minimum(open_, close) * 0.997, "Close": close}, index=index)
    return daten


def trend_mit_einbruch(tage: int = 600, einbruch_tag: int = 400, tiefe: float = 0.06) -> dict:
    """Ein Wert steigt jeden Tag um 0,1 %. An EINEM Tag faellt das Tagestief um 6 % - viel mehr als der
    Stop-Abstand (3 ATR, hier rund 1,5 %). Der Schlusskurs bleibt im Trend und weit ueber dem SMA 200.
    Die Regel sagt also die ganze Zeit "kaufen". Was danach passiert, liegt allein an der Risiko-Schicht."""
    index = pd.bdate_range("2015-01-01", periods=tage)
    close = 100 * 1.001 ** np.arange(tage)
    df = pd.DataFrame({"Open": close * 0.999, "High": close * 1.002, "Low": close * 0.997, "Close": close},
                      index=index)
    df.iloc[einbruch_tag, df.columns.get_loc("Low")] = close[einbruch_tag - 1] * (1 - tiefe)
    return {"SPY": df}


class TestSchalterImBacktest(unittest.TestCase):
    def setUp(self):
        self.daten = trend_mit_einbruch()

    def test_sperre_nach_stop_haelt_die_regel_bis_zum_ende_draussen(self):
        df = b.backtest(self.daten, RisikoManager())
        self.assertEqual(df.attrs["stops"], 1)
        self.assertGreater(df["investiert"].iloc[399], 0.2)                 # vor dem Einbruch: investiert
        self.assertEqual(df["investiert"].iloc[400:].max(), 0.0)            # danach: nie wieder
        self.assertEqual(df.attrs["ohne_position"]["heute ausgestoppt"], 1)
        self.assertEqual(df.attrs["ohne_position"][SPERRE], 199)            # alle 199 Tage danach
        self.assertEqual(df.attrs["signal_tage"], 600 - 199)                # Signal an jedem Tag mit SMA

    def test_ohne_sperre_steigt_die_regel_am_naechsten_tag_wieder_ein(self):
        df = b.backtest(self.daten, RisikoManager(), wiedereinstieg_sperre=False)
        self.assertEqual(df.attrs["stops"], 1)
        self.assertNotIn(SPERRE, df.attrs["ohne_position"])
        self.assertEqual(df["investiert"].iloc[400], 0.0)                   # am Tag des Stops draussen
        self.assertGreater(df["investiert"].iloc[401:].min(), 0.2)          # ab dem naechsten Tag wieder drin

    def test_stop_ohne_nachziehen_bleibt_am_einstieg_und_loest_hier_nicht_aus(self):
        df = b.backtest(self.daten, RisikoManager(), stop_nachziehen=False)
        self.assertEqual(df.attrs["stops"], 0)                              # Stop liegt noch beim Einstieg, weit weg
        self.assertGreater(df["investiert"].iloc[201:].min(), 0.2)

    def test_ohne_stops_gibt_es_keinen_stop(self):
        df = b.backtest(self.daten, RisikoManager(), stops_aktiv=False)
        self.assertEqual(df.attrs["stops"], 0)
        self.assertGreater(df["investiert"].iloc[201:].min(), 0.2)

    def test_standard_ist_das_alte_verhalten(self):
        """Die Schalter gibt es nur fuer die Diagnose. Ohne Angabe muss alles an sein."""
        alt = b.backtest(self.daten, RisikoManager())
        neu = b.backtest(self.daten, RisikoManager(), gebuehr_fix=0.0, wiedereinstieg_sperre=True,
                         stops_aktiv=True, stop_nachziehen=True)
        pd.testing.assert_frame_equal(alt, neu)

    def test_standard_rechnet_wie_die_fassung_vor_den_schaltern(self):
        """Fund der zweiten Gegenpruefung: Der Test oben vergleicht die neue Funktion nur mit sich selbst.
        Die Zahlen hier stammen aus der Fassung VOR den Schaltern (Stand 19.11.2026), gerechnet auf
        denselben Wellen-Kursen. Aendert sich das Standard-Verhalten, faellt dieser Test."""
        df = b.backtest(wellen(), RisikoManager())
        self.assertAlmostEqual(float(df["konto"].iloc[-1]), 13953.389931969734, places=4)
        self.assertEqual(int(df["positionen"].sum()), 559)
        self.assertEqual((df.attrs["trades"], df.attrs["stops"]), (15, 7))

    def test_feste_gebuehr_kostet_je_ausgefuehrter_order(self):
        ohne = b.backtest(self.daten, RisikoManager())
        mit = b.backtest(self.daten, RisikoManager(), gebuehr_fix=1.0)
        self.assertEqual(ohne.attrs["trades"], 2)                           # ein Kauf, ein Stop
        self.assertEqual(mit.attrs["trades"], 2)
        self.assertAlmostEqual(ohne["konto"].iloc[-1] - mit["konto"].iloc[-1], 2.0, places=6)

    def test_statistik_zaehlt_kaeufe_und_haltedauer(self):
        df = b.backtest(self.daten, RisikoManager())
        self.assertEqual(len(df.attrs["einstiege"]), 1)
        self.assertLessEqual(df.attrs["einstiege"][0], 0.30 + 1e-9)         # Obergrenze je Position
        self.assertEqual(df.attrs["haltedauer"], [200])                     # gekauft Tag 200, Stop Tag 400


class TestGruendeImKlartext(unittest.TestCase):
    def test_ablehnung_bekommt_einen_kurzen_namen(self):
        self.assertEqual(b._kurz("Drawdown-Sperre (21.3%)"), "Drawdown-Sperre")
        self.assertEqual(b._kurz("Tagesverlust-Sperre bis 2020-03-10"), "Tagesverlust-Pause")
        self.assertEqual(b._kurz("Event-Sperre: Fed am 2025-01-29"), "Termin-Sperre")
        self.assertEqual(b._kurz("Notaus aktiv: 3 Fehler in Folge, zuletzt: SPY: Kurssprung"), "Notaus")
        self.assertEqual(b._kurz("Menge 0 nach Risiko-Pruefung; Exposure-Budget Markt Aktien USA: auf 0 gekuerzt"),
                         "Markt-Budget voll")
        self.assertEqual(b._kurz("Menge 0 nach Risiko-Pruefung; Drawdown 12.0%: halbe Groesse; "
                                 "Klumpenrisiko mit SPY: auf 0 gekuerzt"), "Klumpen-Budget voll")
        self.assertEqual(b._kurz("Menge 0 nach Risiko-Pruefung; "), "Menge 0 (schon ein Stueck waere zu gross)")


class TestDiagnose(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.daten = b.demo_daten(rd.WERTE, "2010-01-04", tage=1500, seed=5)
        cls.e = rd.diagnose(cls.daten)
        cls.t = cls.e["tabelle"]

    def test_jeder_baustein_hat_eine_zeile(self):
        namen = [x.name for x in rd.bausteine(4) if not x.ohne_termine]
        self.assertEqual(list(self.t.index), [rd.EINFACH, rd.WIE_SIE_IST] + namen + [rd.GEGENPROBE])
        self.assertEqual(self.e["bausteine"], namen)
        self.assertEqual(self.t.loc[rd.WIE_SIE_IST, "Unterschied"], 0.0)
        self.assertFalse(self.t[["CAGR", "Vola", "Sharpe", "MaxDD", "investiert"]].isna().any().any())

    def test_wie_sie_ist_ist_dieselbe_rechnung_wie_im_validierungsbericht(self):
        """Die Diagnose darf nicht etwas anderes messen als die Zeile 'SMA 200 + Risiko-Schicht'."""
        r = vs.mit_risiko(self.daten, 200).loc[self.e["von"]:]
        k = v.kennzahlen(r)
        self.assertAlmostEqual(self.t.loc[rd.WIE_SIE_IST, "CAGR"], k["CAGR"], places=12)
        self.assertAlmostEqual(self.t.loc[rd.WIE_SIE_IST, "Vola"], k["Vola"], places=12)

    def test_einfache_regel_ist_dieselbe_wie_in_der_validierung(self):
        r = v.simuliere(self.daten, v.sma_strategie(self.daten, {"sma": 200}), rd.KOSTEN).renditen
        self.assertAlmostEqual(self.t.loc[rd.EINFACH, "CAGR"], v.kennzahlen(r.loc[self.e["von"]:])["CAGR"], places=12)

    def test_gegenprobe_landet_bei_der_einfachen_regel(self):
        """Alle Bausteine aus -> ungefaehr die einfache Regel. Sonst wuerde die Tabelle etwas verschweigen."""
        einfach, gegen = self.t.loc[rd.EINFACH], self.t.loc[rd.GEGENPROBE]
        self.assertLess(abs(gegen["CAGR"] - einfach["CAGR"]), 0.005)
        self.assertLess(abs(gegen["investiert"] - einfach["investiert"]), 0.05)
        self.assertEqual(gegen["Stops"], 0)
        self.assertEqual(gegen["Trades"], einfach["Trades"])

    def test_feste_groesse_halbiert_in_der_verlustphase(self):
        """Fund der zweiten Gegenpruefung: Die Zeile 'Groesse fest' hat frueher auch die halbe Groesse in
        der Verlustphase abgeschaltet. Sie hat also zwei Bausteine auf einmal gemessen."""
        variante = next(x for x in rd.bausteine(4) if x.feste_groesse)
        self.assertEqual((variante.einstellungen, variante.schalter), ({}, {}))    # nur die Groesse ist ersetzt
        rm = rd.FesteGroesse(variante.feste_groesse, RisikoEinstellungen())
        order = Order("SPY", +1, 100.0, stop=95.0)
        rm.update(dt.date(2024, 3, 4), 10_000.0)
        self.assertEqual(rm.pruefe_order(order, dt.date(2024, 3, 5), {}, 10_000.0).menge, 25)   # ein Viertel
        rm.hoechststand, rm.letzter_kontostand = 10_000.0, 8_500.0                 # 15 % unter dem Hoch
        halb = rm.pruefe_order(order, dt.date(2024, 3, 5), {}, 8_500.0)
        self.assertEqual(halb.menge, 10)                                           # 8500 x 12,5 % / 100 = 10,6
        self.assertTrue(any("halbe Groesse" in g for g in halb.gruende))
        # In der Gegenprobe ist die halbe Groesse dagegen mit Absicht aus
        gegen = rd.alles_aus(4)
        self.assertEqual(gegen.feste_groesse, 0.25)
        self.assertEqual(gegen.einstellungen["dd_warnung"], rd.AUS)

    def test_gegenprobe_sagt_deutlich_wenn_der_abstand_zu_gross_ist(self):
        """Fund der zweiten Gegenpruefung: Der Bericht nannte jeden Abstand 'kleiner Rest' und versprach
        'kein Rechenfehler', obwohl die Gegenprobe die einzelnen Bausteine gar nicht prueft."""
        gut = "\n".join(rd.bericht(self.e, "SPY (KUENSTLICH)"))
        self.assertIn("Gegenprobe bestanden.", gut)
        self.assertNotIn("kein Rechenfehler", gut)
        self.assertIn("pruefen die Tests in", gut)
        e = dict(self.e, tabelle=self.e["tabelle"].copy())
        e["tabelle"].loc[rd.GEGENPROBE, "CAGR"] = e["tabelle"].loc[rd.EINFACH, "CAGR"] + 0.0178
        schlecht = "\n".join(rd.bericht(e, "SPY (KUENSTLICH)"))
        self.assertIn("Abstand: 1.78 Prozentpunkte CAGR, erlaubt sind 0.50. Gegenprobe NICHT bestanden.", schlecht)
        self.assertIn("mit Vorsicht", schlecht)
        self.assertNotIn("Gegenprobe bestanden.", schlecht)

    def test_gruende_ergeben_zusammen_alle_signal_tage(self):
        g = self.e["gruende"]
        self.assertEqual(g.index[0], "mit Position")
        self.assertEqual(g.sum(), self.e["signal_tage"])
        self.assertTrue((g >= 0).all())

    def test_risiko_schicht_ist_weniger_investiert_als_die_einfache_regel(self):
        self.assertLess(self.t.loc[rd.WIE_SIE_IST, "investiert"], self.t.loc[rd.EINFACH, "investiert"])
        self.assertGreater(self.t.loc["ganz ohne Stops", "investiert"], self.t.loc[rd.WIE_SIE_IST, "investiert"])
        self.assertEqual(self.t.loc["ganz ohne Stops", "Stops"], 0)

    def test_jahre_und_rechenbeispiel(self):
        j = self.e["jahre"]
        self.assertEqual(int(j["Stops"].sum()), self.e["stops"])
        self.assertTrue(j["investiert"].between(0, 1).all())
        r = self.e["rechnung"]
        self.assertEqual(list(r.index), rd.WERTE)
        self.assertTrue((r["nach Obergrenze"] <= 0.30 + 1e-12).all())
        self.assertTrue((r["nach Obergrenze"] <= r["ergibt Position"] + 1e-12).all())

    def test_bericht_nennt_holdout_und_warnt_bei_kuenstlichen_kursen(self):
        text = "\n".join(rd.bericht(self.e, "SPY (KUENSTLICH)", pd.Timestamp("2015-10-05")))
        self.assertIn("Der Holdout (alles ab 2015-10-05) bleibt zu", text)
        self.assertIn("ACHTUNG: kuenstliche Kurse", text)
        self.assertIn("keine Empfehlung", text)
        for name in self.t.index:
            self.assertIn(name, text)
        self.assertNotIn("ACHTUNG: kuenstliche Kurse", "\n".join(rd.bericht(self.e, "SPY (Yahoo)")))
        self.assertTrue(all(len(zeile) <= 130 for zeile in text.splitlines()))


class TestDiagnoseAblauf(unittest.TestCase):
    def test_termin_sperre_nur_wenn_ein_termin_im_zeitraum_liegt(self):
        daten = b.demo_daten(rd.WERTE, "2012-01-02", tage=450, seed=2)
        index = daten["SPY"].index
        ohne = rd.diagnose(daten, termine=[(dt.date(2030, 1, 1), "viel spaeter")])
        self.assertNotIn("ohne Termin-Sperre", ohne["bausteine"])
        self.assertEqual(ohne["termine_im_zeitraum"], 0)
        mit = rd.diagnose(daten, termine=[(d.date(), "Test") for d in index[200::5]])
        self.assertIn("ohne Termin-Sperre", mit["bausteine"])
        t = mit["tabelle"]
        self.assertGreaterEqual(t.loc["ohne Termin-Sperre", "investiert"], t.loc[rd.WIE_SIE_IST, "investiert"])
        self.assertIn("Termin-Sperre", mit["gruende"].index)

    def test_hauptprogramm_schneidet_den_holdout_ab_und_schreibt_den_bericht(self):
        daten = b.demo_daten(rd.WERTE, "2012-01-02", tage=700, seed=3)
        with tempfile.TemporaryDirectory() as ordner:
            with mock.patch.object(rd, "ORDNER", Path(ordner)), mock.patch.object(rd, "lade", return_value=daten), \
                    mock.patch.object(rd, "diagnose", wraps=rd.diagnose) as diagnose, mock.patch("builtins.print"):
                zeilen = rd.main(["--demo"])
            text = (Path(ordner) / "risiko_diagnose_bericht.txt").read_text(encoding="utf-8")
        gesehen = diagnose.call_args[0][0]                                  # die Daten, die die Diagnose bekam
        self.assertEqual(len(gesehen["SPY"]), 560)                          # 700 Tage, die letzten 20 % bleiben zu
        self.assertLess(gesehen["SPY"].index[-1], daten["SPY"].index[560])
        self.assertEqual(text, "\n".join(zeilen) + "\n")
        self.assertIn(f"alles ab {daten['SPY'].index[560].date()}", text)
        self.assertIn("KUENSTLICH", text)


if __name__ == "__main__":
    unittest.main()
