"""Regressionen aus der Projektpruefung, alle ohne Netz oder Broker."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import pandas as pd

import auftragsbuch as ab
import validierung as v
from nachrichten import meldung as ml
from unternehmen import ueberraschung as ue, zulieferer_studie as zs


class Regressionen(unittest.TestCase):
    def test_korb_haelt_stuecke_zwischen_orders(self):
        index = pd.bdate_range("2020-01-01", periods=3)
        kurse = {name: pd.DataFrame({"Open": op, "Close": cl}, index=index) for name, op, cl in
                 [("A", [100, 100, 200], [100, 200, 200]), ("B", [100]*3, [100, 100, 200])]}
        g = pd.DataFrame(0.5, index=index, columns=["A", "B"])
        sim = v.simuliere(kurse, g, v.KEINE_KOSTEN)
        self.assertAlmostEqual((1 + sim.renditen).prod(), 2.0)
        self.assertEqual(list(sim.orders_je_tag), [0, 2, 0])
        self.assertAlmostEqual(sim.gewichte["A"].iloc[-1], 2/3)

    def test_swap_wochenende_ohne_hebel(self):
        idx = pd.to_datetime(["2020-01-02", "2020-01-03", "2020-01-06"])
        kurse = pd.DataFrame({"Open": 100, "Close": 100}, index=idx)
        kosten = v.KostenModell(0, 0, 0, 0, 0, 0, swap_pa=0.10)
        for symbole in (["A"], ["A", "B"]):
            sim = v.simuliere(dict.fromkeys(symbole, kurse), pd.DataFrame(1/len(symbole), idx, symbole), kosten)
            self.assertAlmostEqual(sim.kosten.iloc[-1], 0.1 * 3/365)

    def test_broker_unbekannt_kauft_nicht(self):
        broker, risiko = Mock(), Mock()
        broker.positions_get.return_value = None
        broker.last_error.return_value = (-1, "offline")
        risiko.ist_notaus.return_value = False
        out = ab.ausfuehren(broker, ab.Auftragsbuch(None), risiko, {"symbol": "A"}, ab.KAUF, 3, True)
        self.assertEqual(out.klasse, ab.NICHT_GESENDET)
        broker.order_send.assert_not_called()

    def test_position_lesen_unterscheidet_leer_von_unbekannt(self):
        """MT5 liefert bei einem Fehler None. Ein leeres Konto ist eine leere Liste oder None mit Code 1 (Erfolg).
        Nur diese beiden zaehlen als 'nichts offen'. Jeder andere Code heisst: Stand unbekannt, kein Kauf."""
        def lesen(antwort, fehler=(1, "Success")):
            broker = Mock()
            broker.positions_get.return_value = antwort
            broker.last_error.return_value = fehler
            return ab.position_lesen(broker, "A", 3)
        eigene, fremde = Mock(symbol="A", magic=3), Mock(symbol="A", magic=9)
        self.assertEqual(lesen(()), (True, None))
        self.assertEqual(lesen(None), (True, None))                              # None, aber ausdruecklich Erfolg
        self.assertEqual(lesen((fremde,)), (True, None))
        self.assertEqual(lesen((eigene, fremde)), (True, eigene))
        for fehler in ((-1, "Terminal: Call failed"), (-10004, "No IPC connection"), (0, ""), None, ()):
            self.assertEqual(lesen(None, fehler), (False, None), fehler)
        self.assertEqual(lesen((eigene, Mock(symbol="A", magic=3))), (False, None))    # zwei eigene: unklar

    def test_revidierter_titel_ist_erst_ab_aenderung_lesbar(self):
        alt = ml.Meldung("Alt", "A", "2020-01-02T10:00Z", erfasst="2020-01-02T12:00Z", id="a")
        neu = ml.Meldung("Neu", "A", "2020-01-02T10:00Z", erfasst="2020-01-04T12:00Z", id="a")
        with tempfile.TemporaryDirectory() as td:
            pfad = Path(td) / "news.jsonl"
            ml.speichere_archiv([neu], pfad)
            self.assertEqual(ml.speichere_archiv([alt], pfad), 0)
            ml.speichere_archiv([neu], pfad)
            self.assertEqual(ml.lade_archiv(pfad, "2020-01-03T12:00Z")[0].titel, "Alt")
            geladen, = ml.lade_archiv(pfad)
            self.assertEqual(geladen.titel, "Neu")
            self.assertEqual(ml.verfuegbar_ab(geladen, nur_titel=True), neu.erfasst)

    def test_konsens_nimmt_letzte_belegte_schaetzung(self):
        idx = pd.to_datetime(["2020-03-31"])
        t = pd.DataFrame({"eps_verwaessert": 3, "bekannt_ab": pd.Timestamp("2020-05-01")}, index=idx)
        k = pd.DataFrame({"kennzahl": "eps", "quartalsende": idx[0], "konsens": [9, 2, 1],
                          "geschaetzt_am": ["2020-05-02", "2020-04-30", "2020-04-01"]})
        self.assertEqual(ue.ueberraschungen(t, konsens=k).eps_konsens.iloc[0], 1)

    def test_zulieferer_zaehlt_zielquartal_einmal(self):
        zeilen = pd.DataFrame({"bekannt": pd.to_datetime(["2020-05-11", "2020-05-12"]),
                               "ende": pd.Timestamp("2020-03-31"), "wachstum": -.2, "accession": "kunde"})
        ziel = pd.DataFrame({"start": [pd.Timestamp("2020-07-01")], "ende": pd.Timestamp("2020-09-30"),
                             "bekannt": pd.Timestamp("2020-11-03"), "wachstum": -.15, "accession": "lieferant"})
        ergebnis, = zs.paar_auswerten(zeilen, ziel)
        self.assertEqual(ergebnis["signal_am"], "2020-05-11")
        self.assertTrue(ergebnis["kuerzung"])
