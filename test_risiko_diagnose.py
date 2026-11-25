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
from risiko import NOTBREMSE, Order, RisikoEinstellungen, RisikoManager

SPERRE = "Wiedereinstiegs-Sperre nach Stop"
VERZUG = "Order fuer morgen (ein Tag Verzug)"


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


def einbruch_unter_den_sma(tage: int = 600, einbruch_tag: int = 300, dauer: int = 5, tiefe: float = 0.04) -> dict:
    """Ein Wert steigt jeden Tag um 0,02 %. Am Einbruchstag faellt er mit einer Kursluecke um 4 % und liegt
    damit unter dem SMA 200 (der liegt rund 2 % unter dem Kurs). Nach 'dauer' Tagen ist er wieder auf der
    alten Linie. Die Regel sagt also kurz "raus" und dann wieder "rein". Der Verlust bleibt unter 3 % des
    Kontos, die Pause nach einem Tagesverlust spielt deshalb nicht mit."""
    index = pd.bdate_range("2015-01-01", periods=tage)
    close = 100 * 1.0002 ** np.arange(tage)
    close[einbruch_tag:einbruch_tag + dauer] *= 1 - tiefe
    df = pd.DataFrame({"Open": close * 0.999, "High": close * 1.002, "Low": close * 0.997, "Close": close},
                      index=index)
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


