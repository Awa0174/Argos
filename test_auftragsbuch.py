"""
Tests fuer auftragsbuch.py gegen den nachgebauten Broker (mt5_attrappe.py), ohne MetaTrader.
Start:  python -m unittest test_auftragsbuch.py -v

Geprueft wird, was der Fahrplan vom 21.11.2026 unter Punkt 1 verlangt: Erfolg, Ablehnung, fehlende Antwort,
fehlgeschlagene Stop-Aenderung und Wiederanlauf sind im Auftragsbuch voneinander zu unterscheiden.
"""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

import auftragsbuch as ab
from mt5_attrappe import FakeMT5

MAGIC = 200200


class Zaehler:
    """Steht fuer die Risiko-Schicht: zaehlt, was das Auftragsbuch ihr meldet."""

    def __init__(self, notaus=False):
        self.notaus, self.fehler, self.erfolge = notaus, [], 0

    def ist_notaus(self): return self.notaus
    def orderfehler_melden(self, grund): self.fehler.append(grund)
    def ordererfolg_melden(self): self.erfolge += 1


def kauf(f, menge=0.5, stop=3900.0):
    return dict(action=f.TRADE_ACTION_DEAL, symbol="US500", volume=menge, type=f.ORDER_TYPE_BUY, price=4000.0,
                sl=stop, magic=MAGIC, comment="Regeln rein")


def verkauf(f, position):
    return dict(action=f.TRADE_ACTION_DEAL, symbol="US500", volume=position.volume, type=f.ORDER_TYPE_SELL,
                position=position.ticket, price=4000.0, magic=MAGIC, comment="Regeln raus")


def stop_setzen(f, position, stop):
    return dict(action=f.TRADE_ACTION_SLTP, symbol="US500", position=position.ticket, sl=stop, tp=0, magic=MAGIC)


def offene(menge=0.5, stop=3800.0, magic=MAGIC):
    return NS(symbol="US500", magic=magic, volume=menge, price_open=4000.0, sl=stop, tp=0, price_current=4100.0,
              ticket=7)


