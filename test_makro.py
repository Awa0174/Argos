"""
Tests fuer die Makro-Bausteine (Kategorie D, 31 bis 35). Kein Internet, kein API-Schluessel noetig.
Start:  python -m unittest test_makro.py -v
Wie bei test_validierung.py wird auch geprueft, dass die Pruefungen ECHTE Fehler finden
(z. B. ein Merkmal, das heimlich die heutigen, revidierten Daten benutzt).
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import makro_daten as md
import makro_signale as ms
import makro_strategie as mst
import validierung as v
import zentralbank_sprache as zs
from makro_demo import demo_makro

M = pd.Timestamp


def kleine_reihe():
    """Drei Monate Stellen. Januar wird zweimal revidiert.
    10.02.: Jan=100          10.03.: Jan=110, Feb=200        10.04.: Jan=120, Feb=205, Mrz=300"""
    staende = [
        (M("2025-02-10"), pd.Series([100.0], index=[M("2025-01-01")])),
        (M("2025-03-10"), pd.Series([110.0, 200.0], index=[M("2025-01-01"), M("2025-02-01")])),
        (M("2025-04-10"), pd.Series([120.0, 205.0, 300.0],
                                    index=[M("2025-01-01"), M("2025-02-01"), M("2025-03-01")])),
    ]
    return md.VintageReihe.aus_staenden(staende, "TEST")


class TestVintageReihe(unittest.TestCase):           # Grundlage fuer 32 und 34
    def test_stand_am(self):
        r = kleine_reihe()
        self.assertEqual(len(r.stand_am("2025-02-09")), 0)           # vor der ersten Meldung: nichts
        self.assertEqual(r.stand_am("2025-02-10").tolist(), [100.0])
        self.assertEqual(r.stand_am("2025-03-09").tolist(), [100.0])  # Tag vor der Revision
        self.assertEqual(r.stand_am("2025-03-10").tolist(), [110.0, 200.0])
        self.assertEqual(r.aktuell().tolist(), [120.0, 205.0, 300.0])

    def test_erstveroeffentlichung(self):
        e = kleine_reihe().erstveroeffentlichung()
        self.assertEqual(e.loc[M("2025-01-01"), "erstwert"], 100.0)
        self.assertEqual(e.loc[M("2025-01-01"), "aktuell"], 120.0)
        self.assertEqual(e.loc[M("2025-02-01"), "veroeffentlicht"], M("2025-03-10"))
        self.assertEqual(e.loc[M("2025-01-01"), "verzug_tage"], 40)

    def test_bis_vergisst_die_zukunft(self):
        r = kleine_reihe().bis("2025-03-15")
        self.assertEqual(r.aktuell().tolist(), [110.0, 200.0])
        self.assertEqual(len(r.vintage_daten()), 2)

    def test_fred_format_und_datei(self):
        roh = [
            {"realtime_start": "2025-02-07", "realtime_end": "2025-03-06", "date": "2025-01-01", "value": "143"},
            {"realtime_start": "2025-03-07", "realtime_end": "9999-12-31", "date": "2025-01-01", "value": "125"},
            {"realtime_start": "2025-03-07", "realtime_end": "9999-12-31", "date": "2025-02-01", "value": "."},
        ]
        r = md.VintageReihe.aus_fred(roh, "PAYEMS")
        self.assertEqual(r.stand_am("2025-02-20").tolist(), [143.0])
        self.assertEqual(r.aktuell().tolist(), [125.0])             # "." = kein Wert
        with tempfile.TemporaryDirectory() as d:
            r.speichern(Path(d) / "x.csv")
            r2 = md.VintageReihe.laden(Path(d) / "x.csv")
        pd.testing.assert_frame_equal(r.tabelle, r2.tabelle)


class TestZeitstempel(unittest.TestCase):            # 32
    tage = pd.bdate_range("2025-03-03", "2025-03-14")

    def test_vor_boersenschluss_gleicher_tag(self):
        ab = md.verfuegbar_ab(pd.DatetimeIndex([M("2025-03-07")]), self.tage, "08:30")
        self.assertEqual(ab[0], M("2025-03-07"))

    def test_nach_boersenschluss_naechster_tag(self):
        ab = md.verfuegbar_ab(pd.DatetimeIndex([M("2025-03-07")]), self.tage, "17:00")
        self.assertEqual(ab[0], M("2025-03-10"))                     # Freitag abend -> Montag

    def test_unbekannte_uhrzeit_vorsichtig(self):
        ab = md.verfuegbar_ab(pd.DatetimeIndex([M("2025-03-05")]), self.tage, None)
        self.assertEqual(ab[0], M("2025-03-06"))

    def test_wochenende(self):
        ab = md.verfuegbar_ab(pd.DatetimeIndex([M("2025-03-08")]), self.tage, "08:30")
        self.assertEqual(ab[0], M("2025-03-10"))

    def test_auf_handelstage_kein_wert_vorher(self):
        m = pd.Series([1.0, 2.0], index=[M("2025-03-05"), M("2025-03-11")])
        t = md.auf_handelstage(m, self.tage, "08:30")
        self.assertTrue(np.isnan(t[M("2025-03-04")]))
        self.assertEqual(t[M("2025-03-05")], 1.0)
        self.assertEqual(t[M("2025-03-10")], 1.0)
        self.assertEqual(t[M("2025-03-11")], 2.0)

    def test_lookahead_ehrlich_und_schummel(self):
        quellen = {"PAYEMS": demo_makro(start="2015-01-01", ende="2020-12-01")["PAYEMS"]}
        tage = pd.bdate_range("2016-01-01", "2021-01-29")

        def ehrlich(q):
            return ms.revisions_signal(q["PAYEMS"], tage, "08:30")

        def schummel(q):        # nimmt die HEUTIGEN Daten ab Monatsbeginn - der klassische Fehler
            return ms.monatsveraenderung(q["PAYEMS"].aktuell()).reindex(tage, method="ffill")

        self.assertEqual(md.pruefe_makro_lookahead(ehrlich, quellen, tage, stichproben=5), [])
        self.assertGreater(len(md.pruefe_makro_lookahead(schummel, quellen, tage, stichproben=5)), 0)

    def test_naiv_weicht_ab(self):
        r = demo_makro(start="2010-01-01", ende="2020-12-01")["PAYEMS"]
        vg = md.zeitreihen_vergleich(r, ms.monatsveraenderung, pd.bdate_range("2011-01-03", "2020-12-31"), "08:30")
        self.assertLess(vg["Korrelation naiv/ehrlich"], 0.9)
        self.assertGreater(vg["Mittlerer Veroeffentlichungsverzug (Tage)"], 25)


class TestRevisionen(unittest.TestCase):              # 34
    def test_neue_werte(self):
        nw = ms.neue_werte(kleine_reihe(), ms.monatsveraenderung)
        # Am 10.03. erscheint Feb: Veraenderung 200-110 = 90. Am 10.04. Mrz: 300-205 = 95,
        # gleichzeitig wird Feb von 90 auf 85 revidiert -> Revision der Vormonate -5.
        self.assertEqual(nw["erstwert"].tolist(), [90.0, 95.0])
        self.assertTrue(np.isnan(nw["revision_vormonate"].iloc[0]))
        self.assertEqual(nw["revision_vormonate"].iloc[1], -5.0)
        self.assertEqual(nw["veroeffentlicht"].iloc[1], M("2025-04-10"))

    def test_revisionstabelle(self):
        t = ms.revisionstabelle(kleine_reihe(), lambda s: s)
        jan = t.loc[M("2025-01-01")]
        self.assertEqual((jan["erste"], jan["zweite"], jan["dritte"], jan["heute"]), (100, 110, 120, 120))
        self.assertEqual(jan["revision"], 20)
        st = ms.revisions_statistik(t)
        self.assertEqual(st["Monate"], 3)


class TestInflation(unittest.TestCase):               # 33
    def test_raten(self):
        idx = pd.Series(100 * 1.01 ** np.arange(24), index=pd.date_range("2020-01-01", periods=24, freq="MS"))
        r = ms.raten(idx)
        self.assertAlmostEqual(r["mm"], 1.0, places=6)
        self.assertAlmostEqual(r["12M"], (1.01 ** 12 - 1) * 100, places=6)
        self.assertAlmostEqual(r["Beschleunigung"], 0.0, places=6)

    def test_fehlender_monat_wird_nicht_ueberbrueckt(self):
        idx = pd.Series(100 * 1.01 ** np.arange(24), index=pd.date_range("2020-01-01", periods=24, freq="MS"))
        r = ms.raten(idx.drop(idx.index[-4]))          # Monat vor 3 Monaten fehlt (z. B. Shutdown)
        self.assertTrue(np.isnan(r["3M"]))
        self.assertAlmostEqual(r["12M"], (1.01 ** 12 - 1) * 100, places=6)

    def test_nowcast_lernt_und_hilft(self):
        q = demo_makro(start="2005-01-01", ende="2020-12-01")
        nc = ms.energie_nowcast(q["Energie"], q["GASREGW"])
        self.assertAlmostEqual(nc["beta"].iloc[-1], 0.45, delta=0.1)     # wahres beta in makro_demo
        tr = ms.nowcast_treffsicherheit(nc, q["Energie"])
        self.assertLess(tr["fehler_nowcast"].abs().mean(), tr["fehler_naiv"].abs().mean())

    def test_nowcast_nur_mit_damaligen_daten(self):
        q = demo_makro(start="2005-01-01", ende="2015-12-01")
        voll = ms.energie_nowcast(q["Energie"], q["GASREGW"])
        t = voll.index[len(voll) // 2]
        teil = ms.energie_nowcast(q["Energie"].bis(t), q["GASREGW"].bis(t))
        self.assertAlmostEqual(voll.loc[t, "prognose"], teil.loc[t, "prognose"], places=10)

    def test_impuls_zwischen_null_und_eins(self):
        q = demo_makro(start="2010-01-01", ende="2015-12-01")
        imp = ms.inflations_impuls(q, pd.bdate_range("2011-01-03", "2015-12-31")).dropna()
        self.assertTrue(imp["breite"].between(0, 1).all())


class TestUeberraschung(unittest.TestCase):            # 31
    def tabelle(self, n=30):
        tage = pd.date_range("2020-01-10", periods=n, freq="30D")
        rng = np.random.default_rng(0)
        return pd.DataFrame({"veroeffentlicht": tage, "monat": pd.date_range("2019-12-01", periods=n, freq="MS"),
                             "erstwert": rng.normal(100, 50, n), "revision_vormonate": 0.0,
                             "naive_erwartung": 100.0})

    def test_konsens_hat_vorrang(self):
        t = self.tabelle()
        konsens = pd.DataFrame({"datum": [t["veroeffentlicht"].iloc[5]], "indikator": ["PAYEMS"],
                                "konsens": [999.0]})
        modell = pd.Series(50.0, index=t["monat"])
        u = ms.ueberraschungen(t, modell, konsens, "PAYEMS")
        self.assertEqual(u["quelle"].iloc[5], "konsens")
        self.assertEqual(u["erwartung"].iloc[5], 999.0)
        self.assertEqual(u["quelle"].iloc[6], "modell")

    def test_z_nur_aus_vergangenheit(self):
        t = self.tabelle()
        u = ms.ueberraschungen(t, min_historie=12)
        self.assertTrue(u["z"].iloc[:12].isna().all())
        t2 = t.copy()
        t2.loc[29, "erstwert"] = 1e6                  # spaeterer Ausreisser darf frueheres z nicht aendern
        u2 = ms.ueberraschungen(t2, min_historie=12)
        pd.testing.assert_series_equal(u["z"].iloc[:29], u2["z"].iloc[:29])

    def test_index_verblasst(self):
        t = pd.DataFrame({"veroeffentlicht": [M("2025-01-06")], "z": [2.0]})
        tage = pd.bdate_range("2025-01-01", "2025-03-31")
        s = ms.surprise_index([t], tage, ["08:30"], halbwertszeit_tage=30)
        self.assertTrue(np.isnan(s[M("2025-01-03")]))
        self.assertAlmostEqual(s[M("2025-01-06")], 2.0)
        self.assertAlmostEqual(s[M("2025-02-05")], 1.0)          # 30 Tage spaeter: halb so stark

    def test_konsens_datei(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "konsens.csv"
            p.write_text("datum;indikator;konsens\n2025-01-10;PAYEMS;165\n2025-01-15;CPIAUCSL;0,3\n",
                         encoding="utf-8")
            k = ms.lade_konsens(p)
        self.assertEqual(k["konsens"].tolist(), [165.0, 0.3])     # Komma oder Punkt geht beides
        self.assertEqual(len(ms.lade_konsens(Path("gibt_es_nicht.csv"))), 0)


class TestSprache(unittest.TestCase):                  # 35
    def test_falke_und_taube(self):
        f = zs.haltung("Inflation remains elevated. The Committee decided to raise the target range.")
        t = zs.haltung("Inflation has eased. The Committee decided to lower the target range.")
        self.assertGreater(f["haltung"], 0)
        self.assertLess(t["haltung"], 0)

    def test_laengere_formulierung_gewinnt(self):
        h = zs.haltung("Policy is now less restrictive.")
        self.assertEqual((h["falke"], h["taube"]), (0, 1))

    def test_vergleich(self):
        alt = "The Committee will be patient. Inflation remains elevated in recent months."
        neu = "Inflation remains elevated in recent months. The Committee decided to raise the target range."
        v_ = zs.vergleiche(alt, neu)
        self.assertEqual(v_["neue_saetze"], ["The Committee decided to raise the target range."])
        self.assertEqual(v_["entfernte_saetze"], ["The Committee will be patient."])
        self.assertGreater(v_["haltung_aenderung"], 0)

    def test_texte_laden_und_zeitpunkt(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "FED").mkdir()
            (Path(d) / "FED" / "2025-01-29.txt").write_text("The Committee will be patient.", encoding="utf-8")
            (Path(d) / "FED" / "2025-03-19.txt").write_text("Inflation remains elevated.", encoding="utf-8")
            (Path(d) / "FED" / "notizen.txt").write_text("ohne Datum - wird ignoriert", encoding="utf-8")
            texte = zs.lade_texte(d)
        self.assertEqual(len(texte), 2)
        a = zs.analyse(texte)
        tage = pd.bdate_range("2025-01-27", "2025-03-21")
        h = zs.haltung_taeglich(a, "FED", tage, "14:00")
        self.assertTrue(np.isnan(h[M("2025-01-28")]))          # vor dem Statement: nichts bekannt
        self.assertEqual(h[M("2025-01-29")], -1.0)              # 14:00 -> zaehlt zum Schlusskurs
        self.assertEqual(h[M("2025-03-19")], 1.0)


class TestFredAbruf(unittest.TestCase):               # Abruf ohne Internet (Antworten nachgebaut)
    def test_ohne_schluessel_klare_meldung(self):
        with mock.patch.dict(os.environ, {"FRED_API_KEY": ""}):
            with self.assertRaises(SystemExit) as e:
                md.api_schluessel()
        self.assertIn("setx FRED_API_KEY", str(e.exception))

    def test_seitenweise_laden_und_cache(self):
        zeilen = [{"realtime_start": "2025-02-07", "realtime_end": "9999-12-31",
                   "date": f"20{10 + i // 12}-{i % 12 + 1:02d}-01", "value": str(i)} for i in range(5)]
        seiten = [{"count": 5, "observations": zeilen[:3]}, {"count": 5, "observations": zeilen[3:]}]
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(md, "_abrufen", side_effect=seiten) as abruf:
            r = md.lade_vintages("TEST", cache=Path(d))
            self.assertEqual(len(r.aktuell()), 5)
            self.assertEqual(abruf.call_count, 2)
            self.assertEqual(abruf.call_args_list[1].kwargs["offset"], 3)
            r2 = md.lade_vintages("TEST", cache=Path(d))          # zweites Mal aus dem Cache
            self.assertEqual(abruf.call_count, 2)
            self.assertEqual(r2.aktuell().tolist(), r.aktuell().tolist())

    def _antwort(self, n, wert=1.0):
        zeilen = [{"realtime_start": "2025-02-07", "realtime_end": "9999-12-31",
                   "date": f"20{10 + i // 12}-{i % 12 + 1:02d}-01", "value": str(wert + i)} for i in range(n)]
        return {"count": n, "observations": zeilen}

    def _alt_machen(self, datei: Path, stunden: float):
        zeit = datei.stat().st_mtime - stunden * 3600
        os.utime(datei, (zeit, zeit))

    def test_alter_cache_wird_erneuert_wenn_eine_frist_gesetzt_ist(self):
        """Fund (mittel): Der Cache wurde nie von selbst erneuert. Die Makro-Regel stimmte abends mit einem
        beliebig alten Stand ab, und nichts hat es gemerkt."""
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(md, "_abrufen", side_effect=[self._antwort(5), self._antwort(6)]) as abruf:
            md.lade_vintages("TEST", cache=Path(d))
            datei = md.cache_datei("TEST", Path(d))
            self._alt_machen(datei, stunden=30)
            self.assertEqual(len(md.lade_vintages("TEST", cache=Path(d)).aktuell()), 5)     # ohne Frist: wie bisher
            self.assertEqual(abruf.call_count, 1)
            vorher = md.abruf_stand("TEST", Path(d))
            r = md.lade_vintages("TEST", cache=Path(d), max_alter_stunden=20)             # zu alt: neu holen
            self.assertEqual((abruf.call_count, len(r.aktuell())), (2, 6))
            self.assertGreater(md.abruf_stand("TEST", Path(d)), vorher)
            md.lade_vintages("TEST", cache=Path(d), max_alter_stunden=20)                 # jetzt frisch
            self.assertEqual(abruf.call_count, 2)
            self.assertEqual([p.name for p in Path(d).iterdir()], ["TEST_alfred.csv"])    # keine Reste

    def test_scheitert_das_erneuern_bleibt_der_alte_stand_und_sein_alter_sichtbar(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(md, "_abrufen") as abruf:
            abruf.side_effect = [self._antwort(5), RuntimeError("Keine Verbindung zu FRED: timed out")]
            md.lade_vintages("TEST", cache=Path(d))
            self._alt_machen(md.cache_datei("TEST", Path(d)), stunden=24 * 9)
            gescheitert = {}
            r = md.lade_vintages("TEST", cache=Path(d), max_alter_stunden=20, gescheitert=gescheitert)
            self.assertEqual(len(r.aktuell()), 5)                                         # alter Stand
            self.assertIn("Keine Verbindung", gescheitert["TEST"])
            alter = (pd.Timestamp.today() - md.abruf_stand("TEST", Path(d))).days
            self.assertIn(alter, (8, 9))                                                  # nicht still "frisch"
            self.assertIsNone(md.abruf_stand("GIBT_ES_NICHT", Path(d)))
            self.assertIsNone(md.aeltester_abruf(["TEST", "GIBT_ES_NICHT"], Path(d)))
            self.assertEqual(md.aeltester_abruf(["TEST"], Path(d)), md.abruf_stand("TEST", Path(d)))

    def test_leere_oder_kuerzere_antwort_ueberschreibt_den_cache_nicht(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(md, "_abrufen") as abruf:
            abruf.side_effect = [self._antwort(6), {"count": 0, "observations": []}, self._antwort(3)]
            md.lade_vintages("TEST", cache=Path(d))
            datei = md.cache_datei("TEST", Path(d))
            for grund in ("keine Werte", "weniger als beim letzten Mal"):
                self._alt_machen(datei, stunden=30)
                gescheitert = {}
                r = md.lade_vintages("TEST", cache=Path(d), max_alter_stunden=20, gescheitert=gescheitert)
                self.assertEqual(len(r.aktuell()), 6)
                self.assertIn(grund, gescheitert["TEST"])
                self.assertEqual(len(md.VintageReihe.laden(datei, "TEST").aktuell()), 6)

    def test_termine_fuer_risiko(self):
        from risiko import lade_termine
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "termine_makro.csv"
            md.termine_csv_schreiben({"US-Inflation CPI": pd.DatetimeIndex(["2025-01-15", "2026-02-11"])},
                                     p, ab="2026-01-01")
            t = lade_termine(p)
        self.assertEqual(len(t), 1)
        self.assertEqual(str(t[0][0]), "2026-02-11")


class TestStrategie(unittest.TestCase):               # Anbindung an validierung.py
    def test_kein_lookahead_und_echter_vorteil_wird_erkannt(self):
        tage = pd.bdate_range("2010-01-01", periods=2500)
        rng = np.random.default_rng(1)
        merkmale = pd.DataFrame({"fed_haltung": np.repeat(rng.choice([-1.0, 1.0], 50), 50)}, index=tage)
        # Gold steigt, wenn die Fed taubenhaft ist (haltung -1), sonst faellt es leicht. Gepflanzter Vorteil.
        drift = np.where(merkmale["fed_haltung"].shift(1).fillna(0) < 0, 0.0012, -0.0006)
        close = 100 * np.exp(np.cumsum(drift + rng.normal(0, 0.008, len(tage))))
        kurse = {"GLD": pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close}, index=tage)}
        s = mst.baue_gold_strategie(merkmale)
        self.assertEqual(v.pruefe_lookahead(s, kurse, {"signal": "fed"}), [])
        r = v.simuliere(kurse, s(kurse, {"signal": "fed"}), v.KEINE_KOSTEN, ausfuehrung="close").renditen
        halten = v.simuliere(kurse, v.halten_strategie(kurse), v.KEINE_KOSTEN, ausfuehrung="close").renditen
        self.assertGreater(v.sharpe(r.iloc[300:]), v.sharpe(halten.iloc[300:]) + 0.5)

    def test_merkmale_aus_demo(self):
        q = demo_makro(start="2008-01-01", ende="2014-12-01")
        tage = pd.bdate_range("2009-01-02", "2014-12-31")
        m = mst.baue_merkmale(q, tage, mit_nowcast=False)
        for spalte in ["wachstum_surprise", "arbeitsmarkt_revision", "inflation_impuls", "inflation_surprise"]:
            self.assertIn(spalte, m.columns)
            self.assertGreater(m[spalte].notna().mean(), 0.5)


if __name__ == "__main__":
    unittest.main()
