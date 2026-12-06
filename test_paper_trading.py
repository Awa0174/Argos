"""
Tests fuer paper_trading_mt5.py OHNE MetaTrader: ein nachgebautes "Fake-MT5" spielt den Broker
(mt5_attrappe.py). Er merkt sich, was eine Order bewirkt, und kann Stoerungen spielen.
Start:  python -m unittest test_paper_trading.py -v
Prueft die Logik (Demo-Pflicht, Lots, Stops, Risiko-Schicht), nicht die echte Verbindung.
"""
import contextlib
import datetime as dt
import io
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

import numpy as np
import pandas as pd

import auftragsbuch as ab
import paper_trading_mt5 as pt
import regeln as rg
from mt5_attrappe import FakeMT5
from risiko import FASSUNGEN, NOTBREMSE


class BrokerWieEcht:
    """Reicht alles an den Fake-MT5 weiter, ist aber selbst KEIN FakeMT5. So laeuft der Weg, den der echte
    MetaTrader nimmt: Nur dort wird Aegis gefragt (paper_trading_mt5.senden)."""

    def __init__(self, innen):
        self._innen = innen

    def __getattr__(self, name):
        return getattr(self._innen, name)


def regeln_attrappe(investiert, regeln=("SMA 200 (SPY)",)):
    """Ersetzt die Regel-Zentrale: alle Symbole bekommen dieselbe Entscheidung."""
    def frage(symbole):
        text = {True: "1 von 1 freigegebenen Regeln sagen investiert", False: "0 von 1 freigegebenen Regeln "
                "sagen investiert", None: "Regel ohne aktuelle Daten"}[investiert]
        stimmen = [{"regel": "21 Multi-Timeframe", "bereich": "Gold-Signale", "ziel": "GLD", "mt5": "XAUUSD",
                    "freigegeben": False, "gewicht": 1.0, "datum": dt.datetime(2026, 11, 19), "fehler": ""}]
        return {s: rg.Entscheidung(s, investiert, text, list(regeln)) for s in symbole}, stimmen
    return frage