class TestNotbremseImBacktest(unittest.TestCase):
    """Die Notbremse aus HYPOTHESEN.md (Eintrag "Risiko-Schicht: Notbremse"): Der Stop bleibt, wo er beim
    Kauf lag, und nach einem Stop wird 14 Handelstage lang nicht neu gekauft. Alles mit kuenstlichen Kursen."""

    @staticmethod
    def notbremse() -> RisikoManager:
        return RisikoManager(RisikoEinstellungen(**NOTBREMSE))

    def test_die_notbremse_ist_nicht_der_standard(self):
        e = RisikoEinstellungen()
        self.assertTrue(e.stop_nachziehen)
        self.assertIsNone(e.sperre_nach_stop_tage)
        self.assertFalse(e.stop_risiko_ab_kauf)
        self.assertEqual(NOTBREMSE, {"stop_nachziehen": False, "sperre_nach_stop_tage": 14,
                                     "stop_risiko_ab_kauf": True})
        self.assertEqual(NOTBREMSE["sperre_nach_stop_tage"], e.atr_tage)    # keine neue Stellschraube

    def test_der_stop_bleibt_wo_er_beim_kauf_lag(self):
        """Tag 400: Das Tief faellt um 6 %. Der nachgezogene Stop (1,5 % unter dem Kurs) loest aus. Der
        feste Stop liegt noch beim Kauf an Tag 200, rund 20 % tiefer, und loest nicht aus."""
        daten = trend_mit_einbruch()
        self.assertEqual(b.backtest(daten, RisikoManager()).attrs["stops"], 1)
        df = b.backtest(daten, self.notbremse())
        self.assertEqual(df.attrs["stops"], 0)
        self.assertGreater(df["investiert"].iloc[201:].min(), 0.2)

    def test_fester_stop_rechnet_wie_der_schalter_der_diagnose(self):
        """Die Einstellung in risiko.py und der Schalter der Diagnose muessen dasselbe tun."""
        einstellung = b.backtest(wellen(), RisikoManager(RisikoEinstellungen(stop_nachziehen=False)))
        schalter = b.backtest(wellen(), RisikoManager(), stop_nachziehen=False)
        pd.testing.assert_frame_equal(einstellung, schalter)
        self.assertEqual(einstellung.attrs["stops"], schalter.attrs["stops"])
        self.assertNotEqual(einstellung.attrs["stops"], b.backtest(wellen(), RisikoManager()).attrs["stops"])

    def test_nach_einem_stop_wird_14_handelstage_nicht_gekauft(self):
        """Kauf an Tag 200, Einbruch an Tag 205: Auch der feste Stop loest aus. Der Schlusskurs bleibt ueber
        dem SMA, die Regel sagt die ganze Zeit "kaufen". Gekauft wird trotzdem erst wieder an Tag 220:
        An den 14 Handelstagen nach dem Stop (206 bis 219) gibt es keinen Kauf."""
        daten = trend_mit_einbruch(einbruch_tag=205)
        df = b.backtest(daten, self.notbremse())
        offen = df["positionen"]
        self.assertEqual(df.attrs["stops"], 1)
        self.assertEqual(offen.iloc[204], 1)
        self.assertEqual(offen.iloc[205:220].max(), 0)                      # Stop-Tag und 14 Handelstage danach
        self.assertEqual(offen.iloc[220:].min(), 1)                         # ab Tag 15 nach dem Stop wieder drin
        self.assertEqual(df.attrs["ohne_position"],
                         {VERZUG: 2, "heute ausgestoppt": 1, SPERRE: 13})   # 13 Abende Sperre, am 14. die Order
        self.assertEqual(df.attrs["haltedauer"], [5])                       # der zweite Kauf laeuft noch
        # Zum Vergleich: Der Standard bleibt bis zum Ende draussen, ohne jede Sperre geht es am Tag danach weiter
        self.assertEqual(b.backtest(daten, RisikoManager())["positionen"].iloc[205:].max(), 0)
        ohne = b.backtest(daten, self.notbremse(), wiedereinstieg_sperre=False)
        self.assertEqual(ohne["positionen"].iloc[206], 1)

    def test_die_pause_endet_nur_durch_zeit(self):
        """Tag 300: Kursluecke unter den SMA, der Stop loest aus, die Regel sagt "raus". An Tag 305 ist der
        Kurs wieder ueber dem SMA, die Regel sagt "rein". Der Standard kauft an Tag 306 (die Regel hat
        einmal "raus" gesagt, damit ist seine Sperre erledigt). Die Notbremse wartet ihre 14 Handelstage ab."""
        daten = einbruch_unter_den_sma()
        standard = b.backtest(daten, RisikoManager())
        self.assertEqual(standard.attrs["stops"], 1)
        self.assertEqual(standard["positionen"].iloc[300:306].max(), 0)
        self.assertEqual(standard["positionen"].iloc[306], 1)
        bremse = b.backtest(daten, self.notbremse())
        self.assertEqual(bremse.attrs["stops"], 1)
        self.assertEqual(bremse["positionen"].iloc[300:315].max(), 0)       # Stop-Tag 300 und 14 Handelstage
        self.assertEqual(bremse["positionen"].iloc[315:].min(), 1)

    def test_nach_der_pause_wird_nur_mit_signal_gekauft(self):
        """Der Kurs bleibt 30 Tage unter dem SMA. Die Pause ist an Tag 314 um, gekauft wird aber erst,
        wenn die Regel wieder "rein" sagt (Abend von Tag 330, Kauf an Tag 331)."""
        df = b.backtest(einbruch_unter_den_sma(dauer=30), self.notbremse())
        self.assertEqual(df["positionen"].iloc[300:331].max(), 0)
        self.assertEqual(df["positionen"].iloc[331:].min(), 1)
        self.assertNotIn(SPERRE, df.attrs["ohne_position"])                 # an keinem Abend mit Signal im Weg

    def test_notbremse_auf_den_wellen_kursen_bleibt_wie_gerechnet(self):
        """Haelt das Verhalten fest (Stand 20.11.2026, kuenstliche Wellen-Kurse). Aendert jemand die
        Notbremse, faellt dieser Test. Dann ist es eine andere Fassung als die im Hypothesen-Buch."""
        df = b.backtest(wellen(), self.notbremse())
        self.assertAlmostEqual(float(df["konto"].iloc[-1]), 11237.495990668922, places=4)
        self.assertEqual(int(df["positionen"].sum()), 790)
        self.assertEqual((df.attrs["trades"], df.attrs["stops"]), (17, 2))
        self.assertFalse({"Risiko-Budget voll", "Klumpen-Budget voll"} & set(df.attrs["ohne_position"]))
        # Ohne den Nachtrag (Budgets rechnen mit dem aktuellen Kurs) sperren die Budgets Kaeufe aus
        ohne = b.backtest(wellen(), RisikoManager(RisikoEinstellungen(**dict(NOTBREMSE, stop_risiko_ab_kauf=False))))
        self.assertAlmostEqual(float(ohne["konto"].iloc[-1]), 10800.855412126031, places=4)
        self.assertEqual(ohne.attrs["ohne_position"]["Risiko-Budget voll"], 52)
        self.assertEqual(ohne.attrs["ohne_position"]["Klumpen-Budget voll"], 37)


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
        self.assertEqual(list(self.t.index), [rd.EINFACH, rd.WIE_SIE_IST] + namen
                         + [rd.GEGENPROBE, rd.NOTBREMSE_NAME, rd.NOTBREMSE_OHNE_NACHTRAG])
        self.assertEqual(self.e["bausteine"], namen)                        # die Notbremse ist kein Baustein
        self.assertEqual(self.t.loc[rd.WIE_SIE_IST, "Unterschied"], 0.0)
        self.assertFalse(self.t[["CAGR", "Vola", "Sharpe", "MaxDD", "investiert"]].isna().any().any())

    def test_wie_sie_ist_ist_dieselbe_rechnung_wie_im_validierungsbericht(self):
        """Die Diagnose darf nicht etwas anderes messen als die Zeile 'SMA 200 + Risiko-Schicht'."""
        r = vs.mit_risiko(self.daten, 200).loc[self.e["von"]:]
        k = v.kennzahlen(r)
        self.assertAlmostEqual(self.t.loc[rd.WIE_SIE_IST, "CAGR"], k["CAGR"], places=12)
        self.assertAlmostEqual(self.t.loc[rd.WIE_SIE_IST, "Vola"], k["Vola"], places=12)

    def test_diagnose_referenz_handelt_nur_maerkte_mit_signalwechsel(self):
        r = v.simuliere(self.daten, v.sma_strategie(self.daten, {"sma": 200}), rd.KOSTEN,
                        korb_umschichten=False).renditen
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


