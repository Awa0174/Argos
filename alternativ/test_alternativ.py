"""
Tests fuer die alternativen Daten (Kategorie H). Kein Internet, kein Schluessel noetig.
Start (im Ordner trading_ki):  python -m unittest alternativ.test_alternativ -v

Die echten Abrufe (EIA, Open-Meteo, PortWatch, FRED) werden hier mit nachgebauten Antworten
im Format der jeweiligen Schnittstelle getestet. Ob die Server heute genau so antworten,
zeigt erst ein echter Lauf: python -m alternativ.starten
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import validierung as v
from alternativ import basis as b
from alternativ import energie, fracht, schifffahrt, starten, suchinteresse, wetter

T = pd.Timestamp
HANDELSTAGE = pd.bdate_range("2005-01-03", "2026-11-13")


def zufallskurs(index, seed=0, r=None):
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0002, 0.012, len(index)) if r is None else r
    close = 50 * np.exp(np.cumsum(r))
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close}, index=index)


# ===========================================================================
class TestVerfuegbarkeit(unittest.TestCase):
    def test_oel_wochenbericht_mittwoch(self):
        self.assertEqual(b.wochenbericht_termine(["2024-03-08"], 5)[0], T("2024-03-13"))

    def test_feiertag_verschiebt_um_einen_tag(self):
        # Montag 15.01.2024 ist Martin Luther King Day -> Bericht am Donnerstag
        self.assertEqual(b.wochenbericht_termine(["2024-01-12"], 5)[0], T("2024-01-18"))
        # Erdgas: Woche bis 12.01. -> regulaer Donnerstag 18.01., mit Feiertag Freitag 19.01.
        self.assertEqual(b.wochenbericht_termine(["2024-01-12"], 6)[0], T("2024-01-19"))

    def test_uhrzeit_entscheidet_ueber_denselben_tag(self):
        tage = pd.bdate_range("2024-03-11", "2024-03-15")
        self.assertEqual(b.handelstag_ab(["2024-03-13"], tage, "10:30")[0], T("2024-03-13"))
        self.assertEqual(b.handelstag_ab(["2024-03-13"], tage, None)[0], T("2024-03-14"))
        self.assertEqual(b.handelstag_ab(["2024-03-13"], tage, "17:00")[0], T("2024-03-14"))
        self.assertTrue(pd.isna(b.handelstag_ab(["2024-03-15"], tage, None)[0]))   # danach kein Handelstag

    def test_verfuegbarkeits_tabelle(self):
        werte = pd.Series([1.0, 2.0], index=pd.to_datetime(["2024-03-01", "2024-03-08"]))
        tab = b.verfuegbarkeits_tabelle(werte.to_frame("x"), b.wochenbericht_termine(werte.index, 5),
                                        HANDELSTAGE, "10:30")
        self.assertEqual(list(tab.index), [T("2024-03-06"), T("2024-03-13")])
        self.assertEqual(list(tab["periode"]), list(werte.index))


class TestNormwerte(unittest.TestCase):
    def test_saison_norm_trifft_reines_saisonmuster(self):
        p = pd.date_range("2000-01-07", "2012-12-28", freq="W-FRI")
        werte = pd.Series(np.sin(2 * np.pi * p.dayofyear / 365.25) * 10, index=p)
        norm = b.saison_norm(p, werte, jahre=5)
        ok = norm.notna()
        self.assertTrue(ok.iloc[-100:].all())
        self.assertLess((norm[ok] - werte[ok]).abs().max(), 1.6)
        self.assertTrue(norm.iloc[:150].isna().all())                       # erste Jahre: keine Norm

    def test_saison_norm_schaut_nicht_in_die_zukunft(self):
        p = pd.date_range("2000-01-07", "2010-12-31", freq="W-FRI")
        werte = pd.Series(np.random.default_rng(1).normal(size=len(p)), index=p)
        vorher = b.saison_norm(p, werte)
        geaendert = werte.copy()
        geaendert.iloc[300:] += 1000
        nachher = b.saison_norm(p, geaendert)
        pd.testing.assert_series_equal(vorher.iloc[:300], nachher.iloc[:300])
        # Werte bis ca. 355 Tage nach der Aenderung sehen sie auch noch nicht
        pd.testing.assert_series_equal(vorher.iloc[300:350], nachher.iloc[300:350])

    def test_klimanorm_kausal(self):
        tage = pd.date_range("1990-01-01", "2005-12-31", freq="D")
        s = pd.Series(np.random.default_rng(2).normal(size=len(tage)), index=tage)
        n1 = b.tages_klimanorm(s)
        s2 = s.copy()
        s2.loc["2003-01-01":] += 50
        n2 = b.tages_klimanorm(s2)
        pd.testing.assert_series_equal(n1.loc[:"2003-12-20"], n2.loc[:"2003-12-20"])
        self.assertFalse(np.allclose(n1.loc["2004-06-01":].values, n2.loc["2004-06-01":].values))

    def test_z_bisher_nutzt_den_heutigen_wert_nicht_fuer_die_norm(self):
        s = pd.Series([0.0, 1.0] * 50 + [100.0])
        self.assertGreater(b.z_bisher(s, min_n=10).iloc[-1], 4.9)

    def test_auf_kurstage_und_veraltung(self):
        tage = pd.bdate_range("2024-01-01", "2024-03-29")
        signal = pd.Series([1.0, 2.0], index=[T("2024-01-03"), T("2024-01-10")])
        s = b.auf_kurstage(signal, tage, max_alter_tage=20)
        self.assertTrue(np.isnan(s.loc["2024-01-02"]))
        self.assertEqual(s.loc["2024-01-09"], 1.0)
        self.assertEqual(s.loc["2024-01-25"], 2.0)
        self.assertTrue(np.isnan(s.loc["2024-02-15"]))                     # Quelle verstummt


# ===========================================================================
def alle_strategien_mit_daten():
    """(Name, Strategie, Standard-Parameter, daten) fuer den ganzen Katalog auf Demo-Daten."""
    kurse, quellen, _, _ = starten.lade(demo=True, neu_laden=False)
    out = []
    for name, (s, _, std) in starten.gesamt_katalog(quellen).items():
        out.append((name, s, std, starten.daten_fuer(s, kurse, quellen)))
    return out


class TestKeinBlickInDieZukunft(unittest.TestCase):
    def test_alle_signale_bestehen(self):
        for name, s, std, daten in alle_strategien_mit_daten():
            with self.subTest(name):
                self.assertIsNotNone(daten)
                self.assertEqual(v.pruefe_lookahead(s, daten, std, stichproben=6), [])

    def test_rechenfehler_wird_erwischt(self):
        """Ein Score, der mit dem Mittelwert der GANZEN Historie normiert (typischer Fehler),
        muss von pruefe_lookahead gefunden werden."""
        tab = energie.als_quellen(energie.demo_roh(), HANDELSTAGE)[energie.QUELLE_OEL]

        def schummel_score(t, params):
            g = energie.oel_gesamt(t)
            return -(g - g.mean()) / g.std()
        s = b.long_flat_strategie("USO", energie.QUELLE_OEL, schummel_score)
        daten = {"USO": zufallskurs(HANDELSTAGE), energie.QUELLE_OEL: tab}
        self.assertTrue(v.pruefe_lookahead(s, daten, {"schwelle": 0.0}))

    def test_datierungsfehler_wird_erwischt(self):
        """Dieselben Oeldaten, aber nach PERIODE statt nach Veroeffentlichung einsortiert:
        Der Freitag-Wert waere schon am Freitag bekannt - 5 Tage zu frueh.
        pruefe_lookahead sieht das NICHT (der Fehler steckt in den Daten), pruefe_verzug schon."""
        echt = energie.als_quellen(energie.demo_roh(), HANDELSTAGE)[energie.QUELLE_OEL]
        falsch = echt.copy()
        falsch.index = pd.DatetimeIndex(falsch["periode"])
        self.assertEqual(b.pruefe_verzug(echt.loc["2006":], energie.OEL_TAGE_NACH_PERIODE), [])
        self.assertTrue(b.pruefe_verzug(falsch, energie.OEL_TAGE_NACH_PERIODE))

    def test_alle_quellen_richtig_datiert(self):
        _, quellen, _, _ = starten.lade(demo=True, neu_laden=False)
        for q, tab in quellen.items():
            if not q.startswith("_"):
                with self.subTest(q):
                    self.assertEqual(starten.verzug_pruefen(q, tab), [])


class TestEingebauterEffektWirdGefunden(unittest.TestCase):
    def test_knappheit_mit_echtem_effekt(self):
        """Kuenstliches USO, das an Knappheits-Tagen (sobald bekannt!) etwas besser laeuft.
        Die Validierung muss das als 'besser als Zufall' erkennen."""
        tab = energie.als_quellen(energie.demo_roh(), HANDELSTAGE)[energie.QUELLE_OEL]
        signal = b.auf_kurstage(energie.score_oel_knappheit(tab, {}), HANDELSTAGE, 21)
        knapp = (signal > 0).shift(1, fill_value=False).values           # wirkt ab dem naechsten Tag
        rng = np.random.default_rng(3)
        r = rng.normal(0, 0.012, len(HANDELSTAGE)) + np.where(knapp, 0.0015, -0.0005)
        daten = {"USO": zufallskurs(HANDELSTAGE, r=r), energie.QUELLE_OEL: tab}
        s = energie.katalog()["76b Oel-Knappheit (USO)"][0]
        g = s(daten, {"schwelle": 0.0})
        self.assertLess(v.zufallstest(daten, g, v.KostenModell(), durchlaeufe=100).p_wert, 0.05)


# ===========================================================================
class FalscheAntwort:
    def __init__(self, daten):
        self.daten = json.dumps(daten).encode()

    def read(self):
        return self.daten

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class TestAbrufe(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = mock.patch.object(b, "CACHE_ORDNER", Path(self.tmp.name))
        self.cache.start()

    def tearDown(self):
        self.cache.stop()
        self.tmp.cleanup()

    def test_schluessel_fehlt(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(SystemExit) as e:
                b.api_schluessel("EIA_API_KEY")
        self.assertIn("EIA_API_KEY", str(e.exception))

    def test_schluessel_steht_nie_in_der_fehlermeldung(self):
        import urllib.error
        fehler = urllib.error.HTTPError("u", 403, "verboten", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=fehler):
            with self.assertRaises(SystemExit) as e:
                b.http_json("https://x.example/a", {"api_key": "GEHEIM123"}, geheim="GEHEIM123")
        self.assertNotIn("GEHEIM123", str(e.exception))

    def test_eia_lesen_und_seitenweise_laden(self):
        def seite(n, start):
            tage = pd.date_range(start, periods=n, freq="W-FRI")
            return {"response": {"total": "6000", "data": [
                {"period": d.strftime("%Y-%m-%d"), "series": "WCESTUS1", "value": str(400000 + i), "units": "MBBL"}
                for i, d in enumerate(tage)]}}
        antworten = [FalscheAntwort(seite(5000, "1982-08-20")), FalscheAntwort(seite(10, "2080-01-05"))]
        with mock.patch.dict(os.environ, {"EIA_API_KEY": "k"}), \
                mock.patch("urllib.request.urlopen", side_effect=antworten) as aufruf:
            s = energie.lade_eia("PET.WCESTUS1.W", neu_laden=True)
        self.assertEqual(len(s), 5010)
        self.assertEqual(aufruf.call_count, 2)
        self.assertIn("offset=5000", aufruf.call_args_list[1][0][0].full_url)
        self.assertEqual(s.iloc[0], 400000.0)
        # zweiter Aufruf kommt aus dem Zwischenspeicher
        with mock.patch("urllib.request.urlopen", side_effect=AssertionError("kein Netz erwartet")):
            self.assertEqual(len(energie.lade_eia("PET.WCESTUS1.W")), 5010)

    def test_open_meteo_lesen(self):
        antwort = {"daily": {"time": ["2024-01-01", "2024-01-02"], "temperature_2m_max": [10.0, None],
                             "temperature_2m_min": [0.0, -5.0], "precipitation_sum": [1.2, 0.0]}}
        df = wetter.antwort_lesen(antwort)
        self.assertEqual(df.loc["2024-01-01", "tmax"], 10.0)
        g = wetter.gradtage(df["tmax"], df["tmin"])
        self.assertAlmostEqual(g.loc["2024-01-01", "hdd"], 13.3)
        self.assertEqual(g.loc["2024-01-01", "cdd"], 0.0)

    def test_wetter_laedt_beim_zweiten_mal_nur_nach(self):
        def antwort(von, bis):
            tage = pd.date_range(von, bis, freq="D")
            return FalscheAntwort({"daily": {"time": [t.strftime("%Y-%m-%d") for t in tage],
                                             "temperature_2m_max": [10.0] * len(tage),
                                             "temperature_2m_min": [0.0] * len(tage),
                                             "precipitation_sum": [0.0] * len(tage)}})
        heute = pd.Timestamp.today().normalize()
        with mock.patch("urllib.request.urlopen", side_effect=[antwort("2020-01-01", heute - pd.Timedelta(days=40))]):
            erst = wetter.lade_ort("Test", 1, 2, "2020-01-01")
        with mock.patch("urllib.request.urlopen",
                        side_effect=[antwort(erst.index[-1] - pd.Timedelta(days=14), heute - pd.Timedelta(days=2))]) as a:
            zweit = wetter.lade_ort("Test", 1, 2, "2020-01-01")
        self.assertIn("start_date=" + (erst.index[-1] - pd.Timedelta(days=14)).strftime("%Y-%m-%d"),
                      a.call_args[0][0].full_url)
        self.assertEqual(zweit.index[-1], heute - pd.Timedelta(days=2))
        self.assertTrue(zweit.index.is_unique)
        self.assertEqual(zweit.index[0], T("2020-01-01"))

    def test_portwatch_seitenweise(self):
        def seite(tage, mehr):
            return {"features": [{"attributes": {"date": int(T(d).timestamp() * 1000), "portname": "Suez Canal",
                                                 "n_total": 50, "n_tanker": 10, "n_container": 15,
                                                 "n_dry_bulk": 12, "capacity": 3e6}} for d in tage],
                    "exceededTransferLimit": mehr}
        antworten = [FalscheAntwort(seite(["2024-01-01", "2024-01-02"], True)),
                     FalscheAntwort(seite(["2024-01-03"], False))]
        with mock.patch("urllib.request.urlopen", side_effect=antworten):
            roh = schifffahrt.lade_engpaesse(neu_laden=True)
        self.assertEqual(len(roh), 3)
        self.assertEqual(roh["date"].iloc[-1], T("2024-01-03"))
        cache = schifffahrt.lade_engpaesse()
        self.assertEqual(list(cache["date"]), list(roh["date"]))

    def test_cass_ohne_datenstaende_wird_vorsichtig_datiert(self):
        import makro_daten as md
        monate = pd.date_range("2020-01-01", periods=24, freq="MS")
        reihe = md.ohne_revisionen(pd.Series(np.arange(24.0), index=monate),
                                   pd.Series([T("2026-11-01")] * 24), "CASS")
        erst = fracht.erstwerte_aus_vintages(reihe)
        self.assertEqual(erst.loc["2020-01-01", "veroeffentlicht"], T("2020-02-20"))


# ===========================================================================
class TestSuchinteresse(unittest.TestCase):
    def schreibe(self, text):
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, encoding="utf-8")
        f.write(text)
        f.close()
        self.addCleanup(os.unlink, f.name)
        return f.name

    def test_google_export_lesen(self):
        pfad = self.schreibe("Kategorie: Alle Kategorien\n\nWoche,nike schuhe: (Deutschland)\n"
                             "2024-01-07,45\n2024-01-14,<1\n2024-01-21,100\n")
        s = suchinteresse.lese_trends_csv(pfad)
        self.assertEqual(list(s.values), [45.0, 0.5, 100.0])
        self.assertEqual(suchinteresse.takt(s), "woche")
        self.assertEqual(suchinteresse.veroeffentlicht(s)[0], T("2024-01-15"))   # Montag nach der Woche

    def test_monatsdaten(self):
        pfad = self.schreibe("Month,gold: (Worldwide)\n2004-01,20\n2004-02,22\n2004-03,25\n")
        s = suchinteresse.lese_trends_csv(pfad)
        self.assertEqual(suchinteresse.takt(s), "monat")
        self.assertEqual(suchinteresse.veroeffentlicht(s)[0], T("2004-02-03"))

    def test_massstab_kuerzt_sich_heraus(self):
        s = suchinteresse.demo_reihe()
        tab = suchinteresse.als_quelle(s, HANDELSTAGE)
        tab2 = tab.copy()
        tab2["suche"] = tab2["suche"] * 0.37               # anderer Download, anderer Hoechstwert
        a = suchinteresse.vorjahres_veraenderung(tab).dropna()
        c = suchinteresse.vorjahres_veraenderung(tab2).dropna()
        self.assertGreater(np.corrcoef(a, c)[0, 1], 0.95)

    def test_rauschen(self):
        s = suchinteresse.demo_reihe()
        gleich = suchinteresse.rausch_vergleich(s, s)
        self.assertAlmostEqual(gleich["Signal-Korrelation (Vorjahresvergleich)"], 1.0)
        laut = (s + np.random.default_rng(0).normal(0, 25, len(s))).clip(0, 100)
        self.assertLess(suchinteresse.rausch_vergleich(s, laut)["Signal-Korrelation (Vorjahresvergleich)"], 0.9)

    def test_dateiname_ergibt_ticker(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "NKE_nike_schuhe.csv").write_text("x")
            Path(d, "ohneticker.csv").write_text("x")
            self.assertEqual({t for t, _ in suchinteresse.dateien(Path(d)).values()}, {"NKE"})


# ===========================================================================
class TestEreignisse(unittest.TestCase):
    def setUp(self):
        self.tage = pd.bdate_range("2010-01-04", "2024-12-31")
        rng = np.random.default_rng(5)
        self.markt = zufallskurs(self.tage, r=rng.normal(0.0003, 0.01, len(self.tage)))["Close"]
        self.rm = np.log(self.markt).diff().fillna(0).values
        self.ereignisse = self.tage[np.arange(400, len(self.tage) - 50, 120)]

    def aktie(self, sprung):
        rng = np.random.default_rng(6)
        r = 1.1 * self.rm + rng.normal(0, 0.012, len(self.tage))
        for e in self.ereignisse:
            r[self.tage.get_loc(e) + 1] += sprung        # Reaktion am Tag NACH Bekanntwerden
        return pd.Series(50 * np.exp(np.cumsum(r)), index=self.tage)

    def test_echte_reaktion_wird_gefunden(self):
        e = b.ereignis_studie(self.aktie(0.05), self.markt, self.ereignisse)
        self.assertGreater(e["anzahl"], 20)
        self.assertLess(e["p"], 0.01)
        self.assertAlmostEqual(e["mittel_CAR"], 0.05, delta=0.03)
        self.assertAlmostEqual(e["je_ereignis"]["beta"].mean(), 1.1, delta=0.15)

    def test_keine_reaktion_kein_fehlalarm(self):
        e = b.ereignis_studie(self.aktie(0.0), self.markt, self.ereignisse)
        self.assertGreater(e["p"], 0.01)

    def test_ereignis_csv(self):
        f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
        f.write("datum;bekannt_ab;beschreibung\n2021-02-15;2021-02-16;Texas Stromausfall\n2023-05-01;;x\n")
        f.close()
        self.addCleanup(os.unlink, f.name)
        t = b.lese_ereignisse(f.name)
        self.assertEqual(list(t["bekannt_ab"]), [T("2021-02-16"), T("2023-05-01")])

    def test_meerengen_stoerung_einmal_erkannt(self):
        st = schifffahrt.stoerungen(schifffahrt.demo_roh())
        self.assertEqual(len(st), 1)
        self.assertEqual(st["meerenge"].iloc[0], "Demo-Kanal")
        self.assertTrue(T("2023-12-15") <= st["datum"].iloc[0] <= T("2023-12-31"))
        self.assertEqual((st["bekannt_ab"] - st["datum"]).iloc[0].days, schifffahrt.VERZUG_TAGE)


class TestGesamtlauf(unittest.TestCase):
    def test_demo_laeuft_durch(self):
        # Alles in einem Ordner auf Zeit: Bis zum 22.11.2026 ueberschrieb dieser Test den echten
        # alternativ/alternativ_bericht.txt mit dem Demo-Bericht, und eigene Listen in alternativ/ereignisse und
        # alternativ/trends flossen in die Demo ein (mit einem Abruf bei Yahoo). Fund der Gegenpruefung
        with tempfile.TemporaryDirectory() as ordner, mock.patch.object(starten.b, "ORDNER", Path(ordner)), \
                mock.patch.object(starten, "EREIGNIS_ORDNER", Path(ordner) / "ereignisse"), \
                mock.patch.object(suchinteresse, "TRENDS_ORDNER", Path(ordner) / "trends"), \
                mock.patch("builtins.print"):
            text = "\n".join(starten.main(["--demo", "--schnell"]))
            self.assertTrue((Path(ordner) / "alternativ_bericht.txt").exists())
        self.assertIn("Gesamturteil", text)
        self.assertNotIn("DURCHGEFALLEN", text)
        self.assertIn("76b Oel-Knappheit (USO)", text)


if __name__ == "__main__":
    unittest.main()
