"""
Tests fuer risiko.py - je Baustein mindestens ein Test.
Start:  python -m unittest test_risiko.py -v
Alles gruen ("OK") = die Risiko-Schicht verhaelt sich wie gedacht.
"""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

from risiko import (NOTBREMSE, Order, Position, RisikoEinstellungen, RisikoManager, atr, handelstag_danach,
                    lade_termine)

HEUTE = dt.date(2026, 11, 17)


def kauf(ticker="SPY", kurs=100.0, stop=95.0, markt="Aktien USA", strategie="Test"):
    return Order(ticker, +1, kurs, stop=stop, markt=markt, strategie=strategie)


class TestRisiko(unittest.TestCase):
    def setUp(self):
        self.rm = RisikoManager(RisikoEinstellungen())
        self.rm.update(HEUTE, 10_000)

    # 1 Dynamic Position Sizing
    def test_1_groesse_aus_risiko_und_stop(self):
        # 1 % von 10.000 = 100 Risiko, Stopabstand 5 -> 20 Stueck
        self.assertEqual(self.rm.positionsgroesse(10_000, 100, 95), 20)
        # Weiter Stop (hohe Volatilitaet) -> kleinere Position
        self.assertEqual(self.rm.positionsgroesse(10_000, 100, 90), 10)
        # Sehr enger Stop -> Deckel max_positionswert 30 % = 30 Stueck
        self.assertEqual(self.rm.positionsgroesse(10_000, 100, 99.9), 30)

    # 2 Daily Loss Circuit Breaker
    def test_2_tagesverlust_stoppt_neue_trades(self):
        self.rm.update(HEUTE + dt.timedelta(days=1), 9_600)       # -4 % an einem Tag
        e = self.rm.pruefe_order(kauf(), HEUTE + dt.timedelta(days=1), {}, 9_600)
        self.assertFalse(e.erlaubt)
        self.assertIn("Tagesverlust", e.gruende[0])
        # Verkaufen bleibt erlaubt
        self.assertTrue(self.rm.pruefe_order(Order("SPY", -1, 100, oeffnet=False),
                                             HEUTE + dt.timedelta(days=1), {}, 9_600).erlaubt)
        # Nach der Pause wieder frei
        self.assertTrue(self.rm.pruefe_order(kauf(), HEUTE + dt.timedelta(days=3), {}, 9_600).erlaubt)

    def test_2_pause_nach_verlust_am_freitag_gilt_am_montag(self):
        """Fund der zweiten Gegenpruefung: Die Pause zaehlte Kalendertage. Nach einem Verlust am Freitag
        war sie am Samstag vorbei und galt am Montag, dem naechsten Handelstag, nie."""
        freitag = dt.date(2024, 3, 8)
        self.assertEqual(freitag.weekday(), 4)
        self.rm.update(freitag - dt.timedelta(days=1), 10_000)
        self.rm.update(freitag, 9_600)                              # -4 % am Freitag
        montag = freitag + dt.timedelta(days=3)
        e = self.rm.pruefe_order(kauf(), montag, {}, 9_600)
        self.assertFalse(e.erlaubt)
        self.assertIn(f"Tagesverlust-Sperre bis {montag}", e.gruende[0])
        self.assertTrue(self.rm.pruefe_order(kauf(), montag + dt.timedelta(days=1), {}, 9_600).erlaubt)
        # Unter der Woche wie bisher: Verlust am Mittwoch sperrt bis Donnerstag
        self.assertEqual(handelstag_danach(dt.date(2024, 3, 6), 1), dt.date(2024, 3, 7))
        self.assertEqual(handelstag_danach(dt.date(2024, 3, 9), 1), dt.date(2024, 3, 11))    # Samstag -> Montag
        self.assertEqual(handelstag_danach(freitag, 0), freitag)

    # 3 Volatility-Aware Stops
    def test_3_stop_folgt_volatilitaet(self):
        self.assertEqual(self.rm.stop_kurs(100, 2), 94)          # 3 x ATR 2
        self.assertEqual(self.rm.stop_kurs(100, 4), 88)          # doppelte Vola, doppelter Abstand
        self.assertEqual(self.rm.stop_kurs(100, 2, richtung=-1), 106)
        p = Position("SPY", 10, 100, 94)
        self.rm.nachziehen(p, 110, 2)
        self.assertEqual(p.stop, 104)                            # nachgezogen
        self.rm.nachziehen(p, 101, 2)
        self.assertEqual(p.stop, 104)                            # nie zurueck
        h = pd.Series([11, 12, 13.0]); l = pd.Series([9, 10, 11.0]); c = pd.Series([10, 11, 12.0])
        self.assertAlmostEqual(atr(h, l, c, 2).iloc[-1], 2.0)

    # 4 Maximum Drawdown Guardian
    def test_4_drawdown_halbiert_und_sperrt(self):
        self.rm.e.max_tagesverlust = 1.0                          # Tagesverlust-Sperre hier ausblenden
        self.rm.update(HEUTE + dt.timedelta(days=1), 11_000)    # neuer Hoechststand
        self.rm.update(HEUTE + dt.timedelta(days=10), 9_800)    # -10,9 %
        e = self.rm.pruefe_order(kauf(), HEUTE + dt.timedelta(days=11), {}, 9_800)
        self.assertTrue(e.erlaubt)
        self.assertEqual(e.menge, 9)                             # halbes Risiko: 49 / 5 = 9
        self.rm.update(HEUTE + dt.timedelta(days=20), 8_700)    # -20,9 %
        self.assertFalse(self.rm.pruefe_order(kauf(), HEUTE + dt.timedelta(days=21), {}, 8_700).erlaubt)
        self.rm.drawdown_entsperren()
        self.assertTrue(self.rm.pruefe_order(kauf(), HEUTE + dt.timedelta(days=21), {}, 8_700).erlaubt)

    # 5 Correlation Risk Manager
    def test_5_klumpenrisiko(self):
        korr = pd.DataFrame([[1, 0.9, 0.1], [0.9, 1, 0.1], [0.1, 0.1, 1]],
                            index=["SPY", "QQQ", "GLD"], columns=["SPY", "QQQ", "GLD"])
        pos = {"SPY": Position("SPY", 30, 100, 95, "Aktien USA", "Test")}   # Risiko 150
        # QQQ haengt an SPY: gemeinsam max 2 % = 200 -> nur noch 50 frei -> 10 Stueck
        e = self.rm.pruefe_order(kauf("QQQ", markt="Tech"), HEUTE, pos, 10_000, korrelationen=korr)
        self.assertEqual(e.menge, 10)
        # GLD ist unabhaengig -> volle 20 Stueck
        e = self.rm.pruefe_order(kauf("GLD", markt="Rohstoffe"), HEUTE, pos, 10_000, korrelationen=korr)
        self.assertEqual(e.menge, 20)

    # 6 Spread Protection
    def test_6_spread(self):
        self.assertFalse(self.rm.pruefe_order(kauf(), HEUTE, {}, 10_000, spread=0.01).erlaubt)
        self.assertFalse(self.rm.pruefe_order(kauf(), HEUTE, {}, 10_000, spread=0.004,
                                              normaler_spread=0.001).erlaubt)
        self.assertTrue(self.rm.pruefe_order(kauf(), HEUTE, {}, 10_000, spread=0.0015,
                                             normaler_spread=0.001).erlaubt)

    # 7 Slippage Protection
    def test_7_slippage(self):
        self.assertAlmostEqual(self.rm.limitkurs(kauf(kurs=100)), 101)
        self.assertAlmostEqual(self.rm.limitkurs(Order("SPY", -1, 100)), 99)
        self.assertTrue(self.rm.pruefe_fill(kauf(kurs=100), 100.8))
        self.assertFalse(self.rm.pruefe_fill(kauf(kurs=100), 102))
        self.assertEqual(self.rm.fehler_in_folge, 1)              # zaehlt als technischer Fehler

    # 8 Event Risk Lock
    def test_8_event_sperre(self):
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "termine.csv"
            datei.write_text("datum;ereignis;wichtigkeit\n2026-12-09;FOMC;hoch\n2026-12-01;Kleinkram;niedrig\n",
                             encoding="utf-8")
            rm = RisikoManager(termine=lade_termine(datei))
        rm.update(dt.date(2026, 12, 1), 10_000)
        self.assertTrue(rm.pruefe_order(kauf(), dt.date(2026, 12, 1), {}, 10_000).erlaubt)  # niedrig zaehlt nicht
        self.assertTrue(rm.pruefe_order(kauf(), dt.date(2026, 12, 7), {}, 10_000).erlaubt)
        self.assertFalse(rm.pruefe_order(kauf(), dt.date(2026, 12, 8), {}, 10_000).erlaubt)  # Tag davor
        self.assertFalse(rm.pruefe_order(kauf(), dt.date(2026, 12, 9), {}, 10_000).erlaubt)  # Termintag
        self.assertTrue(rm.pruefe_order(kauf(), dt.date(2026, 12, 10), {}, 10_000).erlaubt)

    # 9 Exposure Budgeting
    def test_9_exposure_budget(self):
        pos = {"QQQ": Position("QQQ", 50, 100, 99, "Aktien USA", "Test")}   # 5.000 = 50 % im Markt
        e = self.rm.pruefe_order(kauf(), HEUTE, pos, 10_000)
        self.assertEqual(e.menge, 10)                              # Markt max 60 % -> nur 1.000 frei
        voll = {t: Position(t, 25, 100, 99, m, "Test")
                for t, m in [("A", "x"), ("B", "y"), ("C", "z"), ("D", "w")]}  # 100 % investiert
        self.assertFalse(self.rm.pruefe_order(kauf(markt="neu"), HEUTE, voll, 10_000).erlaubt)

    # 10 Emergency Kill Switch
    def test_10_kill_switch(self):
        """Awas Entscheidung vom 22.11.2026: Drei technische Fehler in Folge sperren nur Kaeufe. Schliessen bleibt
        erlaubt. Der Notaus (stoppt alles) kommt nur noch von Hand."""
        for _ in range(3):
            self.rm.pruefe_kurs("SPY", float("nan"))
        self.assertFalse(self.rm.ist_notaus())
        self.assertTrue(self.rm.kaufsperre)
        e = self.rm.pruefe_order(kauf(), HEUTE, {}, 10_000)
        self.assertFalse(e.erlaubt)
        self.assertIn("Kaufsperre: 3 technische Fehler in Folge, zuletzt: SPY: ungueltiger Kurs nan", e.gruende[0])
        self.assertTrue(self.rm.pruefe_order(Order("SPY", -1, 100, oeffnet=False), HEUTE, {}, 10_000).erlaubt)
        self.rm.erfolg_melden()                                    # ein gueltiger Kurs hebt die Sperre NICHT auf
        self.assertTrue(self.rm.kaufsperre)
        self.rm.kaufsperre_aufheben()
        self.assertTrue(self.rm.pruefe_order(kauf(), HEUTE, {}, 10_000).erlaubt)
        # Der Notaus von Hand stoppt weiter alles, auch das Schliessen
        self.rm.notaus_ausloesen("von Hand")
        self.assertFalse(self.rm.pruefe_order(Order("SPY", -1, 100, oeffnet=False), HEUTE, {}, 10_000).erlaubt)

    def test_10_kill_switch_datei_und_fehlerzaehler(self):
        with tempfile.TemporaryDirectory() as ordner:
            notaus, sperre = Path(ordner) / "NOTAUS.txt", Path(ordner) / "KAUFSPERRE.txt"
            rm = RisikoManager(notaus_datei=notaus, kaufsperre_datei=sperre)
            notaus.write_text("von Hand")                          # manueller Notaus
            self.assertTrue(rm.ist_notaus())
            rm.notaus_zuruecksetzen()
            self.assertFalse(notaus.exists())

            def kaputte_order():
                raise ConnectionError("Broker nicht erreichbar")
            for _ in range(3):
                rm.sicher_ausfuehren(kaputte_order)
            self.assertFalse(rm.ist_notaus())
            self.assertFalse(notaus.exists())                      # kein Notaus mehr aus technischen Fehlern
            self.assertTrue(rm.kaufsperre)
            self.assertTrue(sperre.exists())                       # bleibt auch nach Neustart bestehen
            self.assertIn("3 technische Fehler in Folge", sperre.read_text(encoding="utf-8"))
            neu = RisikoManager(notaus_datei=notaus, kaufsperre_datei=sperre)
            self.assertTrue(neu.kaufsperre)
            self.assertFalse(neu.ist_notaus())
            self.assertIn("KAUFSPERRE.txt vorhanden (", neu.kaufsperre_grund)
            self.assertIn("Broker nicht erreichbar", neu.kaufsperre_grund)
            neu.update(HEUTE, 10_000)
            self.assertFalse(neu.pruefe_order(kauf(), HEUTE, {}, 10_000).erlaubt)
            self.assertTrue(neu.pruefe_order(Order("SPY", -1, 100, oeffnet=False), HEUTE, {}, 10_000).erlaubt)
            neu.kaufsperre_aufheben()                              # von Hand, wenn der Grund bekannt ist
            self.assertFalse(sperre.exists())
            self.assertFalse(RisikoManager(kaufsperre_datei=sperre).kaufsperre)

    def test_10_kaufsperre_ohne_schreibbare_datei_gilt_in_diesem_lauf(self):
        """Laesst sich KAUFSPERRE.txt nicht schreiben, darf das den Lauf nicht abbrechen (der Fehler kaeme mitten
        aus der Pruefung eines Kurses). Die Sperre gilt dann im Lauf, und der Fehler steht da."""
        with tempfile.TemporaryDirectory() as ordner:
            sperre = Path(ordner) / "KAUFSPERRE.txt"
            rm = RisikoManager(kaufsperre_datei=sperre)
            with mock.patch.object(Path, "open", side_effect=PermissionError("gesperrt")):
                for _ in range(3):
                    self.assertFalse(rm.pruefe_kurs("SPY", -1.0))
            self.assertTrue(rm.kaufsperre)
            self.assertIn("PermissionError: gesperrt", rm.alarm_nicht_gespeichert)
            self.assertTrue(any("ist aber morgen nicht mehr da" in z for z in rm.protokoll))
            self.assertFalse(sperre.exists())
            # Liegt unter dem Namen schon etwas (hier ein Ordner), sperrt das weiter, auch im naechsten Lauf
            sperre.mkdir()
            rm2 = RisikoManager(kaufsperre_datei=sperre)
            rm2.kaufsperre_ausloesen("Probe")
            self.assertTrue(rm2.alarm_nicht_gespeichert)
            self.assertTrue(any("was unter dem Namen schon liegt, sperrt weiter" in z for z in rm2.protokoll))
            self.assertTrue(RisikoManager(kaufsperre_datei=sperre).kaufsperre)

    def test_10_neuer_alarm_haengt_seinen_grund_an(self):
        """Ein zweiter Alarm ueberschreibt den ersten Grund nicht (Fund der Gegenpruefung vom 22.11.2026): Er kommt
        als eigene Zeile in KAUFSPERRE.txt und steht im Protokoll. Derselbe Grund kommt nicht zweimal."""
        with tempfile.TemporaryDirectory() as ordner:
            sperre = Path(ordner) / "KAUFSPERRE.txt"
            sperre.write_text("2026-11-20 21:00  Strategy Decay: erster Alarm\n", encoding="utf-8")
            rm = RisikoManager(kaufsperre_datei=sperre)
            rm.kaufsperre_ausloesen("Strategy Decay: zweiter Alarm")
            rm.kaufsperre_ausloesen("Strategy Decay: zweiter Alarm")       # gleicher Grund, keine neue Zeile
            zeilen = sperre.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(zeilen), 2)
            self.assertIn("erster Alarm", zeilen[0])
            self.assertIn("zweiter Alarm", zeilen[1])
            self.assertIn("erster Alarm", rm.kaufsperre_grund)
            self.assertIn("zweiter Alarm", rm.kaufsperre_grund)
            self.assertEqual(sum("KAUFSPERRE (weiterer Grund): Strategy Decay: zweiter Alarm" in z
                                 for z in rm.protokoll), 1)
            neu = RisikoManager(kaufsperre_datei=sperre)                    # naechster Lauf: zuletzt der neue Grund
            self.assertIn("2 Eintraege, zuletzt: ", neu.kaufsperre_grund)
            self.assertIn("zweiter Alarm", neu.kaufsperre_grund)
            for _ in range(5):                                             # Fehler 4 und 5 schreiben nichts dazu
                neu.pruefe_kurs("SPY", -1.0)
            self.assertEqual(len(sperre.read_text(encoding="utf-8").splitlines()), 3)
            self.assertEqual(sum("weiterer Grund): 3 technische Fehler" in z for z in neu.protokoll), 1)

    def test_10_beide_kaufsperren_zusammen(self):
        """Endet die Serie der Orderfehler, gilt eine Kaufsperre aus einem Alarm weiter, und das Protokoll sagt es."""
        rm = RisikoManager()
        rm.update(HEUTE, 10_000)
        for _ in range(3):
            rm.orderfehler_melden("SPY: KAUF, Order abgelehnt")
        rm.kaufsperre_ausloesen("Strategy Decay: Probe")
        self.assertEqual(rm.kaufsperre_grund, "Strategy Decay: Probe; 3 Orderfehler in Folge")
        rm.ordererfolg_melden()
        self.assertTrue(rm.kaufsperre)
        self.assertEqual(rm.kaufsperre_grund, "Strategy Decay: Probe")
        self.assertIn("Die Kaufsperre aus dem Alarm gilt weiter.", rm.protokoll[-1])
        self.assertFalse(rm.pruefe_order(kauf(), HEUTE, {}, 10_000).erlaubt)

    def test_10_orderfehler_serie_sperrt_nur_kaeufe(self):
        """Eine Serie gescheiterter Orders endet nicht durch einen gueltigen Kurs, sondern nur durch eine
        bestaetigte Order. Nach drei in Folge gilt die Kaufsperre, NICHT der Notaus: Schliessen bleibt erlaubt."""
        with tempfile.TemporaryDirectory() as ordner:
            datei = Path(ordner) / "NOTAUS.txt"
            rm = RisikoManager(notaus_datei=datei)
            rm.update(HEUTE, 10_000)
            for nummer in (1, 2):
                rm.orderfehler_melden("SPY: KAUF, Order abgelehnt, Code 10018")
                rm.erfolg_melden()                                  # ein gueltiger Kurs dazwischen
                self.assertEqual(rm.orderfehler_in_folge, nummer)
                self.assertFalse(rm.kaufsperre)
                self.assertTrue(rm.pruefe_order(kauf(), HEUTE, {}, 10_000).erlaubt)
            rm.orderfehler_melden("SPY: KAUF, keine Antwort")
            self.assertTrue(rm.kaufsperre)
            e = rm.pruefe_order(kauf(), HEUTE, {}, 10_000)
            self.assertFalse(e.erlaubt)
            self.assertIn("Kaufsperre: 3 Orderfehler in Folge", e.gruende[0])
            self.assertTrue(rm.pruefe_order(Order("SPY", -1, 100, oeffnet=False), HEUTE, {}, 10_000).erlaubt)
            self.assertFalse(rm.ist_notaus())                       # kein Notaus, die Datei entsteht nicht
            self.assertFalse(datei.exists())
            self.assertTrue(any(z.startswith("Orderfehler 3/3: ") for z in rm.protokoll))
            self.assertEqual(sum("KAUFSPERRE" in z for z in rm.protokoll), 1)
            rm.orderfehler_melden("SPY: KAUF, Order abgelehnt")     # der vierte meldet die Sperre nicht noch einmal
            self.assertEqual(sum("KAUFSPERRE" in z for z in rm.protokoll), 1)
            rm.ordererfolg_melden()                                 # ausgefuehrt und beim Broker bestaetigt
            self.assertEqual(rm.orderfehler_in_folge, 0)
            self.assertTrue(rm.pruefe_order(kauf(), HEUTE, {}, 10_000).erlaubt)

    def test_ohne_stop_kein_einstieg(self):
        self.assertFalse(self.rm.pruefe_order(Order("SPY", 1, 100), HEUTE, {}, 10_000).erlaubt)


