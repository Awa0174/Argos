"""
Tests fuer paper_trading_mt5.py OHNE MetaTrader: ein nachgebautes "Fake-MT5" spielt den Broker.
Start:  python -m unittest test_paper_trading.py -v
Prueft die Logik (Demo-Pflicht, Lots, Stops, Risiko-Schicht), nicht die echte Verbindung.
"""
import contextlib
import datetime as dt
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np
import pandas as pd

import paper_trading_mt5 as pt
import regeln as rg
from risiko import FASSUNGEN, NOTBREMSE


def regeln_attrappe(investiert, regeln=("SMA 200 (SPY)",)):
    """Ersetzt die Regel-Zentrale: alle Symbole bekommen dieselbe Entscheidung."""
    def frage(symbole):
        text = {True: "1 von 1 freigegebenen Regeln sagen investiert", False: "0 von 1 freigegebenen Regeln "
                "sagen investiert", None: "Regel ohne aktuelle Daten"}[investiert]
        stimmen = [{"regel": "21 Multi-Timeframe", "bereich": "Gold-Signale", "ziel": "GLD", "mt5": "XAUUSD",
                    "freigegeben": False, "gewicht": 1.0, "datum": dt.datetime(2026, 11, 19), "fehler": ""}]
        return {s: rg.Entscheidung(s, investiert, text, list(regeln)) for s in symbole}, stimmen
    return frage


class FakeMT5:
    ACCOUNT_TRADE_MODE_DEMO, ACCOUNT_TRADE_MODE_REAL = 0, 2
    TIMEFRAME_D1 = 16408
    TRADE_ACTION_DEAL, TRADE_ACTION_SLTP = 1, 6
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    ORDER_TIME_GTC = 0
    ORDER_FILLING_FOK, ORDER_FILLING_IOC, ORDER_FILLING_RETURN = 0, 1, 2
    TRADE_RETCODE_DONE = 10009

    def __init__(self, trend=+1, demo=True, positionen=None, letzte_kerze=None, antwort=None):
        """letzte_kerze: Tag der juengsten Tageskerze (sonst feste Kerzen, die im August 2025 enden).
        antwort: was order_send zurueckgibt - eine Zahl (Code einer Ablehnung), "nichts" (None) oder ein Fehler."""
        self.modus = 0 if demo else 2
        self.gesendet = []
        self.positionen = positionen or []
        self.antwort = antwort
        self.fehler = (1, "Success")
        rng = np.random.default_rng(3)
        n = 600
        close = 4000 * np.exp(np.cumsum(rng.normal(0.002 * trend, 0.008, n)))
        t0 = int(dt.datetime(2024, 1, 1).timestamp())
        if letzte_kerze is not None:
            t0 = int(dt.datetime.combine(letzte_kerze, dt.time()).timestamp()) - (n - 1) * 86400
        self.rates = np.zeros(n, dtype=[("time", "i8"), ("open", "f8"), ("high", "f8"), ("low", "f8"),
                                        ("close", "f8"), ("tick_volume", "i8"), ("spread", "i4"),
                                        ("real_volume", "i8")])
        self.rates["time"] = t0 + np.arange(n) * 86400
        self.rates["close"] = close
        self.rates["open"] = close * 0.999
        self.rates["high"] = close * 1.006
        self.rates["low"] = close * 0.994
        self.rates["spread"] = 50                         # 50 Punkte a 0.01 = 0.5
        self.letzter = float(close[-1])

    def initialize(self): return True
    def shutdown(self): pass
    def last_error(self): return self.fehler
    def account_info(self):
        return NS(login=123, company="Testbroker", server="Demo", currency="EUR",
                  equity=10_000.0, balance=10_000.0, trade_mode=self.modus)
    def symbol_select(self, s, an): return True
    def symbols_get(self, group=""): return [NS(name="US500", description="S&P 500")]
    def copy_rates_from_pos(self, s, tf, start, n): return self.rates[-n:]
    def symbol_info(self, s):
        # 1 Lot = 1 x Index, 1 Punkt Bewegung = 1 EUR
        return NS(trade_tick_value=0.01, trade_tick_size=0.01, volume_min=0.1, volume_max=100,
                  volume_step=0.1, filling_mode=2, digits=2, point=0.01)
    def symbol_info_tick(self, s): return NS(bid=self.letzter - 0.25, ask=self.letzter + 0.25)
    def positions_get(self, **k): return self.positionen
    def order_send(self, anfrage):
        self.gesendet.append(anfrage)
        if isinstance(self.antwort, Exception):
            raise self.antwort
        if self.antwort == "nichts":
            return None
        if self.antwort is not None:
            return NS(retcode=self.antwort, comment="rejected", price=0)
        return NS(retcode=self.TRADE_RETCODE_DONE, comment="done", price=anfrage.get("price", 0))


