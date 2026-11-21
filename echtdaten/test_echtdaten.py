"""Tests fuer echtdaten/ (ohne Internet: alle Abrufe sind nachgebaut).
Start: python -m unittest echtdaten.test_echtdaten"""
from __future__ import annotations

import datetime as dt
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from echtdaten import archiv, backtest_echt, starten
from echtdaten import quellen as q

UTC = dt.timezone.utc


def kunstkurse(tage: int = 3000, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2004-06-01", periods=tage)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, tage)))
    opn = close * (1 + rng.normal(0, 0.002, tage))
    t = pd.DataFrame({"Open": opn, "High": np.maximum(opn, close) * 1.002, "Low": np.minimum(opn, close) * 0.998,
                      "Close": close, "Adj Close": close * np.linspace(0.8, 1.0, tage), "Volume": 1000},
                     index=idx)
    t.index.name = "Date"
    return t


class ArchivTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_nie_ueberschreiben_und_pruefsumme(self):
        zeit = dt.datetime(2026, 11, 21, 20, 0, 0, tzinfo=UTC)
        a = archiv.ablegen("kurse", "SPY", b"eins", "csv", ordner=self.ordner, zeit=zeit)
        b = archiv.ablegen("kurse", "SPY", b"zwei", "csv", ordner=self.ordner, zeit=zeit)
        self.assertNotEqual(a, b)
        e = archiv.eintraege(self.ordner)
        self.assertEqual(len(e), 2)
        self.assertEqual(archiv.lesen(e[0], self.ordner), b"eins")
        self.assertEqual(archiv.lesen(e[1], self.ordner), b"zwei")

    def test_veraenderte_datei_faellt_auf(self):
        archiv.ablegen("kurse", "SPY", b"echt", "csv", ordner=self.ordner)
        e = archiv.eintraege(self.ordner)[0]
        import gzip
        (self.ordner / e["datei"]).write_bytes(gzip.compress(b"gefaelscht"))
        with self.assertRaises(ValueError):
            archiv.lesen(e, self.ordner)

    def test_stand_bis_point_in_time(self):
        for tag, inhalt in ((1, b"alt"), (5, b"mittel"), (9, b"neu")):
            archiv.ablegen("fred", "PAYEMS", inhalt, "json", ordner=self.ordner,
                           zeit=dt.datetime(2026, 11, tag, 12, tzinfo=UTC))
        self.assertIsNone(archiv.stand_bis("fred", "PAYEMS", "2026-10-31", self.ordner))
        self.assertEqual(archiv.lesen(archiv.stand_bis("fred", "PAYEMS", "2026-11-06", self.ordner), self.ordner),
                         b"mittel")
        self.assertEqual(archiv.lesen(archiv.stand_bis("fred", "PAYEMS", None, self.ordner), self.ordner), b"neu")
        self.assertEqual(archiv.lesen(archiv.stand_bis("fred", "PAYEMS", dt.date(2026, 11, 1), self.ordner),
                                      self.ordner), b"alt")

    def test_halbe_letzte_zeile_wird_uebersprungen(self):
        archiv.ablegen("kurse", "SPY", b"x", "csv", ordner=self.ordner)
        with open(self.ordner / archiv.VERZEICHNIS, "a", encoding="utf-8") as f:
            f.write('{"abruf_utc": "2026-')
        self.assertEqual(len(archiv.eintraege(self.ordner)), 1)

    def test_schluessel_nie_im_verzeichnis(self):
        archiv.ablegen("eia", "X", b"{}", "json", adresse="https://api.eia.gov/v2/x?api_key=GEHEIM123&offset=0",
                       ordner=self.ordner)
        text = (self.ordner / archiv.VERZEICHNIS).read_text(encoding="utf-8")
        self.assertNotIn("GEHEIM123", text)
        self.assertIn("api_key=***", text)

    def test_abdruck_wie_laufzettel(self):
        t = kunstkurse(50)
        import hashlib
        erwartet = hashlib.sha256(t.to_csv(lineterminator="\n", float_format="%.17g").encode()).hexdigest()[:16]
        self.assertEqual(archiv.abdruck_tabelle(t), erwartet)


class QuellenTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_kurse_yahoo_und_zurueck_aus_archiv(self):
        t = kunstkurse(300)
        a = q.abruf_kurse("SPY", ordner=self.ordner, laden=lambda tk, s: t.copy())
        self.assertTrue(a.ok)
        self.assertEqual(a.zeilen, 300)
        zurueck, e = q.kurse_aus_archiv("SPY", ordner=self.ordner)
        pd.testing.assert_frame_equal(zurueck[["Close", "Adj Close"]], t[["Close", "Adj Close"]], check_freq=False)
        self.assertEqual(e["abdruck"], archiv.abdruck_tabelle(t))

    def test_kurse_yahoo_multiindex(self):
        t = kunstkurse(10)
        t.columns = pd.MultiIndex.from_product([t.columns, ["SPY"]])
        a = q.abruf_kurse("SPY", ordner=self.ordner, laden=lambda tk, s: t)
        self.assertTrue(a.ok)

    def test_stooq_als_ersatz_mit_hinweis(self):
        def kaputt(tk, s):
            raise RuntimeError("Yahoo weg")
        csv = b"Date,Open,High,Low,Close,Volume\n2024-01-02,1,1,1,1,10\n2024-01-03,2,2,2,2,10\n"
        a = q.abruf_kurse("SPY", ordner=self.ordner, laden=kaputt, holer=lambda u, k: csv)
        self.assertTrue(a.ok)
        self.assertEqual(a.extra["herkunft"], "stooq")
        self.assertIn("nicht dividendenbereinigt", a.hinweis)

    def test_beide_kurs_quellen_weg(self):
        def kaputt(tk, s):
            raise RuntimeError("Yahoo weg")
        with self.assertRaises(RuntimeError):
            q.abruf_kurse("SPY", ordner=self.ordner, laden=kaputt, holer=lambda u, k: b"<html>apikey</html>")

    def test_fred_mit_nachgebauten_zeilen(self):
        zeilen = [{"realtime_start": "2020-02-07", "realtime_end": "2020-03-05", "date": "2020-01-01", "value": "100"},
                  {"realtime_start": "2020-03-06", "realtime_end": "9999-12-31", "date": "2020-01-01", "value": "101"},
                  {"realtime_start": "2020-03-06", "realtime_end": "9999-12-31", "date": "2020-02-01", "value": "102"}]
        a = q.abruf_fred("PAYEMS", ordner=self.ordner, beobachtungen=lambda s: zeilen)
        self.assertTrue(a.ok)
        self.assertEqual(a.zeilen, 3)
        self.assertIn("2 Datenstaende", a.probe)
        self.assertEqual(json.loads(archiv.lesen(archiv.eintraege(self.ordner)[0], self.ordner)), zeilen)

    def test_eia_schluessel_bleibt_geheim(self):
        antwort = {"response": {"data": [{"period": "2024-01-05", "value": "430.1"},
                                         {"period": "2024-01-12", "value": "429.0"}]}}
        gesehen = []

        def holer(u, k):
            gesehen.append(u)
            return json.dumps(antwort).encode()
        with mock.patch.dict(os.environ, {"EIA_API_KEY": "GEHEIM-EIA"}):
            a = q.abruf_eia("PET.WCESTUS1.W", ordner=self.ordner, holer=holer)
        self.assertTrue(a.ok, a.probe)
        self.assertEqual(a.zeilen, 2)
        self.assertIn("GEHEIM-EIA", gesehen[0])                      # der Server bekommt ihn ...
        text = (self.ordner / archiv.VERZEICHNIS).read_text(encoding="utf-8")
        self.assertNotIn("GEHEIM-EIA", text)                        # ... das Verzeichnis nie

    def test_eia_ohne_schluessel(self):
        with mock.patch.dict(os.environ, {"EIA_API_KEY": ""}), mock.patch.object(q, "_schluessel",
                                                                                   side_effect=RuntimeError("EIA_API_KEY fehlt")):
            with self.assertRaises(RuntimeError):
                q.abruf_eia("X", ordner=self.ordner, holer=lambda u, k: b"{}")

    def test_fehlermeldung_ohne_schluessel(self):
        import urllib.error

        def holer(u, k):
            raise urllib.error.HTTPError(u, 403, "nein", None, None)
        with self.assertRaises(RuntimeError) as f:
            q.holen("https://x/?api_key=GEHEIM9", holer=holer, versuche=1)
        self.assertNotIn("GEHEIM9", str(f.exception))

    def test_gdelt(self):
        antwort = {"timeline": [{"series": "Article Count",
                                 "data": [{"date": "20240101T000000Z", "value": 10},
                                          {"date": "20240102T000000Z", "value": 12}]}]}
        a = q.abruf_gdelt("opec", "OPEC", ordner=self.ordner, holer=lambda u, k: json.dumps(antwort).encode())
        self.assertTrue(a.ok)
        self.assertEqual((a.von, a.bis), ("2024-01-01", "2024-01-02"))

    def test_gdelt_ohne_tabelle(self):
        with self.assertRaises(RuntimeError):
            q.abruf_gdelt("x", "x", ordner=self.ordner, holer=lambda u, k: b"Please limit requests")

    def test_cftc(self):
        zeilen = [{"report_date_as_yyyy_mm_dd": "2024-01-02T00:00:00.000", "noncomm_positions_long_all": "5"}]
        a = q.abruf_cftc("gold", "088691", ordner=self.ordner, holer=lambda u, k: json.dumps(zeilen).encode())
        self.assertTrue(a.ok)
        self.assertEqual(a.von, "2024-01-02")

    def test_sec_mit_nachgebautem_client(self):
        from unternehmen import demo_daten
        client = mock.Mock()
        client.cik_von.return_value = 1234
        sub, facts = demo_daten.demo_submissions_und_dokumente()[0], demo_daten.demo_companyfacts()
        client.submissions.return_value = sub
        client.companyfacts.return_value = facts
        ergebnis = q.abruf_sec("DEMO", ordner=self.ordner, client=client)
        self.assertEqual(len(ergebnis), 2)
        self.assertTrue(all(a.ok for a in ergebnis))
        self.assertGreater(ergebnis[0].zeilen, 0)
        self.assertIn("Quartale", ergebnis[1].probe)

    def test_katalog_hat_alle_quellen(self):
        k = q.katalog()
        for quelle in starten.QUELLEN:
            self.assertTrue(k[quelle], quelle)
        self.assertIn("SPY", k["kurse"])
        self.assertIn("PAYEMS", k["fred"])


class StartenTest(unittest.TestCase):
    def test_eine_quelle_faellt_aus_andere_laufen_weiter(self):
        with tempfile.TemporaryDirectory() as tmp:
            katalog = {"kurse": ["SPY", "GLD"], "fred": [], "eia": [], "sec": [], "gdelt": [], "cftc": []}

            def abruf(t, ordner=None):
                if t == "GLD":
                    raise SystemExit("Yahoo weg, api_key=GEHEIM")
                return q.Abruf("kurse", t, ok=True, zeilen=5)
            with mock.patch.object(q, "abruf_kurse", side_effect=abruf):
                abrufe = starten.laufen(["kurse"], ordner=tmp, katalog=katalog)
        self.assertEqual([a.ok for a in abrufe], [False, True] if abrufe[0].name == "GLD" else [True, False])
        text = starten.bericht(abrufe, "2026-11-21")
        self.assertIn("1 von 2", text)
        self.assertNotIn("GEHEIM", text)


class BacktestTest(unittest.TestCase):
    def test_holdout_bleibt_zu(self):
        roh = kunstkurse(3000)
        kurse, hinweis = backtest_echt.bereinigt(roh)
        self.assertEqual(hinweis, "")
        self.assertGreaterEqual(kurse.index.min(), pd.Timestamp(backtest_echt.START))
        e = backtest_echt.rechnen(kurse, "SPY", bootstrap=50)
        grenze = pd.Timestamp(e["holdout_start"])
        self.assertLess(e["kurve_regel"].index.max(), grenze)
        self.assertLess(e["kurve_bench"].index.max(), grenze)
        # gleiche Grenze wie validierung.teile_holdout auf denselben Kursen
        import validierung as v
        self.assertEqual(grenze, pd.Timestamp(v.teile_holdout({"SPY": kurse}, 0.2)[1]))

    def test_bereinigung_mit_faktor(self):
        roh = kunstkurse(400)
        kurse, _ = backtest_echt.bereinigt(roh)
        faktor = (roh["Adj Close"] / roh["Close"]).loc[kurse.index]
        np.testing.assert_allclose(kurse["Open"], roh["Open"].loc[kurse.index] * faktor)

    def test_ohne_adj_close_gibt_hinweis(self):
        roh = kunstkurse(400).drop(columns=["Adj Close"])
        _, hinweis = backtest_echt.bereinigt(roh)
        self.assertIn("Dividenden", hinweis)

    def test_bericht_und_grafik(self):
        kurse, _ = backtest_echt.bereinigt(kunstkurse(3000))
        e = backtest_echt.rechnen(kurse, "SPY", bootstrap=50)
        info = {"SPY": {"herkunft": "yahoo", "abruf_utc": "2026-11-21T20:00:00Z", "sha256": "ab" * 32,
                        "abdruck": "1234", "hinweis": ""}}
        text = backtest_echt.bericht([e], info, "2026-11-21")
        self.assertIn("Holdout ab", text)
        self.assertIn("Kaufen und Halten", text)
        self.assertIn("Kurz:", text)
        with tempfile.TemporaryDirectory() as tmp:
            pfad = Path(tmp) / "x.png"
            backtest_echt.grafik(e, pfad)
            self.assertGreater(pfad.stat().st_size, 1000)

    def test_kosten_machen_es_schlechter(self):
        kurse, _ = backtest_echt.bereinigt(kunstkurse(3000))
        e = backtest_echt.rechnen(kurse, "SPY", bootstrap=50)
        s = e["stress"]["Sharpe"]
        self.assertGreaterEqual(s["Kosten x0"], s["Kosten x3"])


if __name__ == "__main__":
    unittest.main()