class TestStopRisikoAbKauf(unittest.TestCase):
    """Bleibt der Stop am Kauf liegen (Notbremse), zaehlen die Budgets als Stop-Risiko nur den Einsatz.
    Sonst waere jeder Kursgewinn "Risiko", und nach einem laengeren Anstieg ginge kein neuer Kauf mehr durch."""

    def setUp(self):
        self.standard = RisikoManager(RisikoEinstellungen())
        self.ab_kauf = RisikoManager(RisikoEinstellungen(stop_risiko_ab_kauf=True))
        for rm in (self.standard, self.ab_kauf):
            rm.update(HEUTE, 10_000)

    def test_standard_ist_aus_und_gehoert_zur_notbremse(self):
        self.assertFalse(RisikoEinstellungen().stop_risiko_ab_kauf)
        self.assertTrue(NOTBREMSE["stop_risiko_ab_kauf"])
        self.assertEqual(sorted(NOTBREMSE), ["sperre_nach_stop_tage", "stop_nachziehen", "stop_risiko_ab_kauf"])
        RisikoEinstellungen(**NOTBREMSE)                                    # alle drei Namen gibt es wirklich

    def test_einsatz_risiko_zaehlt_keine_kursgewinne(self):
        p = Position("SPY", 30, 100, 95)
        self.assertEqual((p.stop_risiko, p.einsatz_risiko), (150, 150))     # am Kauf sind beide gleich
        p.kurs = 120
        self.assertEqual((p.stop_risiko, p.einsatz_risiko), (750, 150))     # 20 Gewinn je Stueck sind kein Einsatz
        p.kurs = 97
        self.assertEqual((p.stop_risiko, p.einsatz_risiko), (60, 60))       # unter dem Kauf: nur noch der Rest
        p.kurs = 94
        self.assertEqual((p.stop_risiko, p.einsatz_risiko), (0, 0))         # schon unter dem Stop
        kurz = Position("SPY", -30, 100, 105, kurs=80)                      # Short: Der Stop liegt ueber dem Kurs
        self.assertEqual((kurz.stop_risiko, kurz.einsatz_risiko), (750, 150))

    def test_budget_fuer_alle_stop_risiken(self):
        # SPY: 30 Stueck zu 100 gekauft, Stop 95, Kurs jetzt 120. Bis zum Stop sind es 750 = 7,5 % des Kontos.
        pos = {"SPY": Position("SPY", 30, 100, 95, "Aktien USA", "Test", kurs=120)}
        gold = kauf("GLD", markt="Rohstoffe")
        e = self.standard.pruefe_order(gold, HEUTE, pos, 10_000)
        self.assertFalse(e.erlaubt)                                         # Budget 5 % = 500 ist schon ueberzogen
        self.assertTrue(any("Gesamtrisiko-Budget" in g for g in e.gruende))
        e = self.ab_kauf.pruefe_order(gold, HEUTE, pos, 10_000)
        self.assertEqual(e.menge, 20)                                       # Einsatz 150, es bleiben 350 frei
        # Das Budget selbst gilt weiter: Drei Positionen mit je 150 Einsatz lassen von den 500 nur noch 50 frei
        viele = {t: Position(t, 10, 100, 85, m, "Test", kurs=130) for t, m in [("A", "x"), ("B", "y"), ("C", "z")]}
        e = self.ab_kauf.pruefe_order(gold, HEUTE, viele, 10_000)
        self.assertEqual(e.menge, 10)
        self.assertTrue(any("Gesamtrisiko-Budget" in g for g in e.gruende))

    def test_budget_fuer_einen_klumpen(self):
        korr = pd.DataFrame([[1, 0.9], [0.9, 1]], index=["SPY", "QQQ"], columns=["SPY", "QQQ"])
        pos = {"SPY": Position("SPY", 30, 100, 95, "Aktien USA", "Test", kurs=108)}    # bis zum Stop 390
        qqq = kauf("QQQ", markt="Tech")
        self.assertFalse(self.standard.pruefe_order(qqq, HEUTE, pos, 10_000, korrelationen=korr).erlaubt)
        e = self.ab_kauf.pruefe_order(qqq, HEUTE, pos, 10_000, korrelationen=korr)
        self.assertEqual(e.menge, 10)                                       # Klumpen 2 % = 200, Einsatz 150, frei 50


class TestBacktestDemo(unittest.TestCase):
    def test_demo_laeuft(self):
        import backtest_mit_risiko as b
        daten = b.demo_daten(list(b.WERTE), "2015-01-01", tage=800)
        df = b.backtest(daten, RisikoManager())
        self.assertEqual(len(df), 800)
        self.assertTrue((df["konto"] > 0).all())


if __name__ == "__main__":
    unittest.main()