class TestPaperTrading(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.alt_ordner, self.alt_zustand = pt.ORDNER, pt.ZUSTAND
        pt.ORDNER = Path(self.ordner.name)
        pt.ZUSTAND = pt.ORDNER / "paper_zustand.json"
        pt.SYMBOLE = {"US500": "Aktien USA"}
        self.alt_frage = pt.regel_entscheidungen
        # Die Tests pruefen beide Fassungen der Risiko-Schicht. Ohne Angabe gilt hier "standard", egal was oben
        # in paper_trading_mt5.py gerade eingestellt ist. Die Tests zur Notbremse stellen selbst um.
        self.eingestellt = pt.RISIKO_FASSUNG
        fassung = mock.patch.object(pt, "RISIKO_FASSUNG", "standard")
        fassung.start()
        self.addCleanup(fassung.stop)
        # Die Kerzen des Fake-MT5 enden im August 2025. Wie alt Kerzen sein duerfen, prueft ein eigener Test,
        # der diese Grenze wieder einschaltet.
        kerzen = mock.patch.object(pt, "MAX_KERZEN_ALTER_TAGE", 10**6)
        kerzen.start()
        self.addCleanup(kerzen.stop)

    def tearDown(self):
        pt.ORDNER, pt.ZUSTAND, pt.mt5 = self.alt_ordner, self.alt_zustand, None
        pt.regel_entscheidungen = self.alt_frage
        self.ordner.cleanup()

    def regeln(self, investiert, **k):
        pt.regel_entscheidungen = regeln_attrappe(investiert, **k)

    def test_echtgeldkonto_wird_verweigert(self):
        pt.mt5 = FakeMT5(demo=False)
        with self.assertRaises(SystemExit) as e:
            pt.tageslauf(handeln=True)
        self.assertIn("KEIN Demokonto", str(e.exception))

    def test_trockenlauf_sendet_nichts(self):
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)
        aktionen = pt.tageslauf(handeln=False, heute=dt.date.today())
        self.assertEqual(f.gesendet, [])
        self.assertEqual(aktionen[0]["aktion"], "KAUF")
        self.assertFalse((pt.ORDNER / "paper_protokoll.csv").exists())

    def test_kauf_mit_stop_und_risiko_groesse(self):
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)
        pt.tageslauf(handeln=True, heute=dt.date.today())
        self.assertEqual(len(f.gesendet), 1)
        o = f.gesendet[0]
        self.assertEqual(o["type"], f.ORDER_TYPE_BUY)
        self.assertLess(o["sl"], o["price"])
        # Verlust bis Stop hoechstens 1 % von 10.000 EUR (Lot-Wert 1 EUR pro Punkt)
        self.assertLessEqual(o["volume"] * (o["price"] - o["sl"]), 100 + 1e-6)
        self.assertAlmostEqual(o["volume"] * 10 % 1, 0)       # Vielfaches von 0.1 Lot
        self.assertTrue((pt.ORDNER / "paper_protokoll.csv").exists())
        self.assertTrue((pt.ORDNER / "vorhersagen.csv").exists())   # 18

    def test_abwaertstrend_kein_kauf_offene_position_schliessen(self):
        pos = NS(symbol="US500", magic=pt.MAGIC, volume=0.5, price_open=4000, sl=3800, tp=0,
                 price_current=3000, ticket=7)
        self.regeln(False)
        pt.mt5 = f = FakeMT5(trend=-1, positionen=[pos])
        pt.tageslauf(handeln=True, heute=dt.date.today())
        self.assertEqual(len(f.gesendet), 1)
        self.assertEqual(f.gesendet[0]["type"], f.ORDER_TYPE_SELL)
        self.assertEqual(f.gesendet[0]["position"], 7)

    def test_fremde_positionen_werden_ignoriert(self):
        fremd = NS(symbol="US500", magic=999, volume=1, price_open=1, sl=0, tp=0, price_current=1, ticket=1)
        self.regeln(False)
        pt.mt5 = f = FakeMT5(trend=-1, positionen=[fremd])
        pt.tageslauf(handeln=True, heute=dt.date.today())
        self.assertEqual(f.gesendet, [])

    def test_notaus_datei_blockiert_kauf(self):
        (Path(self.ordner.name) / "NOTAUS.txt").write_text("Test", encoding="utf-8")
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)
        aktionen = pt.tageslauf(handeln=True, heute=dt.date.today())
        self.assertEqual(f.gesendet, [])
        self.assertIn("Notaus", aktionen[0]["info"])

    def _zustand(self):
        return json.loads(pt.ZUSTAND.read_text(encoding="utf-8"))

    def _protokoll(self):
        _kopf, zeilen, _ = rg.protokoll_zeilen(pt.ORDNER / "paper_protokoll.csv")
        return [z[2] for z in zeilen]                            # Spalte "aktion"

    def test_notaus_bricht_den_lauf_nicht_ab_wenn_eine_position_zu_schliessen_waere(self):
        """Fund der kleinen Gegenpruefung: Lag NOTAUS.txt im Ordner und sagten die Regeln 'raus', endete der
        Lauf mit einer Python-Fehlermeldung. Zustand, Kontostand und Protokoll wurden nicht geschrieben, und
        das naechste Symbol kam nicht mehr dran. Der Notaus stoppt alles - aber er sagt es und schreibt mit."""
        (pt.ORDNER / "NOTAUS.txt").write_text("Test", encoding="utf-8")
        self.regeln(False)
        pt.mt5 = f = FakeMT5(trend=-1, positionen=[self._position()])
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(f.gesendet, [])                         # nichts geht an den Broker
        self.assertEqual([a["aktion"] for a in aktionen], ["SCHLIESSEN NICHT AUSGEFUEHRT"])
        self.assertTrue(aktionen[0]["info"].startswith("NOTAUS aktiv, es wird nichts gesendet; "))
        self.assertIn("Schliessen NICHT ausgefuehrt (NOTAUS aktiv, es wird nichts gesendet), Position bleibt offen, "
                      "Stop 3800 liegt beim Broker", text)
        self.assertIn("NOTAUS ist aktiv: Notaus-Datei vorhanden", text)
        self.assertIn("Offen bleibt: US500.", text)
        self.assertIn("Entsperren: die Datei NOTAUS.txt loeschen", text)
        self.assertEqual(self._zustand()["offen"], ["US500"])    # alles ist mitgeschrieben
        self.assertEqual(self._protokoll(), ["SCHLIESSEN NICHT AUSGEFUEHRT"])
        self.assertTrue((pt.ORDNER / "paper_konto.csv").exists())
        # Der Trockenlauf zeigt dasselbe: Auch er sagt, dass der echte Lauf nichts senden wuerde
        aktionen, text = self._status(handeln=False, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["SCHLIESSEN NICHT AUSGEFUEHRT"])
        # Ohne die Datei wird wie immer verkauft
        (pt.ORDNER / "NOTAUS.txt").unlink()
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["SCHLIESSEN"])
        self.assertEqual([o["type"] for o in f.gesendet], [f.ORDER_TYPE_SELL])
        self.assertNotIn("NOTAUS", text)

    def test_notaus_setzt_auch_keinen_fehlenden_stop_und_sagt_das_laut(self):
        (pt.ORDNER / "NOTAUS.txt").write_text("Test", encoding="utf-8")
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position(sl=0.0)])
        with mock.patch.object(pt, "RISIKO_FASSUNG", "notbremse"):
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(f.gesendet, [])
        self.assertEqual([a["aktion"] for a in aktionen], ["STOP SETZEN NICHT AUSGEFUEHRT"])
        self.assertIn("Stop NICHT gesetzt (NOTAUS aktiv, es wird nichts gesendet). ACHTUNG: Die Position hat "
                      "KEINEN Stop. Bitte in MT5 selbst einen setzen.", text)

    def test_abgelehnte_order_steht_nicht_als_ausgefuehrt_in_status_und_protokoll(self):
        """Fund der kleinen Gegenpruefung: Lehnte der Broker ab, standen trotzdem 'KAUF 0.1 Lot' und 'fehlenden
        Stop gesetzt' in der Statuszeile und KAUF im Protokoll. Nur die Risiko-Zeile zeigte die Ablehnung."""
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, antwort=10006)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(len(f.gesendet), 1)                     # versucht wurde es
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF NICHT AUSGEFUEHRT"])
        self.assertIn("KAUF NICHT ausgefuehrt (vom Broker abgelehnt, Code 10006 rejected)", text)
        self.assertNotIn("-> KAUF 0", text)
        self.assertEqual(self._protokoll(), ["KAUF NICHT AUSGEFUEHRT"])
        self.assertEqual(self._zustand()["offen"], [])
        self.assertFalse((pt.ORDNER / "vorhersagen.csv").exists())           # kein Einstieg, keine Vorhersage
        # Position ohne Stop, und der Broker lehnt das Setzen ab: Die Zeile darf nicht "gesetzt" sagen
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position(sl=0.0)], antwort=10006)
        with mock.patch.object(pt, "RISIKO_FASSUNG", "notbremse"):
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["STOP SETZEN NICHT AUSGEFUEHRT"])
        self.assertNotIn("fehlenden Stop gesetzt", text)
        self.assertIn("Stop NICHT gesetzt (vom Broker abgelehnt, Code 10006 rejected). ACHTUNG: Die Position hat "
                      "KEINEN Stop.", text)
        # Schliessen abgelehnt: Die Position bleibt offen und gemerkt
        self.regeln(False)
        pt.mt5 = f = FakeMT5(trend=-1, positionen=[self._position()], antwort=10006)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["SCHLIESSEN NICHT AUSGEFUEHRT"])
        self.assertIn("Schliessen NICHT ausgefuehrt (vom Broker abgelehnt, Code 10006 rejected), Position bleibt "
                      "offen, Stop 3800 liegt beim Broker", text)
        self.assertEqual(self._zustand()["offen"], ["US500"])
        # Im Trockenlauf bleibt die Zeile, wie sie war: Sie zeigt, was der Lauf tun WUERDE
        for datei in pt.ORDNER.iterdir():
            datei.unlink()
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1, antwort=10006)
        aktionen, text = self._status(handeln=False, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])

    def test_order_ohne_antwort_oder_mit_fehler_zaehlt_als_nicht_ausgefuehrt(self):
        self.regeln(True)
        for antwort, zeile in (("nichts", "MT5 hat die Order nicht angenommen"),
                               (ConnectionError("Verbindung weg"), "order_send: ConnectionError")):
            for datei in pt.ORDNER.iterdir():
                datei.unlink()
            pt.mt5 = FakeMT5(trend=+1, antwort=antwort)
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
            self.assertEqual([a["aktion"] for a in aktionen], ["KAUF NICHT AUSGEFUEHRT"], antwort)
            self.assertIn("KAUF NICHT ausgefuehrt (Senden gescheitert, siehe Risiko-Zeilen)", text)
            self.assertIn("Risiko: Technischer Fehler 1/3: ", text)
            self.assertIn(zeile, text)
            self.assertEqual(self._zustand()["offen"], [])

    def test_positionen_nicht_abfragbar_heisst_nichts_tun_und_nichts_merken(self):
        """Fund der kleinen Gegenpruefung: Scheiterte die Abfrage der Positionen, hielt der Lauf jede offene
        Position fuer ausgestoppt und merkte sich eine falsche Pause."""
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 19))  # kauft
        vorher = pt.ZUSTAND.read_text(encoding="utf-8")
        self.assertEqual(self._zustand()["offen"], ["US500"])
        pt.mt5 = f = FakeMT5(trend=+1)
        f.positionen, f.fehler = None, (-10004, "No IPC connection")
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertEqual((aktionen, f.gesendet), ([], []))
        self.assertIn("ABBRUCH: MT5 nennt die offenen Positionen nicht ((-10004, 'No IPC connection')).", text)
        self.assertEqual(pt.ZUSTAND.read_text(encoding="utf-8"), vorher)     # keine falsche Pause gemerkt
        # None OHNE Fehler heisst dagegen schlicht "keine Positionen": Dann ist die Position wirklich weg
        pt.mt5 = f = FakeMT5(trend=+1)
        f.positionen = None
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertNotIn("ABBRUCH", text)
        self.assertEqual(self._zustand()["ausgestoppt"], ["US500"])

    def test_zustand_nicht_schreibbar_bricht_den_lauf_nicht_ab(self):
        """Fund der kleinen Gegenpruefung: Scheiterte das Speichern direkt nach einem ausgefuehrten Kauf, endete
        der Lauf dort. Jetzt laeuft er zu Ende und sagt, was beim Broker ausgefuehrt, aber nicht gemerkt ist."""
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)

        def gesperrt(*a, **k):
            raise PermissionError("Datei gesperrt")
        with mock.patch.object(pt, "zustand_speichern", gesperrt):
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])
        self.assertEqual(len(f.gesendet), 1)
        self.assertIn("ACHTUNG: paper_zustand.json liess sich nicht schreiben (PermissionError: Datei gesperrt).", text)
        self.assertIn("Heute beim Broker ausgefuehrt, aber NICHT gemerkt: Kauf US500.", text)
        self.assertEqual(self._protokoll(), ["KAUF"])            # das Protokoll gibt es trotzdem
        self.assertFalse(pt.ZUSTAND.exists())
        # Zweiter Start gleich danach: Die Position ist beim Broker zu sehen, es wird nichts doppelt gekauft
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position()])
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertFalse(any(o.get("type") == f.ORDER_TYPE_BUY for o in f.gesendet))
        self.assertEqual(self._zustand()["offen"], ["US500"])
        self.assertNotIn("liess sich nicht schreiben", text)

    def test_unlesbarer_zustand_sagt_was_zu_tun_ist_und_sendet_nichts(self):
        self.regeln(True)
        for inhalt in ("", "{halb", "[1, 2]"):
            pt.ZUSTAND.write_text(inhalt, encoding="utf-8")
            pt.mt5 = f = FakeMT5(trend=+1)
            with self.assertRaises(SystemExit) as e:
                pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 19))
            self.assertIn("es wurde nichts gesendet: paper_zustand.json laesst sich nicht lesen", str(e.exception))
            self.assertIn("umbenennen (nicht loeschen)", str(e.exception))
            self.assertEqual(f.gesendet, [])

    def test_alte_tageskerzen_von_mt5_werden_uebersprungen(self):
        """Beobachtung der kleinen Gegenpruefung: Wie alt die Tageskerzen von MT5 sind, wurde nie geprueft.
        Stop und Groesse eines Kaufs waeren dann aus Kursen von frueher gerechnet worden."""
        heute = dt.date(2026, 11, 19)
        self.regeln(True)
        with mock.patch.object(pt, "MAX_KERZEN_ALTER_TAGE", rg.MAX_DATEN_ALTER_TAGE):
            for alter, kauft in ((1, True), (5, True), (6, False), (454, False)):
                for datei in pt.ORDNER.iterdir():
                    datei.unlink()
                pt.mt5 = f = FakeMT5(trend=+1, letzte_kerze=heute - dt.timedelta(days=alter))
                aktionen, text = self._status(handeln=True, heute=heute)
                self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"] if kauft else [], alter)
                self.assertEqual(len(f.gesendet), int(kauft), alter)
                self.assertEqual("Tageskerzen von MT5 veraltet" in text, not kauft, alter)
            # Auch eine offene Position wird dann nicht angefasst: lieber nichts tun (der Stop liegt beim Broker)
            self.regeln(False)
            pt.mt5 = f = FakeMT5(trend=-1, positionen=[self._position()], letzte_kerze=heute - dt.timedelta(days=30))
            aktionen, text = self._status(handeln=True, heute=heute)
            self.assertEqual((aktionen, f.gesendet), ([], []))
            self.assertIn("(letzte vom 20.10.2026, 30 Tage alt) -> uebersprungen", text)
            self.assertEqual(self._zustand()["offen"], ["US500"])            # sie gilt weiter als offen

    def test_status_zeile_erklaert_warum_nichts_passiert(self):
        import contextlib, io
        self.regeln(False)
        pt.mt5 = FakeMT5(trend=-1)
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            aktionen = pt.tageslauf(handeln=False, heute=dt.date.today())
        text = puffer.getvalue()
        self.assertEqual(aktionen, [])
        self.assertIn("Status je Symbol:", text)
        self.assertIn("0 von 1 freigegebenen Regeln", text)
        self.assertIn("kein Einstieg", text)
        self.assertIn("Schattenregeln", text)

    def test_unklare_lage_kauft_nicht_und_schliesst_nicht(self):
        pos = NS(symbol="US500", magic=pt.MAGIC, volume=0.5, price_open=4000, sl=3800, tp=0,
                 price_current=3000, ticket=7)
        self.regeln(None)
        pt.mt5 = f = FakeMT5(trend=-1, positionen=[pos])
        pt.tageslauf(handeln=True, heute=dt.date.today())
        self.assertFalse(any(o.get("type") == f.ORDER_TYPE_SELL for o in f.gesendet))
        pt.mt5 = f = FakeMT5(trend=+1)
        self.assertEqual([a for a in pt.tageslauf(handeln=True, heute=dt.date.today()) if a["aktion"] == "KAUF"], [])

    def test_regel_zentrale_kaputt_heisst_nichts_tun(self):
        def kaputt(symbole):
            raise RuntimeError("kein Netz")
        pt.regel_entscheidungen = kaputt
        pt.mt5 = f = FakeMT5(trend=+1)
        pt.tageslauf(handeln=True, heute=dt.date.today())
        self.assertEqual(f.gesendet, [])

    def test_ausgefallene_datenquelle_schliesst_keine_position(self):
        """Die echte Frage an die Regel-Zentrale, aber die Datenquelle der freigegebenen Regel faellt aus."""
        def kein_netz(demo):
            raise ConnectionError("Yahoo nicht erreichbar")
        eintrag = {"freigegeben": True, "ziel": "SPY", "mt5": "US500", "handelbar": True, "params": {"sma": 200}}
        alt = rg.freigabe_laden, dict(rg.QUELLEN)
        rg.freigabe_laden = lambda *a, **k: {"geprueft_am": "2026-11-19T10:00", "regeln": {"SMA 200 (SPY)": eintrag}}
        rg.QUELLEN.clear()
        rg.QUELLEN["Grundregel"] = kein_netz
        try:
            entscheidungen, stimmen = pt.regel_entscheidungen(["US500"])
            self.assertEqual(stimmen, [])
            self.assertIsNone(entscheidungen["US500"].investiert)
            pos = NS(symbol="US500", magic=pt.MAGIC, volume=0.5, price_open=4000, sl=3800, tp=0,
                     price_current=4100, ticket=7)
            pt.mt5 = f = FakeMT5(trend=+1, positionen=[pos])
            pt.tageslauf(handeln=True, heute=dt.date.today())
            self.assertFalse(any(o.get("type") == f.ORDER_TYPE_SELL for o in f.gesendet))
        finally:
            rg.freigabe_laden = alt[0]
            rg.QUELLEN.clear()
            rg.QUELLEN.update(alt[1])

    def test_alte_zusatzdaten_werden_abends_gemeldet_und_die_position_bleibt(self):
        """Fund (mittel): Eine Regel mit Zusatzdaten stimmte abends mit beliebig alten Zusatzdaten ab.
        Jetzt gibt sie keine Stimme ab, der Lauf sagt warum, und eine offene Position wird gehalten."""
        def quelle(demo):
            regeln, hinweise = rg._grundregel(True)
            for r in regeln:
                r.staende = [rg.DatenStand("Makro-Zahlen von FRED", pd.Timestamp.today() - pd.Timedelta(days=30),
                                           rg.MAX_DATEN_ALTER_TAGE, "python makro_starten.py --neu-laden")]
            return regeln, hinweise
        eintrag = {"freigegeben": True, "ziel": "SPY", "mt5": "US500", "handelbar": True, "params": {"sma": 200}}
        alt = rg.freigabe_laden, dict(rg.QUELLEN)
        rg.freigabe_laden = lambda *a, **k: {"geprueft_am": "2026-11-19T10:00", "regeln": {"SMA 200 (SPY)": eintrag}}
        rg.QUELLEN.clear()
        rg.QUELLEN["Grundregel"] = quelle
        try:
            puffer = io.StringIO()
            with contextlib.redirect_stdout(puffer):
                entscheidungen, stimmen = pt.regel_entscheidungen(["US500"])
            text = puffer.getvalue()
            self.assertIn("2 Zusatzquelle(n) sind zu alt", text)
            self.assertIn("SMA 200 (SPY): Makro-Zahlen von FRED: Stand", text)
            self.assertIn("Erneuern: python makro_starten.py --neu-laden", text)
            self.assertTrue(all(z["gewicht"] is None and z["fehler"].startswith(rg.VERALTET) for z in stimmen))
            self.assertIsNone(entscheidungen["US500"].investiert)
            pos = NS(symbol="US500", magic=pt.MAGIC, volume=0.5, price_open=4000, sl=3800, tp=0,
                     price_current=4100, ticket=7)
            pt.mt5 = f = FakeMT5(trend=-1, positionen=[pos])
            with contextlib.redirect_stdout(io.StringIO()):
                pt.tageslauf(handeln=True, heute=dt.date.today())
            self.assertEqual([o for o in f.gesendet if o.get("type") in (f.ORDER_TYPE_SELL, f.ORDER_TYPE_BUY)], [])
        finally:
            rg.freigabe_laden = alt[0]
            rg.QUELLEN.clear()
            rg.QUELLEN.update(alt[1])

    def test_verfallene_freigabe_stimmt_abends_nicht_mehr_mit(self):
        """Der Abendlauf laesst eine Freigabe selbst verfallen, auch wenn kein Gesamt-Lauf mehr laeuft."""
        import contextlib, io

        def frage(tage_her):
            tag = (dt.date.today() - dt.timedelta(days=tage_her)).isoformat()
            eintrag = {"freigegeben": True, "ziel": "GLD", "mt5": "XAUUSD", "handelbar": True,
                       "params": {"sma": 200}, "nicht_neu_geprueft_seit": tag}
            rg.freigabe_laden = lambda *a, **k: {"geprueft_am": tag + "T10:00", "regeln": {"SMA 200 (GLD)": eintrag}}
            puffer = io.StringIO()
            with contextlib.redirect_stdout(puffer):
                entscheidungen, stimmen = pt.regel_entscheidungen(["XAUUSD"])
            return entscheidungen["XAUUSD"], stimmen, puffer.getvalue()

        alt = rg.freigabe_laden, dict(rg.QUELLEN)
        rg.QUELLEN.clear()
        rg.QUELLEN["Grundregel"] = lambda demo: rg._grundregel(True)
        try:
            e, stimmen, text = frage(60)
            self.assertIs(e.investiert, False)
            self.assertEqual(e.text, "keine freigegebene Regel")
            self.assertFalse(any(z["freigegeben"] for z in stimmen if z["regel"] == "SMA 200 (GLD)"))
            self.assertIn("Freigabe verfallen", text)
            self.assertIn("60 Tage alt", text)
            # Innerhalb der Frist zaehlt die Freigabe noch (die Demo-Kurse sind alt, also 'unklar' statt 'raus')
            e, stimmen, text = frage(10)
            self.assertNotEqual(e.text, "keine freigegebene Regel")
            self.assertTrue(any(z["freigegeben"] for z in stimmen if z["regel"] == "SMA 200 (GLD)"))
            self.assertNotIn("verfallen", text)
            self.assertNotIn("Tage alt", text)
        finally:
            rg.freigabe_laden = alt[0]
            rg.QUELLEN.clear()
            rg.QUELLEN.update(alt[1])

    def test_im_holdout_durchgefallene_regel_stimmt_abends_nicht_mit_auch_wenn_die_liste_es_nicht_weiss(self):
        """Fund der zweiten Gegenpruefung: Bricht die Schlusspruefung zwischen Tresor und Freigabe-Liste ab,
        stand die durchgefallene Regel weiter als freigegeben in der Liste, und der Abendlauf hat sie
        gehandelt. Jetzt schaut der Abendlauf selbst in den Tresor."""
        import contextlib, io, tempfile
        from pathlib import Path

        import validierung as v

        heute = dt.date.today().isoformat()
        eintrag = {"freigegeben": True, "ziel": "GLD", "mt5": "XAUUSD", "handelbar": True, "params": {"sma": 200}}
        alt = rg.freigabe_laden, dict(rg.QUELLEN), rg.ORDNER
        rg.freigabe_laden = lambda *a, **k: {"geprueft_am": heute + "T10:00", "regeln": {"SMA 200 (GLD)": eintrag}}
        rg.QUELLEN.clear()
        rg.QUELLEN["Grundregel"] = lambda demo: rg._grundregel(True)
        try:
            with tempfile.TemporaryDirectory() as ordner:
                rg.ORDNER = Path(ordner)

                def frage():
                    puffer = io.StringIO()
                    with contextlib.redirect_stdout(puffer):
                        entscheidungen, stimmen = pt.regel_entscheidungen(["XAUUSD"])
                    return entscheidungen["XAUUSD"], stimmen, puffer.getvalue()

                e, stimmen, text = frage()                       # ohne Tresor: die Freigabe zaehlt
                self.assertTrue(any(z["freigegeben"] for z in stimmen if z["regel"] == "SMA 200 (GLD)"))
                self.assertNotIn("Holdout", text)
                v.HoldoutTresor(Path(ordner) / rg.TRESOR).oeffnen("SMA 200 (GLD)", {"sma": 200}, "2024-01-02", {
                    "tuer": rg.TUER, "am": "2026-11-20 12:00", "sharpe": 0.1, "bestanden": False})
                e, stimmen, text = frage()
                self.assertIs(e.investiert, False)
                self.assertEqual(e.text, "keine freigegebene Regel")
                self.assertFalse(any(z["freigegeben"] for z in stimmen if z["regel"] == "SMA 200 (GLD)"))
                self.assertIn("In der Schlusspruefung (Holdout) durchgefallen", text)
                # Ein beschaedigter Tresor haelt den Abendlauf nicht auf, wird aber gemeldet
                (Path(ordner) / rg.TRESOR).write_text("{kaputt", encoding="utf-8")
                e, stimmen, text = frage()
                self.assertIn("ist nicht lesbar", text)
                self.assertTrue(any(z["freigegeben"] for z in stimmen if z["regel"] == "SMA 200 (GLD)"))
        finally:
            rg.freigabe_laden, rg.ORDNER = alt[0], alt[2]
            rg.QUELLEN.clear()
            rg.QUELLEN.update(alt[1])

    def _position(self, **k):
        return NS(**{**dict(symbol="US500", magic=pt.MAGIC, volume=0.5, price_open=4000, sl=3800, tp=0,
                            price_current=4100, ticket=7), **k})

    def _status(self, **k):
        import contextlib, io
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            aktionen = pt.tageslauf(**k)
        return aktionen, puffer.getvalue()

    def test_selbst_verkaufte_position_gilt_nicht_als_ausgestoppt(self):
        """Die Regeln sagen 'raus', der Abendlauf verkauft selbst. Sagen sie am naechsten Abend wieder
        'investiert', muss gekauft werden: Ein eigener Verkauf ist kein Stop."""
        self.regeln(False)
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position()])
        pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([o["type"] for o in f.gesendet], [f.ORDER_TYPE_SELL])
        zustand = json.loads(pt.ZUSTAND.read_text(encoding="utf-8"))
        self.assertEqual(zustand["offen"], [])                      # verkauft, also nicht mehr offen
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)                              # naechster Abend: keine Position mehr
        aktionen = pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])
        self.assertEqual([o["type"] for o in f.gesendet], [f.ORDER_TYPE_BUY])

    def test_echter_stop_sperrt_weiter_den_wiedereinstieg(self):
        """Gegenprobe: Verschwindet eine Position OHNE unseren Verkauf (Stop beim Broker), bleibt die
        Sperre: kein neuer Kauf, bis die Regeln einmal 'raus' gesagt haben."""
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 19))     # kauft
        self.assertEqual(json.loads(pt.ZUSTAND.read_text(encoding="utf-8"))["offen"], ["US500"])
        pt.mt5 = f = FakeMT5(trend=+1)                              # naechster Abend: Position ist weg
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertEqual((aktionen, f.gesendet), ([], []))
        self.assertIn("wurde ausgestoppt", text)
        self.regeln(False)                                          # Regeln sagen einmal 'raus' ...
        pt.mt5 = FakeMT5(trend=+1)
        pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 21))
        self.regeln(True)                                           # ... danach darf wieder gekauft werden
        pt.mt5 = f = FakeMT5(trend=+1)
        self.assertEqual([a["aktion"] for a in pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 22))], ["KAUF"])

    # ---- Notbremse (HYPOTHESEN.md): fester Stop, nach einem Stop 14 Handelstage Pause.
    def test_eingestellt_ist_seit_dem_20_11_2026_die_notbremse(self):
        """Awa hat am 20.11.2026 nach der Messung entschieden: Im Paper Trading (Demokonto) gilt die Notbremse.
        Wer die Zeile in paper_trading_mt5.py aendert, merkt es hier: Das braucht wieder Awas ausdrueckliches Ja."""
        self.assertEqual(self.eingestellt, "notbremse")
        self.assertIn(self.eingestellt, FASSUNGEN)

    def test_standard_fassung_der_risiko_schicht_ist_unveraendert(self):
        self.assertEqual(pt.RISIKO_FASSUNG, "standard")          # in setUp gewaehlt
        self.assertEqual(FASSUNGEN, {"standard": {}, "notbremse": NOTBREMSE})
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position(sl=100)])   # Stop weit unter dem Kurs
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["STOP NACHZIEHEN"])
        self.assertEqual([o["action"] for o in f.gesendet], [f.TRADE_ACTION_SLTP])
        self.assertNotIn("ist eingeschaltet", text)

    def test_unbekannte_fassung_startet_gar_nicht(self):
        pt.mt5 = f = FakeMT5(trend=+1)
        with mock.patch.object(pt, "RISIKO_FASSUNG", "Notbremse "), self.assertRaises(SystemExit) as e:
            pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertIn("Unbekannte RISIKO_FASSUNG", str(e.exception))
        self.assertIn("standard, notbremse", str(e.exception))
        self.assertEqual(f.gesendet, [])

    def test_notbremse_zieht_den_stop_nicht_nach(self):
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position(sl=100)])
        with mock.patch.object(pt, "RISIKO_FASSUNG", "notbremse"):
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual((aktionen, f.gesendet), ([], []))
        self.assertIn("Position halten (Stop 100 bleibt, wo er beim Kauf lag)", text)
        self.assertIn('Risiko-Schicht: Fassung "notbremse" ist eingeschaltet (sperre_nach_stop_tage=14, '
                      "stop_nachziehen=False, stop_risiko_ab_kauf=True)", text)

    def test_notbremse_setzt_einen_fehlenden_stop(self):
        """Ohne Stop bleibt keine Position, auch nicht mit festem Stop (z. B. in MT5 von Hand entfernt)."""
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position(sl=0.0)])
        with mock.patch.object(pt, "RISIKO_FASSUNG", "notbremse"):
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([(a["aktion"], a["info"]) for a in aktionen], [("STOP SETZEN", "Stop fehlte")])
        self.assertEqual([o["action"] for o in f.gesendet], [f.TRADE_ACTION_SLTP])
        self.assertGreater(f.gesendet[0]["sl"], 0)
        self.assertIn("fehlenden Stop gesetzt", text)

    def test_notbremse_pause_endet_nur_durch_zeit_nach_14_handelstagen(self):
        """Kauf am Donnerstag 19.11., am Freitag 20.11. ist die Position weg (Stop beim Broker). 14 Handelstage
        spaeter ist Donnerstag, der 10.12.: Erst an diesem Abend darf wieder gekauft werden. Dass die Regeln
        dazwischen einmal 'raus' sagen, verkuerzt die Pause nicht (im Standard waere sie damit erledigt)."""
        lauf = lambda tag, **k: self._status(handeln=True, heute=tag, **k)        # noqa: E731
        zustand = lambda: json.loads(pt.ZUSTAND.read_text(encoding="utf-8"))      # noqa: E731
        with mock.patch.object(pt, "RISIKO_FASSUNG", "notbremse"):
            self.regeln(True)
            pt.mt5 = FakeMT5(trend=+1)
            self.assertEqual([a["aktion"] for a in lauf(dt.date(2026, 11, 19))[0]], ["KAUF"])
            pt.mt5 = f = FakeMT5(trend=+1)                          # Freitag: Position ist weg
            aktionen, text = lauf(dt.date(2026, 11, 20))
            self.assertEqual((aktionen, f.gesendet), ([], []))
            self.assertIn("am 20.11.2026 ausgestoppt (14 Handelstage Pause, wieder moeglich ab dem Lauf am "
                          "10.12.2026)", text)
            self.assertEqual((zustand()["ausgestoppt"], zustand()["gestoppt_am"]),
                             (["US500"], {"US500": "2026-11-20"}))
            self.regeln(False)                                      # Montag: Die Regeln sagen einmal 'raus'
            pt.mt5 = FakeMT5(trend=+1)
            lauf(dt.date(2026, 11, 23))
            self.assertEqual(zustand()["ausgestoppt"], ["US500"])   # die Pause laeuft weiter
            self.regeln(True)
            pt.mt5 = f = FakeMT5(trend=+1)                          # Mittwoch 09.12.: 13. Handelstag, noch Pause
            aktionen, text = lauf(dt.date(2026, 12, 9))
            self.assertEqual((aktionen, f.gesendet), ([], []))
            self.assertIn("am 20.11.2026 ausgestoppt", text)
            pt.mt5 = f = FakeMT5(trend=+1)                          # Donnerstag 10.12.: Pause vorbei
            self.assertEqual([a["aktion"] for a in lauf(dt.date(2026, 12, 10))[0]], ["KAUF"])
            self.assertEqual((zustand()["offen"], zustand()["ausgestoppt"], zustand()["gestoppt_am"]),
                             (["US500"], [], {}))

    def test_notbremse_alter_zustand_ohne_datum_zaehlt_ab_heute(self):
        """Wer umstellt, waehrend ein Symbol nach altem Muster gesperrt ist: Die Pause zaehlt ab dem ersten
        Lauf, der das Datum kennt. Lieber zu lange pausieren als zu kurz."""
        for alt in ({}, {"gestoppt_am": {"US500": "kein Datum"}}, {"gestoppt_am": None}):
            with self.subTest(alt=alt):
                pt.ZUSTAND.write_text(json.dumps({"offen": [], "ausgestoppt": ["US500"], **alt}), encoding="utf-8")
                self.regeln(True)
                pt.mt5 = f = FakeMT5(trend=+1)
                with mock.patch.object(pt, "RISIKO_FASSUNG", "notbremse"):
                    aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertEqual((aktionen, f.gesendet), ([], []))
                self.assertIn("am 19.11.2026 ausgestoppt", text)
                gemerkt = json.loads(pt.ZUSTAND.read_text(encoding="utf-8"))
                self.assertEqual(gemerkt["gestoppt_am"], {"US500": "2026-11-19"})

    def test_standard_merkt_sich_den_tag_des_stops_und_sperrt_wie_bisher(self):
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 19))     # kauft
        pt.mt5 = FakeMT5(trend=+1)                                  # naechster Abend: Position ist weg
        _, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertIn("erst wieder, nachdem die Regeln einmal 'raus' sagten", text)
        gemerkt = json.loads(pt.ZUSTAND.read_text(encoding="utf-8"))
        self.assertEqual((gemerkt["ausgestoppt"], gemerkt["gestoppt_am"]), (["US500"], {"US500": "2026-11-20"}))
        pt.mt5 = f = FakeMT5(trend=+1)                              # viele Wochen spaeter: im Standard weiter gesperrt
        aktionen, _ = self._status(handeln=True, heute=dt.date(2027, 3, 1))
        self.assertEqual((aktionen, f.gesendet), ([], []))

    def test_abgelehnter_verkauf_bleibt_als_offen_gemerkt(self):
        class Lehnt_ab(FakeMT5):
            def order_send(self, anfrage):
                self.gesendet.append(anfrage)
                return NS(retcode=10006, comment="rejected", price=0)
        self.regeln(False)
        pt.mt5 = Lehnt_ab(trend=+1, positionen=[self._position()])
        _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(json.loads(pt.ZUSTAND.read_text(encoding="utf-8"))["offen"], ["US500"])
        self.assertIn("NICHT ausgefuehrt", text)

    def test_zustand_ist_gespeichert_auch_wenn_ein_protokoll_nicht_schreibbar_ist(self):
        """Datei in Excel offen oder kaputt: Das Mitschreiben darf den Lauf nicht abbrechen. Die Order ist
        dann schon beim Broker. Ohne gespeicherten Zustand wuerde morgen ein Stop nicht erkannt."""
        for kaputt in ("paper_protokoll.csv", pt.STIMMEN_DATEI, "paper_konto.csv"):
            with self.subTest(datei=kaputt):
                for alt in pt.ORDNER.iterdir():
                    alt.rmdir() if alt.is_dir() else alt.unlink()
                (pt.ORDNER / kaputt).mkdir()                        # ein Ordner statt der Datei: Schreiben scheitert
                self.regeln(True)
                pt.mt5 = f = FakeMT5(trend=+1)
                aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])
                self.assertEqual(len(f.gesendet), 1)
                self.assertEqual(json.loads(pt.ZUSTAND.read_text(encoding="utf-8"))["offen"], ["US500"])
                self.assertIn(f"WARNUNG: {kaputt}", text)
                if kaputt == pt.STIMMEN_DATEI:                   # die Stimmen des Abends sind nicht verloren
                    nachtrag = rg.nachtrag_datei(pt.ORDNER / kaputt)
                    self.assertEqual(len(rg.protokoll_zeilen(nachtrag)[1]), 1)
                    self.assertIn(f"stehen in {nachtrag.name}", text)

    def test_kontostand_wird_angehaengt_und_der_letzte_eintrag_des_tages_zaehlt(self):
        pt.konto_merken(dt.date(2026, 9, 1), 10000.0)
        pt.konto_merken(dt.date(2026, 9, 2), 10050.5)
        reihe = pt.konto_merken(dt.date(2026, 9, 2), 10060.25)            # zweiter Lauf am selben Tag
        self.assertEqual(reihe.to_dict(), {pd.Timestamp("2026-09-01"): 10000.0, pd.Timestamp("2026-09-02"): 10060.25})
        text = (pt.ORDNER / pt.KONTO_DATEI).read_text(encoding="utf-8")
        self.assertEqual(text.splitlines()[:2], ["datum;equity", "2026-09-01;10000.0"])
        self.assertEqual(len(text.splitlines()), 4)                       # nur angehaengt, nichts umgeschrieben

    def test_in_excel_gespeichertes_konto_wird_richtig_gelesen(self):
        """Fund der zweiten Gegenpruefung (mittel): '01.09.2026' wurde als Monat.Tag gelesen. Aus dem
        1. September wurde der 9. Januar, ohne jede Meldung; mit einem Tag nach dem 12. stuerzte das
        Mitschreiben ab, und der Verfalls-Check fiel jeden Abend aus."""
        datei = pt.ORDNER / pt.KONTO_DATEI
        datei.write_bytes("\ufeffdatum;equity\r\n01.09.2026;10000,5\r\n02.09.2026;10.012,37\r\n"
                          "14.09.2026;10100.0\r\n9/15/2026;10200\r\n16.09.2026;abc\r\n".encode("utf-8"))
        reihe = pt.konto_lesen()
        self.assertEqual(reihe.to_dict(), {pd.Timestamp("2026-09-01"): 10000.5, pd.Timestamp("2026-09-02"): 10012.37,
                                           pd.Timestamp("2026-09-14"): 10100.0})
        self.assertEqual(reihe.attrs["unlesbar"], 2)                      # nicht geraten, aber gezaehlt
        aus = io.StringIO()
        with contextlib.redirect_stdout(aus):
            neu = pt.konto_merken(dt.date(2026, 9, 17), 10300.0)
        self.assertEqual(neu.index[-1], pd.Timestamp("2026-09-17"))
        self.assertIn("2 Zeile(n) von paper_konto.csv lassen sich nicht lesen", aus.getvalue())
        self.assertIn(b"9/15/2026;10200", datei.read_bytes())             # die alte Zeile bleibt, wie sie ist

    def test_konto_mit_halber_zeile_nach_einem_abbruch(self):
        datei = pt.ORDNER / pt.KONTO_DATEI
        datei.write_bytes(b"datum;equity\n2026-09-01;10000.0\n2026-09-0")
        reihe = pt.konto_merken(dt.date(2026, 9, 3), 10020.0)
        self.assertEqual(list(reihe.index), [pd.Timestamp("2026-09-01"), pd.Timestamp("2026-09-03")])

    def test_konto_mit_fremder_kopfzeile_gibt_eine_deutsche_meldung(self):
        (pt.ORDNER / pt.KONTO_DATEI).write_text("Spalte1;Spalte2\nx;y\n", encoding="utf-8")
        with self.assertRaises(ValueError) as fehler:
            pt.konto_lesen()
        self.assertIn("erwartete Kopfzeile", str(fehler.exception))

    def test_handels_protokoll_eine_zeile_je_aktion(self):
        aktion = {"zeit": "2026-09-01 22:15", "symbol": "US500", "aktion": "KAUF", "lots": 0.1, "kurs": 5000.0,
                  "stop": 4900.0, "info": "Zeile 1\nZeile 2; mit Semikolon"}
        pt.protokoll([aktion])
        pt.protokoll([dict(aktion, aktion="VERKAUF")])
        kopf, zeilen, kaputt = rg.protokoll_zeilen(pt.ORDNER / "paper_protokoll.csv")
        self.assertEqual((kopf, kaputt), (pt.PROTOKOLL_SPALTEN, []))
        self.assertEqual([(z[2], z[6]) for z in zeilen], [("KAUF", "Zeile 1 Zeile 2; mit Semikolon"),
                                                          ("VERKAUF", "Zeile 1 Zeile 2; mit Semikolon")])
        with self.assertRaises(ValueError):
            pt.protokoll([dict(aktion, fremd=1)])

    def test_stimmen_werden_beim_handeln_mitgeschrieben(self):
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        pt.tageslauf(handeln=True, heute=dt.date.today())
        self.assertTrue((pt.ORDNER / pt.STIMMEN_DATEI).exists())

    def test_lots_runden(self):
        info = NS(volume_step=0.01, volume_min=0.01, volume_max=50)
        self.assertEqual(pt.lots_runden(0.1279, info), 0.12)
        self.assertEqual(pt.lots_runden(0.005, info), 0.0)
        self.assertEqual(pt.lots_runden(80, info), 50)


if __name__ == "__main__":
    unittest.main()
