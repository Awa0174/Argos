import datetime as dt
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd

from ereignisse import kalender
from intraday import aktien_datencheck_mt5 as aktien
from intraday import auswertung as a, datencheck_mt5 as d, replay as r, studie as s
from mt5_attrappe import FakeMT5


class IntradayAttrappe(FakeMT5):
    TIMEFRAME_M1, TIMEFRAME_M5, TIMEFRAME_M30 = 1, 5, 30
    COPY_TICKS_INFO = 1

    def terminal_info(self):
        return SimpleNamespace(maxbars=100_000)

    def copy_rates_range(self, symbol, rahmen, von, bis):
        assert bis.date() < dt.date(2025, 1, 1)
        raster = pd.date_range(von, bis, freq=f"{rahmen}min")
        return pd.DataFrame({"time": [int(zeit.timestamp()) for zeit in raster], "spread": 50})

    def copy_ticks_range(self, symbol, von, bis, flags):
        assert bis.date() < dt.date(2025, 1, 1)
        return pd.DataFrame({"time": [int(von.timestamp()) + 5], "bid": [100], "ask": [101]})


class TestDatencheck(unittest.TestCase):
    def setUp(self):
        self.zeitraum = s.Zeitraum(dt.date(2020, 1, 1), dt.date(2025, 1, 1))

    def test_datumsgrenze_ohne_kurspreise(self):
        mt5 = IntradayAttrappe()
        ergebnis = d.zeitgrenzen(mt5, "US500")
        self.assertEqual(ergebnis["M1"][2], 601)
        self.assertEqual(ergebnis["M1"][0], pd.Timestamp("2023-12-31 19:00", tz=kalender.ZONE))
        self.assertFalse(mt5.gesendet)

    def test_holdout_auch_bei_direktem_aufruf_gesperrt(self):
        with self.assertRaisesRegex(ValueError, "Holdout"):
            d.datencheck(None, "US500", dt.date(2024, 12, 31), dt.date(2025, 1, 1),
                         self.zeitraum, False, None)

    def test_cli_verweigert_preise_ohne_registrierung(self):
        with patch.object(d, "lade_zeitraum", side_effect=ValueError("unregistriert")), patch(
            "sys.argv", ["datencheck"]
        ), patch("sys.stderr"):
            with self.assertRaises(SystemExit) as fehler:
                d.main()
            self.assertEqual(fehler.exception.code, 1)

    def test_registrierung_wird_eingelesen(self):
        with tempfile.TemporaryDirectory() as ordner:
            pfad = Path(ordner) / "HYPOTHESEN.md"
            pfad.write_text("Nur ein Entwurf", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Registrierung"):
                s.lade_zeitraum(pfad)
            pfad.write_text(f"<!-- {s.REGEL}: Beginn -->\n```json\n"
                            '{"regel":"Intraday-Momentum US500 v1","freigegeben":true,'
                            '"entwicklung_ab":"2020-01-01","holdout_ab":"2025-01-01"}\n'
                            f"```\n<!-- {s.REGEL}: Ende -->", encoding="utf-8")
            self.assertEqual(s.lade_zeitraum(pfad), self.zeitraum)

    def test_datencheck_berichtet_alle_vier_fenster(self):
        mt5 = IntradayAttrappe()
        gespeicherte = {}
        tag = dt.date(2024, 11, 4)
        text = d.datencheck(mt5, "US500", tag, tag, self.zeitraum, True, gespeicherte.__setitem__)
        self.assertIn("Alle vier Fenster brauchbar · 1/1", text)
        self.assertEqual(len(gespeicherte["M1"]), 390)
        self.assertEqual(len(gespeicherte["M30"]), 13)
        self.assertEqual(s.zeitpunkt(tag, "einstieg").hour, 20)
        self.assertFalse(mt5.gesendet)

    def test_vorheriger_verkuerzter_schluss_und_kein_zukunftssignal(self):
        vortag, tag = dt.date(2024, 11, 29), dt.date(2024, 12, 2)
        zeit = s.kontrollpunkte(tag, vortag)
        self.assertEqual(zeit["schluss_vortag"].hour, 18)
        index = [zeit["schluss_vortag"] - pd.Timedelta(seconds=1),
                 zeit["signal"] - pd.Timedelta(seconds=1),
                 zeit["signal"], zeit["einstieg"], zeit["ausstieg"]]
        ticks = pd.DataFrame({"bid": [100, 99, 105, 100, 102], "ask": [101, 100, 106, 101, 103]}, index=index)
        erg = r.replay(ticks, tag, tag, self.zeitraum, kosten_bp=1, ausschluesse=[]).iloc[0]
        self.assertFalse(erg.signal_long)
        self.assertEqual(erg.strategie_bp, 0)
        self.assertAlmostEqual(erg.taeglich_long_bp, 10_000 * (102 / 101 - 1) - 1)
        self.assertLess(erg.taeglich_long_stress_bp, erg.taeglich_long_bp)
        erg = r.replay(ticks.iloc[:-1], tag, tag, self.zeitraum, kosten_bp=1, ausschluesse=[]).iloc[0]
        self.assertIn("Ausstiegsquote", erg.status)
        self.assertIsNone(erg.taeglich_long_bp)

    def test_vergleiche_zaehlen_cash_und_kennzeichnen_fehlenden_ausstieg(self):
        tage = pd.DataFrame({
            "sitzung": [dt.date(2024, 12, tag) for tag in (2, 3, 4)],
            "status": ["ausgewertet", "ausgewertet", "Ausstiegsquote fehlt"],
            "signal_long": [True, False, True],
            "strategie_bp": [10., 0., None], "taeglich_long_bp": [10., -4., None],
            "strategie_stress_bp": [8., 0., None], "taeglich_long_stress_bp": [8., -6., None],
        })
        ergebnis = a.auswerten(tage, blocklaenge=1, wiederholungen=100, seed=42)
        self.assertEqual(ergebnis["fehlende_ausstiege"], 1)
        self.assertEqual(ergebnis["trades"], 1)
        self.assertEqual(ergebnis["netto_bp"], 5)
        self.assertEqual(ergebnis["vorteil_bp"], 2)
        self.assertGreater(ergebnis["vorteil_gegen_zufall_bp"], 0)

    def test_spaetes_signal_verwendet_nur_quotes_vor_dem_einstieg(self):
        vortag, tag = dt.date(2024, 12, 2), dt.date(2024, 12, 3)
        zeit = s.kontrollpunkte(tag, vortag)
        vorher = pd.Timedelta(milliseconds=1)
        index = [zeit["schluss_vortag"] - vorher, zeit["signal"] - vorher,
                 zeit["einstieg"] - vorher, zeit["einstieg"], zeit["ausstieg"]]
        ticks = pd.DataFrame({"bid": [100, 99, 101, 98, 103],
                              "ask": [100.1, 99.1, 101.1, 98.1, 103.1]}, index=index)
        optionen = {"kosten_bp": 2, "ausschluesse": []}
        frueh = r.replay(ticks, tag, tag, self.zeitraum, **optionen).iloc[0]
        spaet = r.replay(ticks, tag, tag, self.zeitraum, spaetes_signal=True, **optionen).iloc[0]
        self.assertFalse(frueh.signal_long)
        self.assertTrue(spaet.signal_long)
        self.assertEqual(spaet.einstieg, zeit["einstieg"])
        self.assertEqual(spaet.brief, 98.1)
        fehlt = r.replay(ticks.drop(index[2]), tag, tag, self.zeitraum, spaetes_signal=True, **optionen).iloc[0]
        self.assertIn("Referenzquote fehlt", fehlt.status)

    def test_spaeter_tickabruf_bleibt_vor_signalzeit_und_holdout(self):
        mt5 = IntradayAttrappe()
        tag = dt.date(2024, 12, 31)
        ticks, brauchbar, fehler = d.spaete_signalquotes(mt5, tag, tag, self.zeitraum)
        self.assertEqual((brauchbar, fehler), (1, 0))
        self.assertLess(ticks.zeit_utc.max(), s.zeitpunkt(tag, "einstieg"))
        with self.assertRaisesRegex(ValueError, "Holdout"):
            d.spaete_signalquotes(mt5, tag, dt.date(2025, 1, 2), self.zeitraum)

    def test_aktienprobe_unterscheidet_fehlende_titel_und_leeres_volumen(self):
        class AktienAttrappe(IntradayAttrappe):
            def symbols_get(self):
                return [SimpleNamespace(name="AAPL")]

            def copy_rates_range(self, symbol, rahmen, von, bis):
                balken = super().copy_rates_range(symbol, rahmen, von, bis)
                return balken.assign(real_volume=0, tick_volume=50)

        mt5 = AktienAttrappe()
        bericht = aktien.pruefen(mt5)
        self.assertIn("| AAPL | 2024-02-15 | 390 | 0 | ja | ja |", bericht)
        self.assertIn("TWTR · Kürzel im Terminal nicht auswählbar", bericht)
        self.assertFalse(mt5.gesendet)