class TestPaperTrading(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.alt_ordner, self.alt_zustand = pt.ORDNER, pt.ZUSTAND
        pt.ORDNER = Path(self.ordner.name)
        pt.ZUSTAND = pt.ORDNER / "paper_zustand.json"
        # Auch regeln.py schaut nicht in den Projektordner: Dort liegen auf dem Laptop die echte Freigabe-Liste und
        # der echte Holdout-Tresor. Ein gescheiterter echter Holdout von SMA 200 (GLD) liess sonst einen Test hier
        # scheitern, nur auf dem Laptop (Fund der Gegenpruefung vom 22.11.2026)
        for name, wert in (("ORDNER", pt.ORDNER), ("FREIGABE_DATEI", pt.ORDNER / "regeln_freigabe.json")):
            umleitung = mock.patch.object(rg, name, wert)
            umleitung.start()
            self.addCleanup(umleitung.stop)
        pt.SYMBOLE = {"US500": "Aktien USA"}
        # Die Tests spielen meist feste Abende im November 2026 nach. Nach der echten Uhr laege das Ziel einer
        # Vorhersage (20 Handelstage voraus) ab dem 17.12.2026 in der Vergangenheit: Sie fiele weg, eine WARNUNG
        # stuende in der Ausgabe, und zwei Tests prueften nichts mehr (Fund der Gegenpruefung vom 22.11.2026).
        # Hier entsteht jede Vorhersage deshalb am Abend nach ihrer letzten Kerze, nicht nach der echten Uhr.
        echt = pt.VorhersageGedaechtnis

        class VorhersagenAmTestAbend(echt):
            def speichern(self, strategie, ticker, basis_datum, *rest, jetzt=None, **k):
                abend = pd.Timestamp(basis_datum).date() + dt.timedelta(days=1)
                jetzt = jetzt or dt.datetime.combine(abend, dt.time(21, 30), tzinfo=dt.timezone.utc)
                return super().speichern(strategie, ticker, basis_datum, *rest, jetzt=jetzt, **k)
        uhr = mock.patch.object(pt, "VorhersageGedaechtnis", VorhersagenAmTestAbend)
        uhr.start()
        self.addCleanup(uhr.stop)
        self.alt_frage = pt.regel_entscheidungen
        # Die Tests pruefen beide Fassungen der Risiko-Schicht. Ohne Angabe gilt hier "standard", egal was oben
        # in paper_trading_mt5.py gerade eingestellt ist. Die Tests zur Notbremse stellen selbst um.
        self.eingestellt = pt.RISIKO_FASSUNG
        fassung = mock.patch.object(pt, "RISIKO_FASSUNG", "standard")
        fassung.start()
        self.addCleanup(fassung.stop)
        # Dasselbe fuer Aegis: Die Tests laufen mit "beobachten", auch wenn im Programm "aus" eingestellt wird.
        self.eingestellt_aegis = pt.AEGIS_MODUS
        aegis = mock.patch.object(pt, "AEGIS_MODUS", "beobachten")
        aegis.start()
        self.addCleanup(aegis.stop)
        pt.AEGIS_OFFEN.clear()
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
        for antwort, zeile in (("nichts", "MT5 gab keine Antwort auf die Order"),
                               (ConnectionError("Verbindung weg"), "order_send: ConnectionError")):
            for datei in pt.ORDNER.iterdir():
                datei.unlink()
            pt.mt5 = FakeMT5(trend=+1, antwort=antwort)
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
            self.assertEqual([a["aktion"] for a in aktionen], ["KAUF NICHT AUSGEFUEHRT"], antwort)
            self.assertIn("KAUF NICHT ausgefuehrt (Senden gescheitert, siehe Risiko-Zeilen; nachgesehen: beim "
                          "Broker hat sich nichts geaendert)", text)
            self.assertIn("Risiko: Orderfehler 1/3: ", text)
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

    def test_kerzen_der_attrappe_haengen_nicht_an_der_zeitzone_des_rechners(self):
        """Fund vom Laptop (22.11.2026): Die Attrappe rechnete die Kerzen mit der Zeitzone des Rechners. In Berlin
        begann die letzte Kerze am Vortag um 23 Uhr, und zwei Tests scheiterten nur dort. MT5 liefert die Zeit des
        Brokers so, als waere sie UTC, tageskerzen() liest sie so zurueck: Der Tag muss ueberall derselbe sein.
        Dazu: Die heutige, noch laufende Kerze bleibt weg (die Attrappe fuehrt sie seit der Gegenpruefung)."""
        tag = dt.date(2026, 11, 1)
        zonen = ("Europe/Berlin", "America/New_York", "Pacific/Kiritimati", "UTC")
        if not hasattr(time, "tzset"):
            zonen = (None,)                                   # unter Windows nur die Zeitzone dieses Rechners
        verschoben = 0
        for zone in zonen:
            try:
                with mock.patch.dict(os.environ, {"TZ": zone} if zone else {}):
                    if zone:
                        time.tzset()
                    wirkt = zone in (None, "UTC") or time.timezone != 0 or time.altzone != 0
                    pt.mt5 = f = FakeMT5(letzte_kerze=tag)
                    kerzen = pt.tageskerzen("US500")
                    laufend = pd.to_datetime(f.copy_rates_from_pos("US500", 0, 0, 1)["time"], unit="s")
            finally:
                if zone:
                    time.tzset()                              # TZ ist wieder wie vorher: das auch Python sagen
            if not wirkt:
                continue                                      # ohne Zeitzonen-Daten rechnet der Rechner in UTC
            verschoben += zone not in (None, "UTC")
            self.assertEqual(kerzen.index[-1], pd.Timestamp(tag), zone)
            self.assertTrue((kerzen.index == kerzen.index.normalize()).all(), zone)     # jede Kerze um 0 Uhr
            self.assertEqual(list(laufend), [pd.Timestamp(tag) + pd.Timedelta(days=1)], zone)
        if zonen != (None,) and not verschoben:
            self.skipTest("Auf diesem Rechner fehlen die Daten der Zeitzonen")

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

    def test_kopf_nennt_den_laufzettel_der_freigabe(self):
        """Welcher Prueflauf hat die Regeln freigegeben, nach denen heute gehandelt wird? Die Kennung steht im
        Kopf jedes Abendlaufs. Aeltere Listen ohne Laufzettel gehen weiter."""
        liste = {"geprueft_am": "2026-11-20T22:00", "kuenstlich": False, "laufzettel": "P261120-210000-abcd",
                 "regeln": {"A": {"freigegeben": True, "params": {"sma": 200}}, "B": {"freigegeben": False}}}
        with mock.patch.object(rg, "freigabe_laden", return_value=liste):
            stand = pt.freigabe_stand()
        self.assertEqual((stand["laufzettel"], stand["freigegeben"]), ("P261120-210000-abcd", ["A"]))
        self.assertEqual(stand["aus_frueheren_laeufen"], {})
        del liste["laufzettel"]
        with mock.patch.object(rg, "freigabe_laden", return_value=liste):
            self.assertIsNone(pt.freigabe_stand()["laufzettel"])

    def test_kopf_nennt_regeln_aus_einem_frueheren_prueflauf(self):
        """Konnte eine freigegebene Regel im letzten Prueflauf nicht neu geprueft werden, stammt ihre Variante
        aus einem frueheren. Dann steht dessen Kennung da (Fund der Gegenpruefung vom 21.11.2026)."""
        liste = {"geprueft_am": "2026-11-20T22:00", "laufzettel": "P261120-210000-abcd",
                 "regeln": {"A": {"freigegeben": True, "laufzettel": "P261120-210000-abcd"},
                            "B": {"freigegeben": True, "laufzettel": "P261101-090000-0001",
                                  "nicht_neu_geprueft_seit": "2026-11-20"},
                            "C": {"freigegeben": True, "nicht_neu_geprueft_seit": "2026-11-20"},
                            "D": {"freigegeben": False, "laufzettel": "P261101-090000-0001"}}}
        with mock.patch.object(rg, "freigabe_laden", return_value=liste):
            stand = pt.freigabe_stand()
        self.assertEqual(stand["aus_frueheren_laeufen"], {"B": "P261101-090000-0001", "C": "unbekannt"})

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

    # ---- Brokerabgleich (Fahrplan vom 21.11.2026, Punkt 1): Auftragsbuch, Wiederanlauf, Serie der Orderfehler
    def _buch(self):
        return ab.lese(pt.ORDNER / ab.DATEI)[0]

    def _arten(self, lauf=-1):
        eintraege = self._buch()
        nummer = [e["lauf_id"] for e in eintraege if e["art"] == "LAUF"][lauf]
        return [(e["art"], e.get("klasse") or e.get("ergebnis") or "") for e in eintraege if e["lauf_id"] == nummer]

    def test_auftragsbuch_haelt_je_order_absicht_antwort_und_abgleich_fest(self):
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, schlupf=0.5)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(self._arten(), [("LAUF", ""), ("REGELN", ""), ("ABSICHT", ""), ("ANTWORT", "ausgefuehrt"),
                                         ("ABGLEICH", "bestaetigt"), ("SYMBOL", ""), ("LAUF_ENDE", "")])
        kopf, _, absicht, antwort, abgleich, symbol, ende = self._buch()
        self.assertEqual((kopf["modus"], kopf["tag"], kopf["risiko_fassung"], kopf["kuenstlich"]),
                         ("handeln", "2026-11-19", "standard", False))
        self.assertEqual(set(kopf["code"]), set(pt.CODE_DATEIEN))
        self.assertEqual(kopf["konto"], {"demo": True, "waehrung": "EUR", "equity": 10000.0})
        self.assertIn(f"Lauf {kopf['lauf_id']}", text)
        o = f.gesendet[0]
        self.assertEqual((absicht["aktion"], absicht["menge"], absicht["kurs"], absicht["stop"]),
                         ("KAUF", o["volume"], o["price"], o["sl"]))
        self.assertEqual(absicht["ask"] - absicht["bid"], 0.5)                # die Spanne im Augenblick der Order
        self.assertEqual(antwort["kurs"], o["price"] + 0.5)                   # der wirkliche Ausfuehrungskurs
        self.assertEqual(abgleich["nachher"], {"menge": o["volume"], "einstieg": o["price"] + 0.5, "stop": o["sl"]})
        # Ins Handelsprotokoll kommt der Kurs, zu dem wirklich gekauft wurde, nicht der angefragte
        self.assertEqual(aktionen[0]["kurs"], o["price"] + 0.5)
        self.assertEqual((symbol["symbol"], symbol["investiert"], symbol["regel_namen"]),
                         ("US500", True, ["SMA 200 (SPY)"]))
        self.assertIn("-> KAUF", symbol["status"])
        self.assertEqual(ende["positionen"], {"US500": abgleich["nachher"]})  # am Ende noch einmal nachgesehen
        self.assertEqual((ende["orderfehler_in_folge"], ende["notaus"], ende["zustand_gespeichert"]), (0, False, True))
        # Der Abendbericht ist geschrieben, und nirgends stehen Kontodaten
        bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
        self.assertIn(f"ARGOS ABENDBERICHT   Lauf {kopf['lauf_id']}", bericht)
        self.assertIn("Abgleich: bestaetigt.", bericht)
        self.assertIn("Schlupf 0.50", bericht)
        self.assertIn("Abendbericht: abendbericht.txt", text)
        for datei in (ab.DATEI, "abendbericht.txt", "abendberichte.jsonl"):
            inhalt = (pt.ORDNER / datei).read_text(encoding="utf-8")
            for verboten in ("Testbroker", "login", '"server"'):
                self.assertNotIn(verboten, inhalt, datei)

    def test_trockenlauf_schreibt_absicht_und_bericht_aber_sendet_nichts(self):
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)
        self._status(handeln=False, heute=dt.date(2026, 11, 19))
        self.assertEqual(f.gesendet, [])
        self.assertEqual(self._arten(), [("LAUF", ""), ("REGELN", ""), ("ABSICHT", ""), ("SYMBOL", ""),
                                         ("LAUF_ENDE", "")])
        self.assertEqual(self._buch()[0]["modus"], "trockenlauf")
        self.assertIn("TROCKENLAUF - es wurde nichts gesendet", (pt.ORDNER / "abendbericht.txt").read_text("utf-8"))
        self.assertEqual(ab.ungeklaert(self._buch()), [])                     # ein Trockenlauf laesst nichts offen

    def test_antwort_verloren_aber_gekauft_wird_beim_broker_erkannt(self):
        """Die Order kommt beim Broker an, die Antwort geht verloren. Frueher galt das als 'nicht ausgefuehrt':
        Der Zustand wusste nichts von der Position. Jetzt sieht der Lauf beim Broker nach."""
        # Heute, nicht ein fester Tag: Die Vorhersage nach dem Kauf zielt 20 Handelstage voraus und wird nur
        # gespeichert, wenn ihr Ziel nach der echten Uhr noch kommt. Mit dem 19.11.2026 scheiterte der Test ab dem
        # 17.12.2026 auf jedem Rechner (Fund der Gegenpruefung vom 22.11.2026)
        heute = dt.date.today()
        for stoerung in ("antwort_verloren", "fehler_danach", "zeit_abgelaufen_doch"):
            with self.subTest(stoerung=stoerung):
                for datei in pt.ORDNER.iterdir():
                    datei.unlink()
                self.regeln(True)
                pt.mt5 = f = FakeMT5(trend=+1, stoerung=stoerung)
                aktionen, text = self._status(handeln=True, heute=heute)
                self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])
                self.assertIn("die Antwort fehlte, aber beim Broker ist die Order wirksam geworden",
                              aktionen[0]["info"])
                self.assertEqual(self._zustand()["offen"], ["US500"])
                self.assertEqual(self._zustand()["orderfehler_in_folge"], 1)  # die verlorene Antwort bleibt ein Fehler
                self.assertIn("Risiko: Orderfehler 1/3: US500: KAUF", text)
                self.assertTrue((pt.ORDNER / "vorhersagen.csv").exists())
                self.assertEqual(self._arten()[2:5], [("ABSICHT", ""), ("ANTWORT", "keine_antwort"),
                                                      ("ABGLEICH", "nachtraeglich_ausgefuehrt")])
                f.stoerung = None                                             # naechster Abend: kein zweiter Kauf
                aktionen, text = self._status(handeln=True, heute=heute + dt.timedelta(days=1))
                self.assertEqual(len([o for o in f.gesendet if o.get("type") == f.ORDER_TYPE_BUY
                                      and o["action"] == f.TRADE_ACTION_DEAL]), 1)

    def test_teilausfuehrung_steht_mit_der_wirklichen_menge_im_protokoll(self):
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, stoerung="teilweise")
        f.symbol_info = lambda s: NS(trade_tick_value=0.01, trade_tick_size=0.01, volume_min=0.01, volume_max=100,
                                     volume_step=0.01, filling_mode=2, digits=2, point=0.01)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        gewollt = f.gesendet[0]["volume"]
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])
        self.assertLess(aktionen[0]["lots"], gewollt)
        self.assertEqual(aktionen[0]["lots"], f.positionen[0].volume)
        self.assertIn(f"nur {aktionen[0]['lots']} von {gewollt} Lot ausgefuehrt", aktionen[0]["info"])
        self.assertEqual(self._zustand()["offen"], ["US500"])
        self.assertEqual(self._arten()[3:5], [("ANTWORT", "teilweise"), ("ABGLEICH", "bestaetigt")])

    def test_kauf_ohne_stop_beim_broker_setzt_den_stop_sofort(self):
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, stoerungen=["ohne_stop"])
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([(a["aktion"], a["info"]) for a in aktionen][1], ("STOP SETZEN", "Stop fehlte nach dem Kauf"))
        self.assertEqual([o["action"] for o in f.gesendet], [f.TRADE_ACTION_DEAL, f.TRADE_ACTION_SLTP])
        self.assertEqual(f.positionen[0].sl, f.gesendet[0]["sl"])
        self.assertIn("Der Stop fehlte beim Broker und wurde sofort gesetzt", text)
        self.assertEqual(self._buch()[-1]["positionen"]["US500"]["stop"], f.gesendet[0]["sl"])
        # Laesst sich der Stop auch dann nicht setzen, sagt der Lauf es laut
        for datei in pt.ORDNER.iterdir():
            datei.unlink()
        pt.mt5 = f = FakeMT5(trend=+1, stoerungen=["ohne_stop", 10016])
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF", "STOP SETZEN NICHT AUSGEFUEHRT"])
        self.assertIn("ACHTUNG: Die Position hat KEINEN Stop beim Broker (vom Broker abgelehnt, Code 10016 rejected). "
                      "Bitte in MT5 selbst einen setzen.", text)
        bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
        self.assertIn("ACHTUNG: US500: Die Position hat am Ende des Laufs KEINEN Stop beim Broker.", bericht)

    def test_stop_aenderung_nur_scheinbar_erledigt_wird_bemerkt(self):
        """Der Broker meldet 'erledigt', der Stop liegt aber, wo er lag. Frueher stand STOP NACHZIEHEN im Protokoll."""
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position(sl=100)], stoerung="stop_bleibt")
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["STOP NACHZIEHEN NICHT AUSGEFUEHRT"])
        self.assertIn("Stop NICHT gesetzt (Broker meldet erledigt, aber der Stop liegt bei 100.0 statt", text)
        self.assertIn("Der bisherige Stop 100 bleibt.", text)
        self.assertEqual(self._arten()[3:5], [("ANTWORT", "ausgefuehrt"), ("ABGLEICH", "abweichung")])

    def test_ein_gueltiger_kurs_beendet_die_serie_der_orderfehler_nicht(self):
        """Kriterium aus dem Fahrplan. Frueher stellte jeder gueltige Kurs und jede beantwortete Order den Zaehler
        auf 0, und jeder Lauf begann bei 0: Die 3 war nie zu erreichen. Jetzt zaehlt die Serie ueber die Abende."""
        self.regeln(True)
        for abend, tag in enumerate((17, 18, 19), start=1):
            pt.mt5 = FakeMT5(trend=+1, antwort=10006)                         # gueltige Kurse, abgelehnte Order
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, tag))
            self.assertEqual([a["aktion"] for a in aktionen], ["KAUF NICHT AUSGEFUEHRT"])
            self.assertIn(f"Risiko: Orderfehler {abend}/3: US500: KAUF, Order abgelehnt, Code 10006 rejected", text)
            self.assertEqual(self._zustand()["orderfehler_in_folge"], abend)
        self.assertIn("KAUFSPERRE: 3 Orderfehler in Folge. Es wird nichts Neues gekauft.", text)
        self.assertFalse((pt.ORDNER / "NOTAUS.txt").exists())                 # kein Notaus: Der verboete auch Stops
        # Vierter Abend, der Broker ist wieder gesund: trotzdem kein Kauf, es wird nichts gesendet
        pt.mt5 = f = FakeMT5(trend=+1)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertEqual(([a["aktion"] for a in aktionen], f.gesendet), (["KEIN KAUF"], []))
        self.assertIn("Kaufsperre: 3 Orderfehler in Folge", aktionen[0]["info"])
        self.assertIn("python paper_trading_mt5.py --orderfehler-zuruecksetzen", text)
        self.assertEqual(self._zustand()["orderfehler_in_folge"], 3)
        # Von Hand aufheben: Danach wird wieder gekauft, und die bestaetigte Order beendet die Serie
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            pt.orderfehler_zuruecksetzen()
        self.assertIn("Orderfehler in Folge: 3 -> 0. Die Kaufsperre nach Orderfehlern ist damit aufgehoben.",
                      puffer.getvalue())
        self.assertNotIn("ACHTUNG", puffer.getvalue())
        pt.mt5 = f = FakeMT5(trend=+1)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 23))
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])
        self.assertEqual(self._zustand()["orderfehler_in_folge"], 0)

    def test_orderfehler_zuruecksetzen_sagt_dass_kaufsperre_txt_und_notaus_bleiben(self):
        """Fund der Gegenpruefung vom 22.11.2026: Die Meldung 'Eine Kaufsperre ist damit aufgehoben' stimmte nicht,
        wenn zugleich KAUFSPERRE.txt lag. Jetzt nennt sie genau, welche Sperre endet und welche bleibt."""
        pt.ZUSTAND.write_text(json.dumps({"offen": [], "ausgestoppt": [], "orderfehler_in_folge": 3}),
                              encoding="utf-8")
        (pt.ORDNER / "KAUFSPERRE.txt").write_text("2026-11-21 21:00  Strategy Decay: Probe\n", encoding="utf-8")
        (pt.ORDNER / "NOTAUS.txt").write_text("von Hand", encoding="utf-8")
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            pt.orderfehler_zuruecksetzen()
        text = puffer.getvalue()
        self.assertIn("Die Kaufsperre nach Orderfehlern ist damit aufgehoben.", text)
        self.assertIn("ACHTUNG: KAUFSPERRE.txt liegt noch im Ordner. Diese Kaufsperre aus einem Alarm gilt weiter", text)
        self.assertIn("ACHTUNG: NOTAUS.txt liegt noch im Ordner.", text)
        self.assertTrue((pt.ORDNER / "KAUFSPERRE.txt").exists())             # beide Dateien bleiben liegen
        self.assertTrue((pt.ORDNER / "NOTAUS.txt").exists())
        self.assertEqual(self._zustand()["orderfehler_in_folge"], 0)

    def test_notaus_und_kaufsperre_zugleich_nennt_beide(self):
        """Fund der Gegenpruefung vom 22.11.2026: Lagen NOTAUS.txt und KAUFSPERRE.txt zugleich, nannten Ausgabe,
        Abendbericht und Oberflaeche nur den Notaus. Wer NOTAUS.txt loeschte, erfuhr erst am naechsten Abend,
        dass die Kaufsperre noch gilt."""
        (pt.ORDNER / "NOTAUS.txt").write_text("von Hand", encoding="utf-8")
        (pt.ORDNER / "KAUFSPERRE.txt").write_text("2026-11-21 21:00  Strategy Decay: Probe\n", encoding="utf-8")
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)
        _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(f.gesendet, [])
        self.assertIn("NOTAUS ist aktiv", text)
        self.assertIn("Ausserdem gilt die KAUFSPERRE: KAUFSPERRE.txt vorhanden (2026-11-21 21:00  Strategy Decay: "
                      "Probe).", text)
        self.assertIn("Sie bleibt, wenn du NOTAUS.txt loeschst", text)
        self.assertNotIn("Schliessen und Stops setzen geht weiter", text)    # stimmt nicht, solange der Notaus gilt
        ende = self._buch()[-1]
        self.assertTrue(ende["notaus"] and ende["kaufsperre"])
        bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
        self.assertIn("ACHTUNG: NOTAUS ist aktiv", bericht)
        self.assertIn("ACHTUNG: Ausserdem ist die KAUFSPERRE aktiv: KAUFSPERRE.txt vorhanden", bericht)
        # Nur noch die Kaufsperre: Ausgabe und Bericht wie sonst
        (pt.ORDNER / "NOTAUS.txt").unlink()
        pt.mt5 = f = FakeMT5(trend=+1)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertEqual(([a["aktion"] for a in aktionen], f.gesendet), (["KEIN KAUF"], []))
        self.assertIn("KAUFSPERRE: KAUFSPERRE.txt vorhanden", text)
        self.assertNotIn("Ausserdem", text)
        self.assertIn("ACHTUNG: KAUFSPERRE ist aktiv", (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8"))

    def test_kaufsperre_laesst_schliessen_und_stops_zu_und_endet_mit_einer_bestaetigten_order(self):
        pt.ZUSTAND.write_text(json.dumps({"offen": ["US500"], "ausgestoppt": [], "orderfehler_in_folge": 3}),
                              encoding="utf-8")
        self.regeln(False)
        pt.mt5 = f = FakeMT5(trend=-1, positionen=[self._position()])
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["SCHLIESSEN"])
        self.assertEqual([o["type"] for o in f.gesendet], [f.ORDER_TYPE_SELL])
        self.assertEqual((self._zustand()["offen"], self._zustand()["orderfehler_in_folge"]), ([], 0))
        self.assertNotIn("KAUFSPERRE", text)                                  # die bestaetigte Order hat sie beendet

    def test_wiederanlauf_nach_absturz_mitten_im_kauf(self):
        """Der Lauf stuerzt ab, nachdem die Order beim Broker ist und bevor irgendetwas gemerkt wurde. Der naechste
        Lauf findet die offene Absicht im Auftragsbuch, sieht beim Broker nach und kauft nicht noch einmal."""
        class Absturz(FakeMT5):
            def order_send(self, anfrage):
                super().order_send(anfrage)
                raise KeyboardInterrupt                                       # kein Fehler, den der Lauf abfaengt
        self.regeln(True)
        pt.mt5 = broker = Absturz(trend=+1)
        with self.assertRaises(KeyboardInterrupt), contextlib.redirect_stdout(io.StringIO()):
            pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(self._arten(), [("LAUF", ""), ("REGELN", ""), ("ABSICHT", "")])   # kein Ende geschrieben
        self.assertFalse(pt.ZUSTAND.exists())
        self.assertEqual(len(ab.ungeklaert(self._buch())), 1)
        # Ein Trockenlauf klaert nichts, er weist nur darauf hin
        pt.mt5 = f = FakeMT5(trend=+1, positionen=broker.positionen)
        _, text = self._status(handeln=False, heute=dt.date(2026, 11, 20))
        self.assertIn("1 Auftrag/Auftraege frueherer Laeufe sind ohne Abschluss.", text)
        self.assertEqual(len(ab.ungeklaert(self._buch())), 1)
        # Der naechste echte Lauf klaert zuerst
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertIn("WIEDERANLAUF US500 KAUF", text)
        self.assertIn("Die Position ist beim Broker zu sehen", text)
        self.assertEqual(f.gesendet, [])                                      # kein zweiter Kauf
        self.assertEqual(self._zustand()["offen"], ["US500"])
        self.assertEqual(self._arten()[1], ("WIEDERANLAUF", "nachtraeglich_ausgefuehrt"))
        self.assertEqual(ab.ungeklaert(self._buch()), [])
        bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
        self.assertIn("Wiederanlauf (offene Auftraege frueherer Laeufe, zuerst geklaert):", bericht)

    def test_verkauf_der_erst_spaeter_wirksam_wird_gilt_nicht_als_stop(self):
        """Schliessen ohne klare Antwort, die Position ist am Abend noch da und am naechsten Abend weg. Frueher
        hielt der naechste Lauf das fuer einen Stop und pausierte das Symbol."""
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)
        self._status(handeln=True, heute=dt.date(2026, 11, 18))               # kauft
        self.regeln(False)
        f.stoerung = "zeit_abgelaufen"
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["SCHLIESSEN NICHT AUSGEFUEHRT"])
        self.assertEqual(self._zustand()["offen"], ["US500"])
        f.positionen.clear()                                                  # ueber Nacht fuehrt der Broker doch aus
        f.stoerung = None
        self.regeln(True)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertIn("WIEDERANLAUF US500 SCHLIESSEN", text)
        self.assertIn("Das zaehlt nicht als Stop", text)
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])           # keine Pause: Es wird wieder gekauft
        self.assertEqual(self._zustand()["ausgestoppt"], [])

    def test_abbruch_ohne_positionen_steht_im_auftragsbuch(self):
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)
        f.positionen, f.fehler = None, (-10004, "No IPC connection")
        self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(self._arten(), [("LAUF", ""), ("LAUF_ENDE", "")])
        self.assertEqual(self._buch()[-1]["abgebrochen"], "MT5 nennt die offenen Positionen nicht")
        self.assertIn("ACHTUNG: Der Lauf wurde abgebrochen", (pt.ORDNER / "abendbericht.txt").read_text("utf-8"))

    def test_zwei_eigene_positionen_im_selben_symbol_stehen_als_achtung_im_bericht(self):
        """Argos rechnet mit einer eigenen Position je Symbol. Liegen beim Broker zwei (zum Beispiel nach einem
        doppelten Kauf), darf das nicht still bleiben."""
        self.regeln(True)
        eins = NS(symbol="US500", magic=pt.MAGIC, volume=0.5, price_open=4000, sl=3800, tp=0,
                  price_current=4100, ticket=1)
        zwei = NS(symbol="US500", magic=pt.MAGIC, volume=0.2, price_open=4050, sl=3800, tp=0,
                  price_current=4100, ticket=2)
        pt.mt5 = FakeMT5(trend=+1, positionen=[eins, zwei])
        self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(self._buch()[-1]["positionen"]["US500"]["anzahl"], 2)
        self.assertIn("ACHTUNG: US500: 2 eigene Positionen im selben Symbol",
                      (pt.ORDNER / "abendbericht.txt").read_text("utf-8"))

    def test_eigene_position_in_einem_fremden_symbol_steht_als_achtung_im_bericht(self):
        """Eine Position mit der Kennzahl von Argos in einem Symbol, das nicht (mehr) in SYMBOLE steht, verwaltet
        der Abendlauf nicht. Der Bericht muss sie nennen."""
        self.regeln(False)
        alt_ = NS(symbol="US30", magic=pt.MAGIC, volume=0.1, price_open=40000, sl=39000, tp=0,
                  price_current=40100, ticket=7)
        pt.mt5 = FakeMT5(trend=+1, positionen=[alt_])
        self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertIn("US30", self._buch()[-1]["positionen"])
        self.assertIn("ACHTUNG: US30: Beim Broker liegt eine Position von Argos in einem Symbol, das nicht in",
                      (pt.ORDNER / "abendbericht.txt").read_text("utf-8"))

    def test_vorhersage_nicht_schreibbar_bricht_den_lauf_nach_dem_kauf_nicht_ab(self):
        (pt.ORDNER / "vorhersagen.csv").mkdir()
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual([a["aktion"] for a in aktionen], ["KAUF"])
        self.assertIn("WARNUNG: Die Vorhersage zu US500 konnte nicht gespeichert werden", text)
        self.assertRegex(text, r"gespeichert werden \((IsADirectoryError|PermissionError):")  # Linux | Windows
        self.assertNotIn("ValueError", text)                                  # wirklich der Schreibfehler
        self.assertEqual(self._protokoll(), ["KAUF"])                         # der Lauf lief zu Ende
        self.assertEqual(self._arten()[-1], ("LAUF_ENDE", ""))

    def test_probeorder_kauft_aendert_den_stop_und_schliesst(self):
        pt.mt5 = f = FakeMT5(trend=+1, schlupf=0.25)
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            self.assertTrue(pt.probeorder("US500"))
        self.assertEqual([o["action"] for o in f.gesendet],
                         [f.TRADE_ACTION_DEAL, f.TRADE_ACTION_SLTP, f.TRADE_ACTION_DEAL])
        self.assertEqual(f.gesendet[0]["volume"], 0.1)                        # die kleinste Menge
        self.assertLess(f.gesendet[1]["sl"], f.gesendet[0]["sl"])
        self.assertEqual(f.positionen, [])
        self.assertFalse(pt.ZUSTAND.exists())                                 # der Zustand des Abendlaufs bleibt
        self.assertEqual(self._buch()[0]["modus"], "probeorder")
        self.assertEqual([k for a, k in self._arten() if a == "ABGLEICH"], ["bestaetigt"] * 3)
        self.assertIn("ERGEBNIS: alle drei Schritte ausgefuehrt und beim Broker bestaetigt.", puffer.getvalue())
        self.assertIn("PROBEORDER (Demokonto, von Hand gestartet)", (pt.ORDNER / "abendbericht.txt").read_text("utf-8"))
        # Ein Schritt nur scheinbar erledigt: Die Probe sagt es
        pt.mt5 = f = FakeMT5(trend=+1, stoerungen=[None, "stop_bleibt"])
        with contextlib.redirect_stdout(puffer):
            self.assertFalse(pt.probeorder("US500"))
        self.assertEqual(f.positionen, [])                                    # geschlossen wird trotzdem
        # Unbekanntes Symbol, vorhandene Position, Echtgeldkonto: Es geht nichts hinaus
        pt.mt5 = f = FakeMT5(trend=+1)
        with contextlib.redirect_stdout(puffer):
            self.assertFalse(pt.probeorder("GIBTESNICHT"))
        pt.mt5 = g = FakeMT5(trend=+1, positionen=[self._position()])
        with contextlib.redirect_stdout(puffer):
            self.assertFalse(pt.probeorder("US500"))
        self.assertIn("die Probe fasst sie nicht an", puffer.getvalue())
        pt.mt5 = h = FakeMT5(trend=+1, demo=False)
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(puffer):
            pt.probeorder("US500")
        self.assertEqual((f.gesendet, g.gesendet, h.gesendet), ([], [], []))

    def test_probeorder_kauft_nicht_solange_kaufsperre_txt_liegt(self):
        """Fund der Gegenpruefung vom 22.11.2026: Frueher schrieb ein Alarm NOTAUS.txt, und die Probe ging nicht
        hinaus. Mit der Kaufsperre haette sie trotzdem gekauft. Jetzt bricht sie vor dem Kauf ab und sagt warum."""
        (pt.ORDNER / "KAUFSPERRE.txt").write_text("2026-11-21 21:00  Strategy Decay: Probe\n", encoding="utf-8")
        pt.mt5 = f = FakeMT5(trend=+1)
        puffer = io.StringIO()
        with contextlib.redirect_stdout(puffer):
            self.assertFalse(pt.probeorder("US500"))
        self.assertEqual(f.gesendet, [])
        self.assertIn("Abbruch, es wurde nichts gesendet: die Kaufsperre gilt (KAUFSPERRE.txt vorhanden (2026-11-21 "
                      "21:00  Strategy Decay: Probe)), die Probe kauft nicht.", puffer.getvalue())
        ende = self._buch()[-1]
        self.assertEqual(ende["art"], "LAUF_ENDE")
        self.assertTrue(ende["kaufsperre"])
        self.assertTrue((pt.ORDNER / "KAUFSPERRE.txt").exists())
        # Ohne die Datei laeuft die Probe wie immer
        (pt.ORDNER / "KAUFSPERRE.txt").unlink()
        pt.mt5 = f = FakeMT5(trend=+1)
        with contextlib.redirect_stdout(puffer):
            self.assertTrue(pt.probeorder("US500"))
        self.assertEqual(len(f.gesendet), 3)

    # ---- Verfalls-Check im Abendlauf (Fahrplan vom 21.11.2026, Schritt 2). Bis dahin gab es keinen Test,
    #      der den Check im Abendlauf ueberhaupt erreichte: Er rechnet erst ab 60 Paper-Tagen.
    def _konto_mit_tagen(self, tage=70, bis=dt.date(2026, 11, 18)):
        """paper_konto.csv mit so vielen Abenden fuellen, dass der Verfalls-Check rechnet."""
        rng = np.random.default_rng(5)
        equity = 10_000 * np.cumprod(1 + rng.normal(0.0005, 0.004, tage))
        for tag, wert in zip(pd.bdate_range(end=bis, periods=tage), equity):
            pt.konto_merken(tag.date(), float(wert))

    def _pruefung(self):
        return [e for e in self._buch() if e["art"] == "PRUEFUNG"]

    def test_verfalls_check_ohne_vorteil_in_der_vorlage_loest_keinen_notaus_aus(self):
        """Fund der Bestandsaufnahme: Fallen die Kurse der letzten 600 Tage, ist die Nachrechnung der
        SMA-Regel nie investiert, ihr Mittelwert ist 0. Das hiess 'abschalten' und schrieb NOTAUS.txt,
        egal wie das Konto lief. Jetzt heisst es 'nicht pruefbar', und der Lauf arbeitet normal weiter."""
        self._konto_mit_tagen()
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=-1)
        _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertIn("20: NICHT PRUEFBAR: Die Vorlage hat im Vergleichszeitraum keinen positiven Mittelwert", text)
        self.assertFalse((pt.ORDNER / "NOTAUS.txt").exists())
        self.assertFalse((pt.ORDNER / "KAUFSPERRE.txt").exists())
        self.assertEqual(len(f.gesendet), 1)                                  # der Kauf des Abends ging hinaus
        pruefung, = self._pruefung()
        self.assertEqual((pruefung["name"], pruefung["status"], pruefung["paper_tage"]), ("verfall", "nicht_pruefbar",
                                                                                           70))
        self.assertFalse(self._buch()[-1]["notaus"])
        self.assertFalse(self._buch()[-1]["kaufsperre"])
        bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
        self.assertIn("Verfalls-Check: nicht pruefbar (Die Vorlage hat", bericht)
        self.assertNotIn("KAUFSPERRE", bericht)
        self.assertIn("HINWEIS: Verfalls-Check: nicht pruefbar", bericht)

    def test_verfalls_check_mit_sehr_guter_vorlage_bricht_den_lauf_nicht_ab(self):
        """Fund der Bestandsaufnahme: Steigen die Kurse der Vorlage sehr gleichmaessig (Jahres-Sharpe ueber
        etwa 2,25), endete der Abendlauf mit einem OverflowError, ohne sein Ende zu schreiben."""
        self._konto_mit_tagen()
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        pruefung, = self._pruefung()
        self.assertIn(pruefung["status"], ("ok", "beobachten", "abschalten"))  # gerechnet, kein Fehler
        self.assertEqual((pruefung["paper_tage"], pruefung["vorlage_tage"]), (70, 400))
        self.assertEqual(self._buch()[-1]["art"], "LAUF_ENDE")
        self.assertNotIn("Verfalls-Check heute nicht moeglich", text)

    def test_fehler_im_verfalls_check_bricht_den_lauf_nicht_ab(self):
        self._konto_mit_tagen()
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        with mock.patch.object(pt.v, "verfall_pruefen", side_effect=ZeroDivisionError("Probe")):
            _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertIn("20: Verfalls-Check heute nicht moeglich (ZeroDivisionError: Probe). Der Lauf geht weiter.", text)
        pruefung, = self._pruefung()
        self.assertEqual((pruefung["status"], pruefung["text"]), ("fehler", "ZeroDivisionError: Probe"))
        self.assertEqual(self._buch()[-1]["art"], "LAUF_ENDE")
        self.assertFalse((pt.ORDNER / "NOTAUS.txt").exists())
        self.assertFalse((pt.ORDNER / "KAUFSPERRE.txt").exists())            # ein Rechenfehler ist kein Alarm
        self.assertFalse(self._buch()[-1]["kaufsperre"])
        self.assertIn("ACHTUNG: Verfalls-Check: Die Rechnung brach mit einem Fehler ab (ZeroDivisionError: Probe)",
                      (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8"))

    def _alarm(self):
        return pt.v.VerfallErgebnis("abschalten", ["CUSUM 30.0 ueber Schwelle 20.0: Probe"], pd.Series(dtype=float),
                                    pd.Series(dtype=float), 20.0, 100.0)

    def test_echter_verfalls_alarm_loest_die_kaufsperre_aus_und_steht_im_bericht(self):
        """Awas Entscheidung vom 22.11.2026: Ein Alarm des Verfalls-Checks schreibt KAUFSPERRE.txt, nicht mehr
        NOTAUS.txt. Der naechste Lauf kauft nichts Neues, schliesst aber weiter und setzt Stops."""
        self._konto_mit_tagen()
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        with mock.patch.object(pt.v, "verfall_pruefen", return_value=self._alarm()):
            _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertFalse((pt.ORDNER / "NOTAUS.txt").exists())
        self.assertTrue((pt.ORDNER / "KAUFSPERRE.txt").exists())
        self.assertIn("Strategy Decay: CUSUM 30.0", (pt.ORDNER / "KAUFSPERRE.txt").read_text(encoding="utf-8"))
        self.assertIn("KAUFSPERRE ausgeloest (KAUFSPERRE.txt): Ab jetzt wird nichts Neues gekauft.", text)
        self.assertIn("Entsperren: die Datei KAUFSPERRE.txt loeschen", text)
        ende = self._buch()[-1]
        self.assertFalse(ende["notaus"])
        self.assertTrue(ende["kaufsperre"])
        self.assertEqual(ende["kaufsperre_grund"], "Strategy Decay: CUSUM 30.0 ueber Schwelle 20.0: Probe")
        pruefung, = self._pruefung()
        self.assertEqual(pruefung["status"], "abschalten")
        self.assertIn("Kaufsperre ausgeloest (KAUFSPERRE.txt)", pruefung["text"])
        bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
        self.assertIn("ACHTUNG: Verfalls-Check: ABSCHALTEN (CUSUM 30.0 ueber Schwelle 20.0: Probe; Kaufsperre "
                      "ausgeloest (KAUFSPERRE.txt)). Das hat die Kaufsperre ausgeloest", bericht)
        self.assertIn("ACHTUNG: KAUFSPERRE ist aktiv: Strategy Decay: CUSUM 30.0 ueber Schwelle 20.0: Probe", bericht)
        self.assertNotIn("NOTAUS", bericht)

    def test_nach_dem_alarm_wird_nicht_gekauft_aber_geschlossen_und_ein_stop_gesetzt(self):
        """Der Tag nach dem Alarm: KAUFSPERRE.txt liegt im Ordner. Ein Kaufsignal wird abgelehnt, ein
        Verkaufssignal wird ausgefuehrt, ein fehlender Stop wird gesetzt."""
        (pt.ORDNER / "KAUFSPERRE.txt").write_text("2026-11-19 22:30  Strategy Decay: Probe\n", encoding="utf-8")
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1)
        aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertEqual(f.gesendet, [])                                      # kein Kauf
        self.assertIn("Kaufsperre: KAUFSPERRE.txt vorhanden (2026-11-19 22:30  Strategy Decay: Probe)", text)
        self.assertIn("KAUFSPERRE: KAUFSPERRE.txt vorhanden", text)
        self.assertIn("Entsperren: die Datei KAUFSPERRE.txt loeschen", text)
        self.assertNotIn("NOTAUS ist aktiv", text)
        self.assertTrue(self._buch()[-1]["kaufsperre"])
        # Verkaufssignal: wird gesendet
        self.regeln(False)
        pt.mt5 = f = FakeMT5(trend=-1, positionen=[self._position()])
        aktionen, _ = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertEqual([a["aktion"] for a in aktionen], ["SCHLIESSEN"])
        self.assertEqual([o["type"] for o in f.gesendet], [f.ORDER_TYPE_SELL])
        # Position ohne Stop: Der Stop wird gesetzt
        self.regeln(True)
        pt.mt5 = f = FakeMT5(trend=+1, positionen=[self._position(sl=0.0)])
        with mock.patch.object(pt, "RISIKO_FASSUNG", "notbremse"):
            aktionen, _ = self._status(handeln=True, heute=dt.date(2026, 11, 20))
        self.assertEqual(len(f.gesendet), 1)
        self.assertEqual(f.gesendet[0]["action"], f.TRADE_ACTION_SLTP)
        self.assertGreater(f.gesendet[0]["sl"], 0)
        self.assertTrue((pt.ORDNER / "KAUFSPERRE.txt").exists())             # die Sperre bleibt, bis du sie loeschst

    def test_alarm_ohne_schreibbare_kaufsperre_datei_bleibt_ein_alarm(self):
        """Wie frueher beim Notaus (Fund der Gegenpruefung zu Etappe 3): Laesst sich KAUFSPERRE.txt nach einem
        echten Alarm nicht schreiben, bleibt der Status ABSCHALTEN, die Sperre gilt in diesem Lauf, und Ausgabe,
        Auftragsbuch und Bericht sagen, dass sie morgen fehlt."""
        self._konto_mit_tagen()
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        echt = pt.v.verfall_an_risiko_melden

        def melden(ergebnis, risiko):                # die Datei laesst sich gerade nicht schreiben
            with mock.patch.object(Path, "open", side_effect=PermissionError("gesperrt")):
                return echt(ergebnis, risiko)
        with mock.patch.object(pt.v, "verfall_pruefen", return_value=self._alarm()), \
                mock.patch.object(pt.v, "verfall_an_risiko_melden", side_effect=melden):
            _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        pruefung, = self._pruefung()
        self.assertEqual(pruefung["status"], "abschalten")
        self.assertTrue(pruefung["kaufsperre_nicht_gespeichert"])
        self.assertIn("KAUFSPERRE.txt liess sich nicht schreiben (PermissionError: gesperrt). Die Kaufsperre gilt nur "
                      "in diesem Lauf und ist morgen nicht mehr da. Bitte KAUFSPERRE.txt selbst anlegen",
                      pruefung["text"])
        self.assertIn("ACHTUNG: KAUFSPERRE.txt liess sich nicht schreiben", text)
        self.assertNotIn("Verfalls-Check heute nicht moeglich", text)
        self.assertFalse((pt.ORDNER / "KAUFSPERRE.txt").exists())
        self.assertFalse((pt.ORDNER / "NOTAUS.txt").exists())
        ende = self._buch()[-1]
        self.assertTrue(ende["kaufsperre"])                                  # in diesem Lauf gilt sie
        self.assertFalse(ende["notaus"])
        self.assertIn("PermissionError: gesperrt", ende["kaufsperre_nicht_gespeichert"])
        bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
        self.assertIn("ACHTUNG: Verfalls-Check: ABSCHALTEN (CUSUM 30.0 ueber Schwelle 20.0: Probe; KAUFSPERRE.txt "
                      "liess sich nicht schreiben", bericht)
        self.assertIn("ACHTUNG: KAUFSPERRE.txt liess sich nicht schreiben (PermissionError: gesperrt).", bericht)
        self.assertNotIn("brach mit einem Fehler ab", bericht)

    def test_alarm_mit_schon_vorhandener_kaufsperre_sagt_dass_sie_bleibt(self):
        """Liegt unter dem Namen schon etwas, das sich nicht ueberschreiben laesst (hier ein Ordner), sperrt es
        weiter. Der Hinweis darf dann nicht 'ist morgen nicht mehr da' sagen."""
        self._konto_mit_tagen()
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        (pt.ORDNER / "KAUFSPERRE.txt").mkdir()                               # laesst sich nicht als Datei schreiben
        with mock.patch.object(pt.v, "verfall_pruefen", return_value=self._alarm()):
            _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        pruefung, = self._pruefung()
        self.assertEqual(pruefung["status"], "abschalten")
        self.assertTrue(pruefung["kaufsperre_nicht_gespeichert"])
        self.assertIn("Was unter dem Namen schon liegt, bleibt und sperrt auch die naechsten Laeufe", pruefung["text"])
        self.assertNotIn("Bitte KAUFSPERRE.txt selbst anlegen", pruefung["text"])
        self.assertFalse((pt.ORDNER / "NOTAUS.txt").exists())

    def test_vor_60_paper_tagen_steht_der_verfalls_check_nicht_im_auftragsbuch(self):
        self._konto_mit_tagen(tage=20)
        self.regeln(True)
        pt.mt5 = FakeMT5(trend=+1)
        _, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertIn("20: Verfalls-Check ab 60 Paper-Tagen (bisher 20).", text)
        self.assertEqual(self._pruefung(), [])

    # ---- Aegis (Awas Wahl vom 02.12.2026): beobachtet nur, der Kauf laeuft wie ohne Aegis ------------------
    AEGIS_NEIN = (None, "Aegis: keine gueltige Demo-Autorisierung fuer diese Order")

    def _aegis_eintraege(self):
        return [e for e in self._buch() if e["art"] == "AEGIS_URTEIL"]

    def _neu_anfangen(self):
        """Vor jedem Teiltest: Zustand, Protokolle und Auftragsbuch des vorigen Teiltests weg."""
        for datei in (pt.ZUSTAND, pt.ORDNER / "paper_protokoll.csv", pt.ORDNER / "paper_konto.csv",
                      pt.ORDNER / ab.DATEI):
            datei.unlink(missing_ok=True)
        pt.AEGIS_OFFEN.clear()

    def _aegis_attrappe(self, permit_order):
        import types

        paket, modul = types.ModuleType("Aegis"), types.ModuleType("Aegis.execution")
        modul.permit_order = permit_order
        paket.execution = modul
        return mock.patch.dict("sys.modules", {"Aegis": paket, "Aegis.execution": modul})

    def test_im_programm_steht_aegis_auf_beobachten(self):
        self.assertEqual(self.eingestellt_aegis, "beobachten",
                         "AEGIS_MODUS in paper_trading_mt5.py wurde geaendert. Das braucht Awas ausdrueckliches Ja "
                         "(Wahl vom 02.12.2026: Aegis beobachtet nur).")

    def test_aegis_beobachtet_nur_der_kauf_geht_trotz_sperre_durch(self):
        self.regeln(True)
        f = FakeMT5(trend=+1)
        pt.mt5 = BrokerWieEcht(f)
        schon_gesendet = []

        def frage(anfrage, signal, offene, zeit=None):
            schon_gesendet.append((len(f.gesendet), anfrage["symbol"], signal, offene, zeit.tzinfo is not None))
            return self.AEGIS_NEIN

        with mock.patch.object(pt, "aegis_urteil", frage):
            aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(len(f.gesendet), 1)                                  # gekauft wie vor Aegis
        self.assertEqual(aktionen[0]["aktion"], "KAUF")
        self.assertNotIn("NICHT ausgefuehrt", text)
        self.assertNotIn("Aegis", text)                                       # ins Protokoll des Laufs kommt nichts
        # Aegis wurde erst gefragt, als die Order schon beim Broker war: Es kann sie nicht aufhalten
        self.assertEqual(schon_gesendet, [(1, "US500", None, 0, True)])
        urteil, = self._aegis_eintraege()
        self.assertEqual((urteil["symbol"], urteil["aktion"], urteil["modus"], urteil["urteil"], urteil["text"]),
                         ("US500", "KAUF", "beobachten", "SPERRE", self.AEGIS_NEIN[1]))
        self.assertEqual(self._arten(), [("LAUF", ""), ("REGELN", ""), ("ABSICHT", ""), ("ANTWORT", "ausgefuehrt"),
                                         ("ABGLEICH", "bestaetigt"), ("AEGIS_URTEIL", ""), ("SYMBOL", ""),
                                         ("LAUF_ENDE", "")])
        self.assertEqual(ab.ungeklaert(self._buch()), [])
        bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
        self.assertIn("Aegis (beobachtet nur, sperrt nichts): haette gesperrt (Aegis: keine gueltige "
                      "Demo-Autorisierung fuer diese Order)", bericht)
        self.assertNotIn("ACHTUNG", bericht)                                  # eine Beobachtung ist kein Alarm

    def test_aegis_wird_erst_gefragt_wenn_alle_orders_draussen_und_der_zustand_gespeichert_ist(self):
        """Fund der Gegenpruefung vom 06.12.2026: Ein gesperrtes Aegis-Register laesst 10 Sekunden warten. Diese
        Wartezeit darf weder die naechste Order (hier: den Stop, den der Broker nicht gesetzt hat) noch das
        Speichern des Zustands aufhalten. Darum wird Aegis erst am Ende des Laufs gefragt."""
        self.regeln(True)
        f = FakeMT5(trend=+1, stoerungen=["ohne_stop"])
        pt.mt5 = BrokerWieEcht(f)
        beim_fragen = []

        def frage(anfrage, signal, offene, zeit=None):
            beim_fragen.append(([o["action"] for o in f.gesendet], pt.ZUSTAND.exists(),
                                (pt.ORDNER / "paper_protokoll.csv").exists(), anfrage["action"]))
            return self.AEGIS_NEIN

        with mock.patch.object(pt, "aegis_urteil", frage):
            self._status(handeln=True, heute=dt.date(2026, 11, 19))
        # Kauf UND nachgesetzter Stop waren schon beim Broker, Zustand und Protokoll schon gespeichert
        self.assertEqual(beim_fragen, [([f.TRADE_ACTION_DEAL, f.TRADE_ACTION_SLTP], True, True, f.TRADE_ACTION_DEAL)])
        self.assertEqual(len(self._aegis_eintraege()), 1)                     # ein Urteil, zum Kauf
        self.assertEqual(pt.AEGIS_OFFEN, [])
        self.assertEqual(self._arten()[-3:], [("AEGIS_URTEIL", ""), ("SYMBOL", ""), ("LAUF_ENDE", "")])

    def test_ein_abgebrochener_lauf_hinterlaesst_dem_naechsten_keine_offene_aegis_frage(self):
        pt.AEGIS_OFFEN.append((mock.Mock(side_effect=AssertionError("alte Frage")), {}, None, 0, None))
        self.regeln(None)
        pt.mt5 = BrokerWieEcht(FakeMT5(trend=+1))
        with mock.patch.object(pt, "aegis_urteil", return_value=self.AEGIS_NEIN) as frage:
            self._status(handeln=True, heute=dt.date(2026, 11, 19))
        frage.assert_not_called()
        self.assertEqual(self._aegis_eintraege(), [])

    def test_texte_von_aegis_sind_eine_kurze_ascii_zeile(self):
        self.assertEqual(pt._ascii("Gr\u00f6\u00dfe ge\u00e4ndert"), "Groesse geaendert")
        self.assertEqual(pt._ascii("nein\n  ACHTUNG: falsche Zeile\t\x00x"), "nein ACHTUNG: falsche Zeile x")
        self.assertEqual(len(pt._ascii("x" * 10**6)), pt.AEGIS_TEXT_MAX)
        self.assertEqual(pt._ascii("\ud800 \u20ac"), "? ?")                  # nichts, woran das Auftragsbuch scheitert
        self.assertEqual(pt._ascii(None), "")
        self.assertTrue(Path(pt.__file__).read_bytes().isascii())             # das Programm selbst bleibt reines ASCII

    def test_probeorder_wird_von_aegis_nur_beobachtet(self):
        pt.mt5 = f = BrokerWieEcht(FakeMT5(trend=+1, schlupf=0.25))
        with mock.patch.object(pt, "aegis_urteil", return_value=self.AEGIS_NEIN) as frage, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(pt.probeorder("US500"))
        self.assertEqual(frage.call_count, 1)                                 # nur der Kauf, nicht Stop und Schliessen
        self.assertEqual(len(f.gesendet), 3)
        urteil, = self._aegis_eintraege()
        self.assertEqual((urteil["modus"], urteil["urteil"]), ("beobachten", "SPERRE"))
        self.assertEqual(self._arten()[-2:], [("SYMBOL", ""), ("LAUF_ENDE", "")])

    def test_aegis_bekommt_die_stimme_wenn_genau_eine_regel_den_kauf_ausloest(self):
        stimme = {"regel": "SMA 200 (SPY)", "bereich": "Trend", "ziel": "SPY", "mt5": "US500", "freigegeben": True,
                  "geprueft": False, "uebung": True, "params": {"sma": 200}, "gewicht": 1.0,
                  "datum": dt.datetime(2026, 11, 18), "fehler": ""}
        frage_regeln = regeln_attrappe(True)
        pt.regel_entscheidungen = lambda symbole: (frage_regeln(symbole)[0], [stimme])
        pt.mt5 = BrokerWieEcht(FakeMT5(trend=+1))
        with mock.patch.object(pt, "aegis_urteil", return_value=("freigabe-1", "")) as frage:
            self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(frage.call_args.args[1], stimme)
        urteil, = self._aegis_eintraege()
        self.assertEqual((urteil["urteil"], urteil["validation_request"]), ("FREIGABE", "freigabe-1"))
        self.assertIn("Aegis (beobachtet nur, sperrt nichts): haette freigegeben",
                      (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8"))

    def test_aegis_faellt_aus_und_der_abendlauf_kauft_trotzdem(self):
        """Fehlt der Ordner Aegis (oder wirft er irgendetwas), darf der Lauf nicht daran haengen."""
        for stoerung in ({"Aegis": None, "Aegis.execution": None}, RuntimeError("kaputt"), KeyError("x")):
            with self.subTest(stoerung=repr(stoerung)):
                self._neu_anfangen()
                self.regeln(True)
                f = FakeMT5(trend=+1)
                pt.mt5 = BrokerWieEcht(f)
                if isinstance(stoerung, dict):
                    kaputt = mock.patch.dict("sys.modules", stoerung)
                else:
                    kaputt = mock.patch.object(pt, "aegis_urteil", side_effect=stoerung)
                with kaputt:
                    self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertEqual(len(f.gesendet), 1)
                self.assertIn(("LAUF_ENDE", ""), self._arten())
                if isinstance(stoerung, dict):
                    urteil, = self._aegis_eintraege()
                    self.assertEqual(urteil["urteil"], "SPERRE")
                    self.assertEqual(urteil["text"], "Aegis: Freigabepruefung nicht verfuegbar (ModuleNotFoundError)")
                else:
                    self.assertEqual(self._aegis_eintraege(), [])             # nichts notiert, aber gekauft

    def test_aegis_bricht_seinen_vertrag_und_der_abendlauf_laeuft_trotzdem_zu_ende(self):
        """Ein Aegis, das sich nicht an die Abmachung haelt (beendet das Programm, wirft Fehler mit seltsamem
        Namen, gibt keine Kennung zurueck), aendert im Modus "beobachten" weder Kauf noch Laufende noch Bericht."""
        class Boese:
            def __bool__(self):
                raise RuntimeError("kein Wahrheitswert")

        def wirft(fehler):
            def permit_order(broker, signal, anfrage, offene_symbole, at=None):
                raise fehler
            return permit_order

        def liefert(freigabe, sperre):
            @contextlib.contextmanager
            def permit_order(broker, signal, anfrage, offene_symbole, at=None):
                yield freigabe, sperre
            return permit_order

        schraeg = type("Register\u00e4\nACHTUNG: gefaelscht", (Exception,), {})
        for name, aegis, text in (
                ("beendet das Programm", wirft(SystemExit("Aegis beendet das Programm")),
                 "Aegis: Freigabepruefung nicht verfuegbar (SystemExit)"),
                ("Generator-Ende", wirft(GeneratorExit()), "Aegis: Freigabepruefung nicht verfuegbar (GeneratorExit)"),
                ("Fehlername mit Umlaut und Zeilenumbruch", wirft(schraeg()),
                 "Aegis: Freigabepruefung nicht verfuegbar (Registerae ACHTUNG: gefaelscht)"),
                ("Freigabe ist keine Kennung", liefert(1, ""), "Aegis: keine Freigabe"),
                ("Freigabe ist nur ein Leerzeichen", liefert(" ", ""), "Aegis: keine Freigabe"),
                ("Freigabe ohne Wahrheitswert", liefert(Boese(), ""), "Aegis: keine Freigabe")):
            with self.subTest(name):
                self._neu_anfangen()
                self.regeln(True)
                f = FakeMT5(trend=+1)
                pt.mt5 = BrokerWieEcht(f)
                with self._aegis_attrappe(aegis):
                    self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertEqual(len(f.gesendet), 1)                          # gekauft wie ohne Aegis
                self.assertEqual(self._arten()[-2:], [("SYMBOL", ""), ("LAUF_ENDE", "")])
                urteil, = self._aegis_eintraege()
                self.assertEqual((urteil["urteil"], urteil["text"]), ("SPERRE", text))
                bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
                self.assertTrue(bericht.isascii())
                self.assertEqual(sum(zeile.lstrip().startswith("ACHTUNG") for zeile in bericht.splitlines()), 0)

    def test_aegis_modus_sperren_haelt_eine_vertragswidrige_antwort_fuer_eine_sperre(self):
        """Im Modus "sperren" zaehlt nur eine Kennung (Text) als Freigabe. Alles andere sperrt, ohne den Lauf
        abzubrechen."""
        class Boese:
            def __bool__(self):
                raise RuntimeError("kein Wahrheitswert")

            def __str__(self):
                raise RuntimeError("kein Text")

        for name, freigabe, sperre in (("Zahl statt Kennung", 1, ""), ("Freigabe ohne Wahrheitswert", Boese(), ""),
                                       ("Grund ohne Text", None, Boese()), ("nur ein Leerzeichen", " ", ""),
                                       ("beendet das Programm", SystemExit("Aegis beendet das Programm"), "")):
            with self.subTest(name):
                self._neu_anfangen()

                @contextlib.contextmanager
                def permit_order(broker, signal, anfrage, offene_symbole):
                    if isinstance(freigabe, BaseException):
                        raise freigabe
                    yield freigabe, sperre

                self.regeln(True)
                f = FakeMT5(trend=+1)
                pt.mt5 = BrokerWieEcht(f)
                with mock.patch.object(pt, "AEGIS_MODUS", "sperren"), self._aegis_attrappe(permit_order):
                    self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertEqual(f.gesendet, [])
                self.assertEqual(self._arten(), [("LAUF", ""), ("REGELN", ""), ("AEGIS_URTEIL", ""), ("ABSICHT", ""),
                                                 ("ANTWORT", "nicht_gesendet"), ("SYMBOL", ""), ("LAUF_ENDE", "")])
                self.assertTrue(pt.ZUSTAND.exists())

    def test_aegis_modus_sperren_ein_programmende_beim_abschliessen_laesst_den_lauf_sauber_enden(self):
        """Die Order ist dann schon beim Broker. Zustand, Laufende und Bericht muessen trotzdem geschrieben werden."""
        for ende in (SystemExit("Aegis beendet das Programm"), GeneratorExit()):
            with self.subTest(type(ende).__name__):
                self._neu_anfangen()

                @contextlib.contextmanager
                def permit_order(broker, signal, anfrage, offene_symbole):
                    yield "freigabe-7", ""
                    raise ende

                self.regeln(True)
                f = FakeMT5(trend=+1)
                pt.mt5 = BrokerWieEcht(f)
                with mock.patch.object(pt, "AEGIS_MODUS", "sperren"), self._aegis_attrappe(permit_order):
                    self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertEqual(len(f.gesendet), 1)
                self.assertEqual(self._arten()[-2:], [("SYMBOL", ""), ("LAUF_ENDE", "")])
                self.assertTrue(pt.ZUSTAND.exists())
                self.assertEqual([u["urteil"] for u in self._aegis_eintraege()], ["FREIGABE", "FREIGABE"])
                self.assertIn(f"nicht abschliessen ({type(ende).__name__})", self._aegis_eintraege()[1]["text"])

    def test_aegis_ohne_register_wie_am_01_12_2026_kauft_und_schreibt_ohne_umlaute(self):
        """Der echte Aegis-Code gegen ein Register, das es nicht gibt (so stand es am 01.12.2026 auf dem Laptop)."""
        try:
            import Aegis.execution  # noqa: F401
        except ImportError:
            self.skipTest("Ordner Aegis fehlt")
        self.regeln(True)
        f = FakeMT5(trend=+1)
        pt.mt5 = BrokerWieEcht(f)
        with mock.patch.dict(os.environ, {"AEGIS_REGISTRY": str(pt.ORDNER / "gibt_es_nicht.sqlite3")}):
            self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(len(f.gesendet), 1)
        urteil, = self._aegis_eintraege()
        self.assertEqual((urteil["urteil"], urteil["text"]),
                         ("SPERRE", "Aegis: Freigabepruefung nicht verfuegbar (OperationalError)"))
        self.assertTrue((pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8").isascii())
        self.assertFalse((pt.ORDNER / "gibt_es_nicht.sqlite3").exists())      # Aegis legt nichts an

    def test_aegis_bekommt_nur_kopien_und_kann_die_order_nicht_aendern(self):
        stimme = {"regel": "SMA 200 (SPY)", "bereich": "Trend", "ziel": "SPY", "mt5": "US500", "freigegeben": True,
                  "geprueft": False, "uebung": True, "params": {"sma": 200}, "gewicht": 1.0,
                  "datum": dt.datetime(2026, 11, 18), "fehler": ""}
        for modus, freigabe in (("beobachten", None), ("sperren", "freigabe-9")):
            with self.subTest(modus=modus):
                self._neu_anfangen()

                @contextlib.contextmanager
                def permit_order(broker, signal, anfrage, offene_symbole, at=None):
                    anfrage["volume"] = 99.0                                  # ein Aegis, das an der Order dreht
                    signal["params"]["sma"] = 5                               # ... und an der Stimme der Regel
                    yield freigabe, "Gr\u00f6\u00dfe ge\u00e4ndert"

                frage_regeln = regeln_attrappe(True)
                pt.regel_entscheidungen = lambda symbole: (frage_regeln(symbole)[0], [stimme])
                f = FakeMT5(trend=+1)
                pt.mt5 = BrokerWieEcht(f)
                with mock.patch.object(pt, "AEGIS_MODUS", modus), self._aegis_attrappe(permit_order):
                    self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertLess(f.gesendet[0]["volume"], 99.0)
                self.assertEqual(stimme["params"], {"sma": 200})
                if modus == "beobachten":
                    self.assertEqual(self._aegis_eintraege()[0]["text"], "Groesse geaendert")

    def test_aegis_wird_nur_bei_einem_echten_neuen_kauf_gefragt(self):
        with mock.patch.object(pt, "aegis_urteil", return_value=self.AEGIS_NEIN) as frage:
            self.regeln(True)
            pt.mt5 = FakeMT5(trend=+1)                                        # die Attrappe fragt Aegis nie
            self._status(handeln=True, heute=dt.date(2026, 11, 19))
            self._neu_anfangen()
            trocken = FakeMT5(trend=+1)
            pt.mt5 = BrokerWieEcht(trocken)                                   # Trockenlauf: nichts wird gesendet
            aktionen, _ = self._status(handeln=False, heute=dt.date(2026, 11, 20))
            self.assertEqual((aktionen[0]["aktion"], trocken.gesendet), ("KAUF", []))   # der Kauf stand wirklich an
            self._neu_anfangen()
            self.regeln(False)                                                # Verkauf: schliesst nur
            f = FakeMT5(trend=-1, positionen=[self._position()])
            pt.mt5 = BrokerWieEcht(f)
            self._status(handeln=True, heute=dt.date(2026, 11, 21))
            self.assertEqual(f.gesendet[0]["type"], f.ORDER_TYPE_SELL)
        frage.assert_not_called()
        self.assertEqual(self._aegis_eintraege(), [])

    def test_notaus_fragt_aegis_nicht(self):
        notaus = NS(ist_notaus=lambda: True)
        pt.mt5 = BrokerWieEcht(FakeMT5(trend=+1))
        kauf = {"symbol": "US500", "action": pt.mt5.TRADE_ACTION_DEAL, "volume": 0.1}
        for modus in ("beobachten", "sperren"):
            with mock.patch.object(pt, "AEGIS_MODUS", modus), mock.patch.object(pt, "aegis_urteil") as frage, \
                    mock.patch.object(ab, "ausfuehren", return_value="vom Auftragsbuch") as weiter, \
                    mock.patch.dict("sys.modules", {"Aegis": None, "Aegis.execution": None}):
                self.assertEqual(pt.senden(dict(kauf), True, notaus, aktion=ab.KAUF), "vom Auftragsbuch")
                pt.aegis_nachtragen()
            frage.assert_not_called()
            self.assertEqual(weiter.call_count, 1)                            # das Auftragsbuch meldet den Notaus selbst

    def test_ohne_die_datei_mt5_attrappe_laeuft_der_kauf_trotzdem(self):
        self.regeln(True)
        f = FakeMT5(trend=+1)
        pt.mt5 = BrokerWieEcht(f)
        with mock.patch.dict("sys.modules", {"mt5_attrappe": None}), \
                mock.patch.object(pt, "aegis_urteil", return_value=self.AEGIS_NEIN):
            self.assertFalse(pt.ist_attrappe())
            self._status(handeln=True, heute=dt.date(2026, 11, 19))
        self.assertEqual(len(f.gesendet), 1)

    def test_aegis_modus_sperren_sendet_ohne_freigabe_nichts(self):
        @contextlib.contextmanager
        def nein_und_kaputt(broker, signal, anfrage, offene_symbole):
            yield None, "nein"
            raise OSError("Register laesst sich nicht schliessen")

        for stoerung in ({"Aegis": None, "Aegis.execution": None}, IndexError("kaputt"), nein_und_kaputt):
            with self.subTest(stoerung=repr(stoerung)):
                self._neu_anfangen()
                self.regeln(True)
                f = FakeMT5(trend=+1)
                pt.mt5 = BrokerWieEcht(f)
                if isinstance(stoerung, dict):
                    aegis = mock.patch.dict("sys.modules", stoerung)
                elif isinstance(stoerung, Exception):
                    aegis = self._aegis_attrappe(mock.Mock(side_effect=stoerung))
                else:
                    aegis = self._aegis_attrappe(stoerung)
                with mock.patch.object(pt, "AEGIS_MODUS", "sperren"), aegis:
                    aktionen, text = self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertEqual(f.gesendet, [])
                grund = "nein" if stoerung is nein_und_kaputt else "Aegis: Freigabepruefung nicht verfuegbar"
                self.assertIn(f"KAUF NICHT ausgefuehrt ({grund}", text)
                # Auch ein Fehler beim Schliessen der Aegis-Verbindung bricht den Lauf nicht ab
                self.assertEqual(self._arten(), [("LAUF", ""), ("REGELN", ""), ("AEGIS_URTEIL", ""), ("ABSICHT", ""),
                                                 ("ANTWORT", "nicht_gesendet"), ("SYMBOL", ""), ("LAUF_ENDE", "")])
                self.assertTrue(pt.ZUSTAND.exists())
                self.assertIn("Aegis: GESPERRT", (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8"))

    def test_aegis_modus_sperren_sendet_mit_freigabe(self):
        for fehler_am_ende in (False, True):
            with self.subTest(fehler_am_ende=fehler_am_ende):
                self._neu_anfangen()
                gefragt = []

                @contextlib.contextmanager
                def permit_order(broker, signal, anfrage, offene_symbole):
                    gefragt.append((anfrage["symbol"], offene_symbole))
                    yield "freigabe-7", ""
                    if fehler_am_ende:
                        raise OSError("Register laesst sich nicht schliessen")

                self.regeln(True)
                f = FakeMT5(trend=+1)
                pt.mt5 = BrokerWieEcht(f)
                with mock.patch.object(pt, "AEGIS_MODUS", "sperren"), self._aegis_attrappe(permit_order):
                    aktionen, _ = self._status(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertEqual(gefragt, [("US500", 0)])
                self.assertEqual((len(f.gesendet), aktionen[0]["aktion"]), (1, "KAUF"))
                self.assertIn(("LAUF_ENDE", ""), self._arten())              # der Lauf endet sauber
                urteile = self._aegis_eintraege()
                self.assertEqual((urteile[0]["urteil"], urteile[0]["validation_request"]), ("FREIGABE", "freigabe-7"))
                self.assertEqual(len(urteile), 2 if fehler_am_ende else 1)
                bericht = (pt.ORDNER / "abendbericht.txt").read_text(encoding="utf-8")
                self.assertEqual("Aegis: Freigabe (Aegis: Freigabe liess sich nicht abschliessen (OSError))" in bericht,
                                 fehler_am_ende)                              # der Bericht verschweigt den Fehler nicht

    def test_aegis_modus_aus_fragt_nicht(self):
        self.regeln(True)
        f = FakeMT5(trend=+1)
        pt.mt5 = BrokerWieEcht(f)
        with mock.patch.object(pt, "AEGIS_MODUS", "aus"), mock.patch.object(pt, "aegis_urteil") as frage:
            self._status(handeln=True, heute=dt.date(2026, 11, 19))
        frage.assert_not_called()
        self.assertEqual(len(f.gesendet), 1)

    def test_tippfehler_im_aegis_modus_startet_den_lauf_gar_nicht(self):
        self.regeln(False)
        f = FakeMT5(trend=-1, positionen=[self._position()])                  # ein Verkauf waere faellig
        pt.mt5 = BrokerWieEcht(f)
        for falsch in ("Aus", "beobachten ", "vielleicht"):
            with mock.patch.object(pt, "AEGIS_MODUS", falsch):
                with self.assertRaises(SystemExit) as e:
                    pt.tageslauf(handeln=True, heute=dt.date(2026, 11, 19))
                self.assertIn("Erlaubt: beobachten, sperren, aus", str(e.exception))
                with self.assertRaises(SystemExit):
                    pt.probeorder("US500")
                with self.assertRaises(ValueError):                           # zweite Sicherung in senden()
                    pt.senden({"symbol": "US500"}, False, NS(ist_notaus=lambda: False))
        self.assertEqual(f.gesendet, [])
        self.assertFalse((pt.ORDNER / ab.DATEI).exists())                     # nichts angefangen, nichts halb fertig

if __name__ == "__main__":
    unittest.main()
