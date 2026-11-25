import datetime as dt
import unittest

import pandas as pd

from ereignisse import kalender
from intraday import aktien_orb as orb
from intraday.aktien_orb_regel import Aktienregel, lade_aktienregel
from intraday.aktien_orb_replay import sitzung
from intraday.aktien_orb_starten import entwicklungsplan
from intraday.aktienpilot_datencheck import KUERZEL, ticker


TAG = dt.date(2023, 3, 13)  # erster regulärer Handelstag nach der US-Zeitumstellung


def balken():
    start = kalender.eroeffnung(TAG)
    index = pd.date_range(start - orb.MINUTE, periods=92, freq=orb.MINUTE).tz_convert("UTC")
    return pd.DataFrame({"close": 100., "high": 101., "volume": 20}, index=index)


class TestEroeffnungsausbruch(unittest.TestCase):
    def test_eroeffnung_nimmt_nur_fuenf_regulaere_balken(self):
        tabelle = balken()
        start = kalender.eroeffnung(TAG)
        tabelle.loc[start - orb.MINUTE, "high"] = 150
        tabelle.loc[start + 5 * orb.MINUTE, ["high", "volume"]] = [160, 900]
        self.assertEqual(orb.eroeffnung(tabelle, TAG), orb.Eroeffnung(101., 100.))
        self.assertIsNone(orb.eroeffnung(tabelle.drop(start + 4 * orb.MINUTE), TAG))
        tabelle.loc[start + 4 * orb.MINUTE, "volume"] = 0
        self.assertIsNone(orb.eroeffnung(tabelle, TAG))

    def test_auswahl_verlangt_20_positive_vortage_und_ordnet_gleichstand(self):
        aktuell = {"0003": 200, "0002": 200, "0009": 80, "0004": 250, "0005": 500,
                   "0006": 500, "0007": 500, "0008": 500, "0001": 400}
        vorher = {cusip: [100] * 20 for cusip in aktuell}
        vorher["0006"] = [100] * 19
        vorher["0007"][-1] = None
        vorher["0008"][0] = 0
        ergebnis = orb.auswahl(aktuell, vorher, TAG)
        self.assertEqual(ergebnis.strategie, ("0005", "0001", "0004", "0002"))
        self.assertEqual(ergebnis.rvol["0002"], 2)
        self.assertEqual(len(ergebnis.vergleich), 4)
        self.assertEqual(len(set(ergebnis.vergleich)), 4)
        self.assertTrue(set(ergebnis.vergleich) <= set(ergebnis.rvol))
        self.assertFalse({"0006", "0007", "0008"} & set(ergebnis.rvol))
        self.assertEqual(ergebnis, orb.auswahl(dict(reversed(list(aktuell.items()))), vorher, TAG))

    def test_cash_ohne_auswahl_und_feste_slotgroesse(self):
        einzeln = orb.auswahl({"0001": 201}, {"0001": [100] * 20}, TAG)
        self.assertEqual(einzeln.strategie, einzeln.vergleich)
        self.assertEqual(len(einzeln.strategie) * orb.SLOTGEWICHT, 0.25)
        y = orb.auswahl({}, {}, TAG)
        self.assertEqual((y.strategie, y.vergleich), ((), ()))

    def test_signal_nutzt_minutenschluss_mit_beobachtungsverzoegerung(self):
        tabelle = balken()
        start = kalender.eroeffnung(TAG)
        tabelle.loc[start + 5 * orb.MINUTE, "high"] = 108
        tabelle.loc[start + 6 * orb.MINUTE, "close"] = 101
        tabelle.loc[start + 7 * orb.MINUTE, "close"] = 102
        ergebnis = orb.ausbruch(tabelle, TAG, 101.)
        self.assertEqual(ergebnis.status, "signal")
        self.assertEqual(ergebnis.balken_ende, pd.Timestamp("2023-03-13T13:38:00Z"))
        self.assertEqual(ergebnis.signal_am, pd.Timestamp("2023-03-13T13:38:35Z"))

    def test_luecke_vor_signal_ist_offen_luecke_danach_ist_irrelevant(self):
        tabelle = balken()
        start = kalender.eroeffnung(TAG)
        tabelle.loc[start + 8 * orb.MINUTE, "close"] = 102
        frueh = tabelle.drop(start + 7 * orb.MINUTE)
        spaet = tabelle.drop(start + 9 * orb.MINUTE)
        self.assertEqual(orb.ausbruch(frueh, TAG, 101).status, "datenluecke")
        self.assertEqual(orb.ausbruch(spaet, TAG, 101).status, "signal")

    def test_minute_mit_ende_11_uhr_zaehlt_spaetere_minute_nicht(self):
        tabelle = balken()
        endzeit = kalender.eroeffnung(TAG) + 90 * orb.MINUTE
        tabelle.loc[endzeit, "close"] = 102
        self.assertEqual(orb.ausbruch(tabelle, TAG, 101).status, "kein_signal")
        tabelle.loc[endzeit - orb.MINUTE, "close"] = 102
        self.assertEqual(orb.ausbruch(tabelle, TAG, 101).balken_ende, endzeit)

    def test_replay_verlangt_strikt_spaeteren_quote_und_erhaelt_ausfall(self):
        regel = lade_aktienregel()
        tabellen = {str(n): balken() for n in range(24)}
        trigger = kalender.eroeffnung(TAG) + 5 * orb.MINUTE
        tabellen["0"].loc[trigger, "close"] = 102
        vorvolumen = {name: [50 if name == "0" else 100] * 20 for name in tabellen}
        signal = trigger + orb.MINUTE + orb.BEOBACHTUNGSLAG
        ausstieg = kalender.schluss(TAG) - orb.MINUTE
        zeit = pd.DatetimeIndex([signal, signal + pd.Timedelta(milliseconds=1), ausstieg]).as_unit("us")
        verfuegbar = pd.DataFrame({"bid": [100, 102, 104], "ask": [100.01, 102.01, 104.01]}, index=zeit)
        fertig = sitzung(TAG, tabellen, vorvolumen, lambda *args: verfuegbar, regel)
        trade = fertig["arme"]["strategie"]["0"]
        self.assertEqual(trade["einstieg"], zeit[1])
        netto = (104 / 102.01 - 1) * 10000 - 2
        self.assertAlmostEqual(fertig["netto"]["strategie"]["netto_bp"], netto / 4)
        fehlt = sitzung(TAG, tabellen, vorvolumen, lambda *args: verfuegbar.iloc[:2], regel)
        self.assertEqual(fehlt["arme"]["strategie"]["0"]["status"], "ausstiegsquote_fehlt")
        self.assertIsNone(fehlt["netto"])

    def test_split_leert_den_vorlauf_vor_der_sitzung(self):
        start = dt.date(2024, 2, 1)
        tage = kalender.handelstage(start, dt.date(2024, 3, 20))
        tag, holdout = tage[20].date(), tage[21].date()
        regel = Aktienregel(start, tag, holdout, lade_aktienregel().parameter)
        splits = {cusip: {tag} for cusip in list(KUERZEL)[:5]}
        gelesen = []

        def abruf(regel, datum):
            gelesen.append(datum)
            index = pd.date_range(kalender.eroeffnung(datum), periods=5, freq="min")
            roh = [{"t": z.isoformat(), "h": 101, "c": 100, "v": 20} for z in index]
            daten = {"feed": "sip", "adjustment": "raw", "timeframe": "1Min",
                     "symbole": {cusip: ticker(cusip, datum) for cusip in KUERZEL},
                     "balken": dict.fromkeys(KUERZEL, roh)}
            return daten, {"sha256": "test"}

        ohne, _ = entwicklungsplan(regel, {}, abruf=abruf)
        mit, _ = entwicklungsplan(regel, splits, abruf=abruf)
        self.assertEqual((ohne[0]["status"], ohne[0]["verfuegbar"]), ("geplant", 24))
        self.assertEqual((mit[0]["status"], mit[0]["verfuegbar"]), ("zu_wenig_aktien", 19))
        self.assertTrue(all(datum < holdout for datum in gelesen))


if __name__ == "__main__":
    unittest.main()
