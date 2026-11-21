"""
Tests fuer abendbericht.py und die Vorfuehrung (abendbericht_demo.py), ohne MetaTrader.
Start:  python -m unittest test_abendbericht.py -v
"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import abendbericht
import abendbericht_demo
import auftragsbuch as ab
import paper_trading_mt5 as pt


class TestAbendbericht(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ordner = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.ordner.cleanup)
        vorher = {name: getattr(pt, name) for name in ("ORDNER", "ZUSTAND", "SYMBOLE", "mt5", "regel_entscheidungen",
                                                       "KUENSTLICH", "freigabe_stand", "MAX_KERZEN_ALTER_TAGE")}
        cls.text = abendbericht_demo.main(ziel=Path(cls.ordner.name), zeigen=False)
        cls.unveraendert = vorher == {name: getattr(pt, name) for name in vorher}
        cls.teile = cls.text.split("#" * 100 + "\n# Abend ")[1:]

    def test_vorfuehrung_ist_als_kuenstlich_gekennzeichnet_und_raeumt_auf(self):
        self.assertEqual(len(self.teile), 6)
        self.assertEqual(self.text.count(abendbericht.KUENSTLICH_ZEILE), 7)    # im Kopf und in jedem Bericht
        self.assertTrue(self.unveraendert)                                     # der Abendlauf ist wie vorher
        self.assertIs(ab.Auftragsbuch, ab.Auftragsbuch.__mro__[0])
        self.assertEqual(ab.Auftragsbuch.__name__, "Auftragsbuch")
        self.assertEqual((Path(self.ordner.name) / abendbericht_demo.ZIEL_DATEI).read_text("utf-8"), self.text)
        self.assertEqual(abendbericht_demo.main(ziel=Path(self.ordner.name), zeigen=False), self.text)  # wiederholbar

    def test_die_fuenf_faelle_des_fahrplans_sind_im_bericht_zu_unterscheiden(self):
        erfolg, ablehnung, ohne_antwort, ohne_stop, absturz, wiederanlauf = self.teile
        # Erfolg: Absicht, Antwort, Fill, bestaetigter Stop und die gemessenen Kosten
        self.assertIn("Auftrag DEMO-1-1: KAUF 0.1 Lot zu 18235.47, Stop 17503.11", erfolg)
        self.assertIn("Antwort:  ausgefuehrt, Code 10009 done, Kurs 18235.97, Menge 0.1", erfolg)
        self.assertIn("Abgleich: bestaetigt. Beim Broker danach: 0.1 Lot, Einstieg 18235.97, Stop 17503.11", erfolg)
        self.assertIn("Kosten:   Spanne 0.50 (0.003 %), Schlupf 0.50 (0.003 %)", erfolg)
        self.assertIn("Auffaelligkeiten:\n  keine", erfolg)
        # Ablehnung
        self.assertIn("Antwort:  abgelehnt, Code 10018 rejected", ablehnung)
        self.assertIn("ACHTUNG: US500 SCHLIESSEN: vom Broker abgelehnt, Code 10018 rejected.  [DEMO-2#3, DEMO-2#4, "
                      "DEMO-2#5]", ablehnung)
        self.assertIn("Orderfehler 1/3", ablehnung)
        # Fehlende Antwort, beim Broker nachgesehen
        self.assertIn("Antwort:  keine antwort, MT5 gab keine Antwort auf die Order", ohne_antwort)
        self.assertIn("Abgleich: nachtraeglich ausgefuehrt. Beim Broker danach: keine Position. Die Antwort fehlte",
                      ohne_antwort)
        self.assertIn("keine offene Position von Argos", ohne_antwort)
        # Stop fehlt beim Broker und wird sofort gesetzt
        self.assertIn("Abgleich: abweichung. Beim Broker danach: 0.1 Lot, Einstieg 18235.97, KEIN Stop.", ohne_stop)
        self.assertIn("Auftrag DEMO-4-2: STOP SETZEN, Stop 17503.11   (Grund: Stop fehlte nach dem Kauf)", ohne_stop)
        self.assertIn("US500      0.1 Lot, Einstieg 18235.97, Stop 17503.11", ohne_stop)
        # Absturz und Wiederanlauf
        self.assertIn("Antwort:  FEHLT", absturz)
        self.assertIn("Endzustand: unbekannt, der Lauf hat kein Ende geschrieben.", absturz)
        self.assertIn("ACHTUNG: Der Lauf hat kein Ende geschrieben.", absturz)
        self.assertIn("US500 SCHLIESSEN aus Lauf DEMO-5: nachtraeglich ausgefuehrt. Die Position ist nicht mehr da. "
                      "Argos wollte sie schliessen: Das zaehlt nicht als Stop.  [DEMO-6#2]", wiederanlauf)
        self.assertIn("Auftrag DEMO-6-1: KAUF", wiederanlauf)                  # danach wird neu entschieden

    def test_kopf_nennt_lauf_fassungen_und_datenstand(self):
        kopf = self.teile[0]
        self.assertIn("ARGOS ABENDBERICHT   Lauf DEMO-1", kopf)
        self.assertIn("Tag 02.11.2026", kopf)
        self.assertIn('Risiko-Schicht: Fassung "' + pt.RISIKO_FASSUNG + '"', kopf)
        self.assertIn("Heute entschieden haben: Vorfuehr-Regel (kuenstlich).", kopf)
        # Aus welchem Prueflauf die Freigabe stammt: Mit dieser Kennung laesst er sich nachrechnen
        self.assertIn("Freigabe-Liste vom 2026-11-01 12:00 (Laufzettel P261101-110000-d3m0): 1 Regel(n)", kopf)
        self.assertIn("Datenstand: letzte Tageskerze 01.11.2026", kopf)
        for datei in pt.CODE_DATEIEN:
            self.assertIn(datei, kopf)
        self.assertIn("Umgebung: numpy", kopf)

    def test_bericht_als_daten_mit_belegen(self):
        buch = ab.Auftragsbuch(None, "L-1")
        buch.schreibe("LAUF", modus="handeln", tag="2026-11-19", konto={"demo": True, "waehrung": "EUR",
                                                                         "equity": 10000.0})
        buch.schreibe("REGELN", entschieden=[], schatten=3, stimmen=3)
        a = buch.absicht("US500", ab.KAUF, modus="handeln", menge=0.5, kurs=4000.0, stop=3900.0, bid=3999.0,
                         ask=4000.0)
        buch.schreibe("ANTWORT", auftrag_id=a["auftrag_id"], klasse=ab.AUSGEFUEHRT, retcode=10009, kurs=4002.0)
        buch.schreibe("ABGLEICH", auftrag_id=a["auftrag_id"], ergebnis=ab.BESTAETIGT, wirksam=True, menge=0.5,
                      kurs=4002.0, stop=3900.0, nachher={"menge": 0.5, "einstieg": 4002.0, "stop": 3900.0})
        buch.schreibe("SYMBOL", symbol="US500", status="-> KAUF 0.5 Lot", letzte_kerze="2026-11-18", schluss=3999.5)
        buch.schreibe("LAUF_ENDE", positionen={"US500": {"menge": 0.5, "einstieg": 4002.0, "stop": 0.0}},
                      orderfehler_in_folge=0, notaus=False, zustand_gespeichert=True)
        b = abendbericht.baue(buch.eintraege)
        json.dumps(b)                                                          # laesst sich als JSON speichern
        auftrag = b["symbole"][0]["auftraege"][0]
        self.assertEqual(auftrag["kosten"], {"spanne": 1.0, "spanne_prozent": 0.025, "schlupf": 2.0,
                                             "schlupf_prozent": 0.05})
        self.assertEqual(auftrag["belege"], ["L-1#3", "L-1#4", "L-1#5"])
        funde = {f["text"]: f for f in b["auffaelligkeiten"]}
        self.assertEqual(funde["US500: Die Position hat am Ende des Laufs KEINEN Stop beim Broker."]["belege"],
                         ["L-1#7"])
        self.assertIn("Heute hat keine freigegebene Regel entschieden. Der Lauf kann deshalb nichts kaufen.", funde)
        self.assertTrue(all(f["belege"] for f in b["auffaelligkeiten"]))       # keine Auffaelligkeit ohne Beleg
        self.assertFalse(b["kuenstlich"])
        self.assertNotIn(abendbericht.KUENSTLICH_ZEILE, abendbericht.als_text(b))
        with self.assertRaises(ValueError):
            abendbericht.baue(buch.eintraege, "gibt-es-nicht")
        with self.assertRaises(ValueError):
            abendbericht.baue([])

    def test_kopf_nennt_regeln_aus_einem_frueheren_prueflauf(self):
        buch = ab.Auftragsbuch(None, "L-2")
        buch.schreibe("LAUF", modus="handeln", tag="2026-11-19", freigabe={
            "geprueft_am": "2026-11-20T22:00", "laufzettel": "P261120-210000-abcd", "freigegeben": ["A", "B"],
            "aus_frueheren_laeufen": {"B": "P261101-090000-0001"}})
        buch.schreibe("LAUF_ENDE", positionen={}, orderfehler_in_folge=0, notaus=False, zustand_gespeichert=True)
        text = abendbericht.als_text(abendbericht.baue(buch.eintraege))
        self.assertIn("(Laufzettel P261120-210000-abcd): 2 Regel(n) freigegeben (A, B)", text)
        self.assertIn("  Diesmal nicht neu geprueft, Eintrag aus einem frueheren Prueflauf: B (Laufzettel "
                      "P261101-090000-0001)", text)

    def test_speichern_und_kommandozeile(self):
        with tempfile.TemporaryDirectory() as ordner:
            ordner = Path(ordner)
            for nummer in ("L-1", "L-2"):
                buch = ab.Auftragsbuch(ordner / ab.DATEI, nummer)
                buch.schreibe("LAUF", modus="trockenlauf", tag="2026-11-19")
                buch.schreibe("LAUF_ENDE", positionen={})
                abendbericht.speichern(abendbericht.baue(buch.eintraege), ordner)
            self.assertIn("Lauf L-2", (ordner / abendbericht.TEXT_DATEI).read_text("utf-8"))
            zeilen = (ordner / abendbericht.SAMMEL_DATEI).read_text("utf-8").splitlines()
            self.assertEqual([json.loads(z)["lauf_id"] for z in zeilen], ["L-1", "L-2"])
            alt = abendbericht.ORDNER
            abendbericht.ORDNER = ordner
            try:
                puffer = io.StringIO()
                with contextlib.redirect_stdout(puffer):
                    abendbericht.main([])
                    abendbericht.main(["--lauf", "L-1"])
                    abendbericht.main(["--alle"])
                self.assertIn("ARGOS ABENDBERICHT   Lauf L-2", puffer.getvalue())
                self.assertIn("ARGOS ABENDBERICHT   Lauf L-1", puffer.getvalue())
                self.assertIn("L-1  19.11.2026  trockenlauf", puffer.getvalue())
                with self.assertRaises(SystemExit):
                    abendbericht.main(["--lauf", "L-9"])
                (ordner / ab.DATEI).unlink()
                with self.assertRaises(SystemExit) as e:
                    abendbericht.main([])
                self.assertIn("python abendbericht.py --demo", str(e.exception))
            finally:
                abendbericht.ORDNER = alt


if __name__ == "__main__":
    unittest.main()