class TestAuftragsbuch(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        self.datei = Path(self.ordner.name) / ab.DATEI
        self.buch = ab.Auftragsbuch(self.datei, "L-test")
        self.risiko = Zaehler()

    def sende(self, f, anfrage, aktion, handeln=True, buch=None):
        return ab.ausfuehren(f, buch or self.buch, self.risiko, anfrage, aktion, MAGIC, handeln, grund="Test",
                             bid=3999.75, ask=4000.25, toleranz=0.005)

    def arten(self):
        return [(e["art"], e.get("klasse") or e.get("ergebnis") or "") for e in ab.lese(self.datei)[0]]

    # ---- Erfolg ----
    def test_erfolg_hat_absicht_antwort_und_abgleich(self):
        f = FakeMT5(schlupf=0.5)
        aus = self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam), (ab.AUSGEFUEHRT, ab.BESTAETIGT, True))
        self.assertEqual((aus.menge, aus.kurs, aus.stop, aus.stop_fehlt), (0.5, 4000.5, 3900.0, False))
        self.assertEqual(self.arten(), [("ABSICHT", ""), ("ANTWORT", "ausgefuehrt"), ("ABGLEICH", "bestaetigt")])
        absicht, antwort, abgleich = ab.lese(self.datei)[0]
        self.assertEqual((absicht["menge"], absicht["kurs"], absicht["stop"], absicht["bid"], absicht["ask"]),
                         (0.5, 4000.0, 3900.0, 3999.75, 4000.25))
        self.assertEqual(absicht["vorher"], {"menge": 0.0, "einstieg": None, "stop": None})
        self.assertEqual((antwort["retcode"], antwort["kurs"], antwort["menge"]), (10009, 4000.5, 0.5))
        self.assertEqual(abgleich["nachher"], {"menge": 0.5, "einstieg": 4000.5, "stop": 3900.0})
        self.assertEqual(abgleich["kommission"], 0.0)            # der Broker nennt die Kosten des Geschaefts
        self.assertEqual({e["auftrag_id"] for e in (absicht, antwort, abgleich)}, {"L-test-1"})
        self.assertEqual((self.risiko.erfolge, self.risiko.fehler), (1, []))
        self.assertEqual(ab.ungeklaert(ab.lese(self.datei)[0]), [])

    def test_absicht_steht_auf_der_platte_bevor_gesendet_wird(self):
        f = FakeMT5()
        gesehen = []
        alt = f.order_send
        f.order_send = lambda anfrage: (gesehen.append(self.arten()), alt(anfrage))[1]
        self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual(gesehen, [[("ABSICHT", "")]])

    # ---- Ablehnung ----
    def test_ablehnung(self):
        f = FakeMT5(stoerung=10006)
        aus = self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.menge), (ab.ABGELEHNT, ab.BESTAETIGT, False, 0.0))
        self.assertEqual(aus.grund, "vom Broker abgelehnt, Code 10006 rejected")
        self.assertEqual(self.arten()[1:], [("ANTWORT", "abgelehnt"), ("ABGLEICH", "bestaetigt")])
        self.assertEqual(len(self.risiko.fehler), 1)
        self.assertEqual(ab.ungeklaert(ab.lese(self.datei)[0]), [])          # ein klares Nein ist ein Abschluss

    # ---- Fehlende Antwort ----
    def test_keine_antwort_und_nichts_ausgefuehrt_bleibt_offen(self):
        for antwort in ("nichts", ConnectionError("Verbindung weg")):
            with self.subTest(antwort=antwort):
                self.datei.unlink(missing_ok=True)
                self.buch, self.risiko = ab.Auftragsbuch(self.datei, "L-test"), Zaehler()
                f = FakeMT5(antwort=antwort)
                aus = self.sende(f, kauf(f), ab.KAUF)
                self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam),
                                 (ab.KEINE_ANTWORT, ab.NICHT_AUSGEFUEHRT, False))
                self.assertIn("nachgesehen: beim Broker hat sich nichts geaendert", aus.grund)
                self.assertEqual(len(self.risiko.fehler), 1)
                # Die Order kann noch unterwegs sein: Der naechste Lauf klaert sie zuerst
                self.assertEqual([e["auftrag_id"] for e in ab.ungeklaert(ab.lese(self.datei)[0])], ["L-test-1"])
        f = FakeMT5(stoerung="zeit_abgelaufen")
        aus = self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam), (ab.KEINE_ANTWORT, ab.NICHT_AUSGEFUEHRT, False))

    def test_keine_antwort_aber_beim_broker_ausgefuehrt(self):
        for stoerung in ("antwort_verloren", "fehler_danach", "zeit_abgelaufen_doch"):
            with self.subTest(stoerung=stoerung):
                self.datei.unlink(missing_ok=True)
                self.buch, self.risiko = ab.Auftragsbuch(self.datei, "L-test"), Zaehler()
                f = FakeMT5(stoerung=stoerung)
                aus = self.sende(f, kauf(f), ab.KAUF)
                self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam), (ab.KEINE_ANTWORT, ab.NACHTRAEGLICH, True))
                self.assertEqual((aus.menge, aus.kurs, aus.stop), (0.5, 4000.0, 3900.0))    # vom Broker abgelesen
                self.assertEqual(len(f.positionen), 1)
                self.assertEqual(len(self.risiko.fehler), 1)     # die verlorene Antwort bleibt ein Fehler
                self.assertEqual(self.risiko.erfolge, 0)
                self.assertEqual(ab.ungeklaert(ab.lese(self.datei)[0]), [])

    # ---- Teilweise, ohne Stop ----
    def test_teilausfuehrung_nennt_die_wirkliche_menge(self):
        f = FakeMT5(stoerung="teilweise")
        aus = self.sende(f, kauf(f, menge=0.6), ab.KAUF)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.menge), (ab.TEILWEISE, ab.BESTAETIGT, True, 0.3))
        self.assertEqual(aus.grund, "nur 0.3 von 0.6 Lot ausgefuehrt")
        self.assertEqual((self.risiko.erfolge, self.risiko.fehler), (0, []))

    def test_kauf_ohne_stop_beim_broker_wird_laut_gemeldet(self):
        f = FakeMT5(stoerung="ohne_stop")
        aus = self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual((aus.wirksam, aus.stop_fehlt, aus.abgleich, aus.stop), (True, True, ab.ABWEICHUNG, 0.0))
        self.assertIn("KEINEN Stop beim Broker", aus.grund)
        self.assertEqual(len(self.risiko.fehler), 1)

    # ---- Stop-Aenderung ----
    def test_stop_aenderung_bestaetigt_abgelehnt_und_nur_scheinbar_erledigt(self):
        p = offene()
        f = FakeMT5(positionen=[p])
        aus = self.sende(f, stop_setzen(f, p, 3850.0), ab.STOP_NACHZIEHEN)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.stop),
                         (ab.AUSGEFUEHRT, ab.BESTAETIGT, True, 3850.0))
        f.stoerung = 10016                                        # ungueltiger Stop
        aus = self.sende(f, stop_setzen(f, p, 3900.0), ab.STOP_NACHZIEHEN)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.stop),
                         (ab.ABGELEHNT, ab.BESTAETIGT, False, 3850.0))
        f.stoerung = "stop_bleibt"                                # "erledigt", aber der Stop liegt, wo er lag
        aus = self.sende(f, stop_setzen(f, p, 3900.0), ab.STOP_NACHZIEHEN)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.stop),
                         (ab.AUSGEFUEHRT, ab.ABWEICHUNG, False, 3850.0))
        self.assertEqual(aus.grund, "Broker meldet erledigt, aber der Stop liegt bei 3850.0 statt 3900.0")
        f.stoerung = "antwort_verloren"                           # Antwort weg, der Stop liegt aber
        aus = self.sende(f, stop_setzen(f, p, 3900.0), ab.STOP_NACHZIEHEN)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.stop),
                         (ab.KEINE_ANTWORT, ab.NACHTRAEGLICH, True, 3900.0))
        self.assertEqual((self.risiko.erfolge, len(self.risiko.fehler)), (1, 3))

    # ---- Schliessen ----
    def test_schliessen_mit_und_ohne_antwort(self):
        p = offene()
        f = FakeMT5(positionen=[p])
        aus = self.sende(f, verkauf(f, p), ab.SCHLIESSEN)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.menge), (ab.AUSGEFUEHRT, ab.BESTAETIGT, True, 0.5))
        self.assertEqual(f.positionen, [])
        p = offene()
        f = FakeMT5(positionen=[p], stoerung="antwort_verloren")
        aus = self.sende(f, verkauf(f, p), ab.SCHLIESSEN)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.menge),
                         (ab.KEINE_ANTWORT, ab.NACHTRAEGLICH, True, 0.5))
        p = offene()
        f = FakeMT5(positionen=[p], antwort=10018)                # Markt geschlossen
        aus = self.sende(f, verkauf(f, p), ab.SCHLIESSEN)
        self.assertEqual((aus.klasse, aus.wirksam, len(f.positionen)), (ab.ABGELEHNT, False, 1))

    def test_fremde_positionen_zaehlen_beim_nachsehen_nicht(self):
        f = FakeMT5(positionen=[offene(magic=999)], antwort=10006)
        aus = self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual((aus.wirksam, aus.menge), (False, 0.0))

    # ---- Nichts geht hinaus ----
    def test_notaus_und_trockenlauf_senden_nichts(self):
        f = FakeMT5()
        self.risiko.notaus = True
        aus = self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual((aus.klasse, aus.wirksam, aus.grund, f.gesendet),
                         (ab.NICHT_GESENDET, False, ab.NOTAUS_TEXT, []))
        self.assertEqual(self.arten(), [("ABSICHT", ""), ("ANTWORT", "nicht_gesendet")])
        self.risiko.notaus = False
        nur_speicher = ab.Auftragsbuch(None, "L-trocken")
        aus = self.sende(f, kauf(f), ab.KAUF, handeln=False, buch=nur_speicher)
        self.assertEqual((aus.klasse, aus.wirksam, aus.grund, f.gesendet), (ab.TROCKENLAUF, None, "", []))
        self.assertEqual([e["modus"] for e in nur_speicher.eintraege], [ab.TROCKENLAUF])
        self.assertEqual(ab.ungeklaert(nur_speicher.eintraege), [])

    def test_ohne_auftragsbuch_kein_kauf_aber_verkauf_und_stop(self):
        self.datei.mkdir()                                        # ein Ordner statt der Datei: Schreiben scheitert
        f = FakeMT5()
        aus = self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual((aus.klasse, aus.wirksam, f.gesendet), (ab.NICHT_GESENDET, False, []))
        self.assertIn("Auftragsbuch liess sich nicht schreiben", aus.grund)
        self.assertTrue(self.buch.nicht_geschrieben)
        p = offene()
        f = FakeMT5(positionen=[p])
        aus = self.sende(f, verkauf(f, p), ab.SCHLIESSEN)         # macht das Risiko kleiner: geht trotzdem hinaus
        self.assertEqual((aus.wirksam, len(f.gesendet)), (True, 1))

    def test_broker_nennt_die_positionen_nicht(self):
        f = FakeMT5()
        alt = f.order_send

        def senden_und_verstummen(anfrage):
            ergebnis = alt(anfrage)
            f.positionen, f.fehler = None, (-10004, "No IPC connection")
            return ergebnis
        f.order_send = senden_und_verstummen
        aus = self.sende(f, kauf(f), ab.KAUF)
        self.assertEqual((aus.klasse, aus.abgleich, aus.wirksam, aus.menge),
                         (ab.AUSGEFUEHRT, ab.NICHT_PRUEFBAR, True, 0.5))
        self.assertEqual([e["auftrag_id"] for e in ab.ungeklaert(ab.lese(self.datei)[0])], ["L-test-1"])

    # ---- Wiederanlauf ----
    def _absicht(self, aktion, **felder):
        """Ein frueherer Lauf hat die Absicht aufgeschrieben und ist danach abgestuerzt."""
        alt = ab.Auftragsbuch(self.datei, "L-gestern")
        return alt.absicht("US500", aktion, modus="handeln", **felder)

    def _wiederanlauf(self, f):
        neu = ab.Auftragsbuch(self.datei, "L-heute")
        return ab.wiederanlauf(f, neu, ab.lese(self.datei)[0], MAGIC, toleranz=0.005)

    def test_wiederanlauf_kauf(self):
        self._absicht(ab.KAUF, menge=0.5, stop=3900.0)
        geklaert = self._wiederanlauf(FakeMT5(positionen=[offene(stop=3900.0)]))
        self.assertEqual([(g["ergebnis"], g["folge"]) for g in geklaert], [(ab.NACHTRAEGLICH, "gekauft")])
        eintrag = ab.lese(self.datei)[0][-1]
        self.assertEqual((eintrag["art"], eintrag["lauf_id"], eintrag["aus_lauf"], eintrag["auftrag_id"]),
                         ("WIEDERANLAUF", "L-heute", "L-gestern", "L-gestern-1"))
        self.assertEqual(ab.ungeklaert(ab.lese(self.datei)[0]), [])          # geklaert ist geklaert
        self.assertEqual(self._wiederanlauf(FakeMT5()), [])

    def test_wiederanlauf_kauf_ohne_position(self):
        self._absicht(ab.KAUF, menge=0.5, stop=3900.0)
        geklaert = self._wiederanlauf(FakeMT5())                  # kein Geschaeft beim Broker: nie gekauft
        self.assertEqual([(g["ergebnis"], g["folge"]) for g in geklaert], [(ab.NICHT_AUSGEFUEHRT, "nichts")])
        self.datei.unlink()
        self._absicht(ab.KAUF, menge=0.5, stop=3900.0)
        f = FakeMT5()
        f.geschaefte.append(NS(ticket=1, position_id=2, symbol="US500", magic=MAGIC, volume=0.5, price=4000.0,
                               entry=0, comment=""))              # gekauft und schon wieder weg
        geklaert = self._wiederanlauf(f)
        self.assertEqual([(g["ergebnis"], g["folge"]) for g in geklaert], [(ab.ABWEICHUNG, "vermutlich_stop")])
        self.datei.unlink()
        self._absicht(ab.KAUF, menge=0.5, stop=3900.0)
        f = FakeMT5()
        del FakeMT5.history_deals_get                             # Broker ohne Liste der Geschaefte
        try:
            geklaert = self._wiederanlauf(f)
        finally:
            FakeMT5.history_deals_get = _DEALS
        self.assertEqual([g["folge"] for g in geklaert], ["vermutlich_stop"])   # im Zweifel pausieren
        self.assertIn("Nicht zu klaeren", geklaert[0]["hinweis"])

    def test_wiederanlauf_schliessen_und_stop(self):
        self._absicht(ab.SCHLIESSEN, menge=0.5)
        geklaert = self._wiederanlauf(FakeMT5())                  # Position weg: selbst geschlossen, kein Stop
        self.assertEqual([(g["ergebnis"], g["folge"]) for g in geklaert], [(ab.NACHTRAEGLICH, "geschlossen")])
        self.datei.unlink()
        self._absicht(ab.SCHLIESSEN, menge=0.5)
        geklaert = self._wiederanlauf(FakeMT5(positionen=[offene()]))
        self.assertEqual([(g["ergebnis"], g["folge"]) for g in geklaert], [(ab.NICHT_AUSGEFUEHRT, "nichts")])
        self.datei.unlink()
        self._absicht(ab.STOP_NACHZIEHEN, stop=3850.0)
        geklaert = self._wiederanlauf(FakeMT5(positionen=[offene(stop=3800.0)]))
        self.assertEqual(geklaert[0]["ergebnis"], ab.NICHT_AUSGEFUEHRT)
        self.assertIn("Der Stop liegt bei 3800.0, nicht bei 3850.0", geklaert[0]["hinweis"])

    def test_wiederanlauf_ohne_auskunft_bleibt_offen(self):
        self._absicht(ab.KAUF, menge=0.5, stop=3900.0)
        f = FakeMT5()
        f.positionen, f.fehler = None, (-10004, "No IPC connection")
        geklaert = self._wiederanlauf(f)
        self.assertEqual([(g["ergebnis"], g["folge"]) for g in geklaert], [(ab.NICHT_PRUEFBAR, "unklar")])
        self.assertEqual(len(ab.ungeklaert(ab.lese(self.datei)[0])), 1)

    # ---- Die Datei ----
    def test_halbe_letzte_zeile_geht_nicht_verloren(self):
        self.buch.schreibe("LAUF", modus="handeln")
        with self.datei.open("ab") as f:
            f.write(b'{"art": "ABSICHT", "auftrag_id": "L-ab')     # Abbruch mitten im Schreiben
        self.buch.schreibe("LAUF_ENDE")
        eintraege, kaputt = ab.lese(self.datei)
        self.assertEqual(([e["art"] for e in eintraege], kaputt), (["LAUF", "LAUF_ENDE"], 1))

    def test_keine_kontodaten_im_auftragsbuch(self):
        f = FakeMT5()
        self.sende(f, kauf(f), ab.KAUF)
        text = self.datei.read_text(encoding="utf-8")
        for verboten in ("Testbroker", "login", "server", "password"):
            self.assertNotIn(verboten, text)

    def test_lauf_id_und_fingerabdruck(self):
        nummer = ab.lauf_id_neu(dt.datetime(2026, 11, 21, 21, 30, 5, tzinfo=dt.timezone.utc))
        self.assertRegex(nummer, r"^L261121-213005-[0-9a-f]{4}$")
        abdruck = ab.code_fingerabdruck([__file__, Path(self.ordner.name) / "gibt_es_nicht.py"])
        self.assertRegex(abdruck[Path(__file__).name], r"^[0-9a-f]{12}$")
        self.assertEqual(abdruck["gibt_es_nicht.py"], "nicht lesbar")
        self.assertEqual(set(ab.umgebung()), {"python", "pandas", "numpy"})


_DEALS = FakeMT5.history_deals_get


if __name__ == "__main__":
    unittest.main()
