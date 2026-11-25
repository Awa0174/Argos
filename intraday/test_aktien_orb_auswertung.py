"""Regressionsfälle für die paarweise Aktien-ORB-Auswertung."""
from types import SimpleNamespace
import unittest

from intraday.aktien_orb_auswertung import auswerten


def regel(**abweichung):
    parameter = {"bootstrap_block": 2, "bootstrap_wiederholungen": 50, "seed": 0,
                 "min_sitzungsabdeckung": 0.5, "min_trades": 1,
                 "max_fehlende_ausstiege": 0.01, "min_netto_bp_trade": 2}
    return SimpleNamespace(parameter={**parameter, **abweichung})


def tag(netto=8, stress=4):
    return {
        "status": "ausgewertet",
        "arme": {
            "strategie": {"1": {"status": "trade", "netto_bp": netto}},
            "vergleich": {"1": {"status": "cash"}},
        },
        "netto": {"strategie": {"netto_bp": netto / 4, "stress_bp": stress / 4},
                  "vergleich": {"netto_bp": 0.0, "stress_bp": 0.0}},
    }


class TestAktienAuswertung(unittest.TestCase):
    def test_notionals_und_nulltage(self):
        cash = tag(netto=0, stress=0)
        cash["arme"]["strategie"]["1"] = {"status": "cash"}
        erg = auswerten([tag(), cash, tag(), tag()], regel())
        self.assertEqual(erg["arme"]["strategie"]["trades"], 3)
        self.assertEqual(erg["arme"]["strategie"]["netto_bp"], 1.5)
        self.assertEqual(erg["arme"]["strategie"]["netto_bp_trade"], 8)
        self.assertEqual(erg["urteil"], "bestanden · Entwicklung")

    def test_fehlender_ausstieg_ausserhalb_der_paare_zaehlt(self):
        fehlt = {"status": "datenluecke", "arme": {
            "strategie": {"1": {"status": "ausstiegsquote_fehlt"}},
            "vergleich": {"1": {"status": "trade", "netto_bp": 999}},
        }}
        erg = auswerten([tag(), fehlt, {"status": "balken_fehlen"}, tag()], regel())
        self.assertEqual(erg["abdeckung"], 0.5)
        self.assertEqual(erg["arme"]["strategie"]["moegliche_einstiege"], 3)
        self.assertEqual(erg["arme"]["vergleich"]["trades"], 0)
        self.assertEqual(erg["arme"]["vergleich"]["moegliche_einstiege"], 1)
        self.assertEqual(erg["arme"]["vergleich"]["netto_bp"], 0)
        self.assertFalse(erg["datenkriterien"]["ausstiegsabdeckung_strategie"])
        self.assertEqual(erg["urteil"], "offen · Daten- oder Stichprobengrenze")

    def test_stress_kann_regel_widerlegen(self):
        erg = auswerten([tag(stress=-1)] * 4, regel())
        self.assertTrue(erg["kriterien"]["netto_gegen_cash"])
        self.assertFalse(erg["kriterien"]["kostenstress_gegen_cash"])
        self.assertEqual(erg["urteil"], "nicht bestanden · Entwicklung")

    def test_ohne_paare_bleibt_ergebnis_offen(self):
        erg = auswerten([{"status": "balken_fehlen"}] * 4, regel())
        self.assertEqual(erg["abdeckung"], 0.0)
        self.assertIsNone(erg["vorteil_bp"])
        self.assertIsNone(erg["vorteil_intervall_95_bp"])
        self.assertEqual(erg["urteil"], "offen · Daten- oder Stichprobengrenze")