class TestNotbremseInDerDiagnose(unittest.TestCase):
    """Abschnitt 8: die Notbremse gegen die drei Grenzen aus dem Hypothesen-Buch."""

    @classmethod
    def setUpClass(cls):
        cls.daten = b.demo_daten(rd.WERTE, "2010-01-04", tage=900, seed=5)
        cls.e = rd.diagnose(cls.daten)

    @staticmethod
    def zeile(cagr: float, maxdd: float, investiert: float) -> pd.Series:
        return pd.Series({"CAGR": cagr, "MaxDD": maxdd, "investiert": investiert})

    def urteil(self, cagr: float, maxdd: float, investiert: float) -> list[bool]:
        """Einfache Regel fest: 6 % pro Jahr, groesster Rueckgang -14 %, 70 % investiert."""
        u = rd.notbremse_urteil(self.zeile(0.06, -0.14, 0.70), self.zeile(cagr, maxdd, investiert))
        self.assertEqual(u["widerlegt"], not all(x["eingehalten"] for x in u["punkte"]))
        return [x["eingehalten"] for x in u["punkte"]]

    def test_die_grenzen_sind_die_aus_dem_hypothesen_buch(self):
        self.assertEqual((rd.NOTBREMSE_MIN_INVESTIERT, rd.NOTBREMSE_MAX_DD_SCHLECHTER,
                          rd.NOTBREMSE_MAX_CAGR_DARUNTER), (0.80, 0.03, 0.02))
        text = (Path(rd.__file__).parent / "HYPOTHESEN.md").read_text(encoding="utf-8")
        eintrag = text[text.index("## Risiko-Schicht: Notbremse"):]
        for wort in ("weniger als 80 %", "mehr als 3 Prozentpunkte", "mehr als 2 Prozentpunkte",
                     "Nachtrag vom 2026-11-20, vor der ersten Messung", "14 Handelstage"):
            self.assertIn(wort, eintrag)

    def test_urteil_haelt_sich_genau_an_die_drei_grenzen(self):
        self.assertEqual(self.urteil(0.05, -0.15, 0.65), [True, True, True])
        # genau auf der Grenze gilt noch als eingehalten ("weniger als 80 %", "mehr als 3", "mehr als 2")
        self.assertEqual(self.urteil(0.04, -0.17, 0.56), [True, True, True])
        self.assertEqual(self.urteil(0.05, -0.15, 0.559), [False, True, True])      # 79,9 % von 70 %
        self.assertEqual(self.urteil(0.05, -0.1701, 0.65), [True, False, True])     # 3,01 Punkte tiefer
        self.assertEqual(self.urteil(0.0399, -0.15, 0.65), [True, True, False])     # 2,01 Punkte darunter
        self.assertEqual(self.urteil(0.09, -0.05, 0.90), [True, True, True])        # besser ist nie verletzt
        # Fehlt eine Zahl, gilt die Grenze als verletzt
        self.assertEqual(self.urteil(float("nan"), -0.15, 0.65), [True, True, False])
        self.assertEqual(self.urteil(0.05, float("nan"), float("nan")), [False, False, True])
        u = rd.notbremse_urteil(self.zeile(0.06, -0.14, 0.0), self.zeile(0.05, -0.15, 0.0))
        self.assertEqual(u["punkte"][0]["eingehalten"], False)                      # einfache Regel nie investiert
        self.assertTrue(u["widerlegt"])

    def test_die_beiden_zeilen_sind_die_fassungen_aus_risiko_py(self):
        self.assertEqual(rd.notbremse().einstellungen, NOTBREMSE)
        self.assertEqual((rd.notbremse().schalter, rd.notbremse().feste_groesse), ({}, None))
        ohne = rd.notbremse(nachtrag=False)
        self.assertEqual(ohne.einstellungen, dict(NOTBREMSE, stop_risiko_ab_kauf=False))
        self.assertEqual(ohne.name, rd.NOTBREMSE_OHNE_NACHTRAG)

    def test_diagnose_rechnet_die_notbremse_wie_ein_eigener_backtest(self):
        n, t = self.e["notbremse"], self.e["tabelle"]
        lauf = rd.laufe(self.daten, rd.notbremse())
        self.assertAlmostEqual(t.loc[rd.NOTBREMSE_NAME, "CAGR"], v.kennzahlen(lauf.renditen)["CAGR"], places=12)
        self.assertEqual(n["urteil"], rd.notbremse_urteil(t.loc[rd.EINFACH], t.loc[rd.NOTBREMSE_NAME]))
        self.assertEqual(n["urteil_ohne_nachtrag"],
                         rd.notbremse_urteil(t.loc[rd.EINFACH], t.loc[rd.NOTBREMSE_OHNE_NACHTRAG]))
        self.assertEqual(n["gruende"].sum(), n["signal_tage"])
        self.assertEqual(int(n["jahre"]["Stops"].sum()), n["stops"])
        self.assertEqual(n["fassungen"], len(self.e["bausteine"]) + 4)             # 14 ohne Termin-Zeile
        self.assertEqual(n["fassungen"], 14)
        # Die Risiko-Schicht selbst bleibt, wie sie ist: Abschnitt 1 bis 7 rechnen ohne die Notbremse
        self.assertAlmostEqual(t.loc[rd.WIE_SIE_IST, "CAGR"],
                               v.kennzahlen(rd.laufe(self.daten).renditen)["CAGR"], places=12)

    def bericht_mit(self, eingehalten: list[bool], dd_sperre_tage: int = 0) -> str:
        n = dict(self.e["notbremse"], dd_sperre_tage=dd_sperre_tage)
        punkte = [dict(x, eingehalten=ja) for x, ja in zip(n["urteil"]["punkte"], eingehalten)]
        n["urteil"] = {"punkte": punkte, "widerlegt": not all(eingehalten)}
        return "\n".join(rd.bericht(dict(self.e, notbremse=n), "SPY (KUENSTLICH)"))

    def test_bericht_sagt_klar_ob_die_notbremse_widerlegt_ist(self):
        gut = self.bericht_mit([True, True, True])
        self.assertIn("8  Die Notbremse", gut)
        self.assertIn("Alle drei Grenzen sind eingehalten. Die Notbremse ist auf diesen Daten NICHT widerlegt.", gut)
        self.assertIn("Das ist keine Freigabe und kein Versprechen", gut)
        self.assertNotIn("WIDERLEGT.", gut)
        eine = self.bericht_mit([True, False, True])
        self.assertIn("Ergebnis: Grenze 2 ist verletzt. Damit ist die Notbremse WIDERLEGT.", eine)
        self.assertIn("Die Grenzen werden nicht nachtraeglich verschoben.", eine)
        self.assertNotIn("NICHT widerlegt", eine)
        zwei = self.bericht_mit([False, True, False])
        self.assertIn("Ergebnis: Grenze 1 und 3 sind verletzt. Damit ist die Notbremse WIDERLEGT.", zwei)
        for text in (gut, eine, zwei):
            self.assertIn("Standard bleibt die Risiko-Schicht, wie sie ist.", text)
            self.assertIn("14 Fassungen der Risiko-Schicht", text)
            self.assertIn("Zum Vergleich die Fassung ohne Nachtrag (sie entscheidet nichts):", text)
            self.assertIn("Gewinn verspricht auch diese Zeile nicht.", text)
            abschnitt = text[text.index("8  Die Notbremse"):].splitlines()
            self.assertTrue(all(len(zeile) <= 112 for zeile in abschnitt), max(abschnitt, key=len))
            self.assertTrue(text.isascii())

    def test_bericht_warnt_wenn_das_konto_gesperrt_war(self):
        self.assertNotIn("ACHTUNG: An", self.bericht_mit([True, True, True]))
        self.assertIn("ACHTUNG: An 250 Tagen war das Konto gesperrt", self.bericht_mit([True, True, True], 250))

    def test_abschnitt_8_steht_hinter_abschnitt_7_und_aendert_ihn_nicht(self):
        mit = rd.bericht(self.e, "SPY (KUENSTLICH)")
        ohne = rd.bericht({k: x for k, x in self.e.items() if k != "notbremse"}, "SPY (KUENSTLICH)")
        self.assertEqual(mit[:len(ohne)], ohne)
        self.assertTrue(mit[len(ohne) + 1].startswith("8  Die Notbremse"))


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
