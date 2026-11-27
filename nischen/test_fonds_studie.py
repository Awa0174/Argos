"""Tests fuer nischen/fonds_studie.py. Nur kuenstliche Daten, ohne Netz, nichts im Projektordner."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from nischen import fonds_studie as fs

TAGE = pd.bdate_range("2009-01-01", "2012-12-31")
SIGNAL = TAGE[400]


def _fonds(sprung_an=(400,), sprung=-0.10, stueck=40_000.0, kurs=10.0, tage=TAGE):
    """Fondswert fest, Abschlag wechselt zwischen -7,6 % und -8,4 %; an den Sprungtagen ist der Kurs einmalig viel tiefer."""
    d = -0.08 + 0.004 * np.where(np.arange(len(tage)) % 2 == 0, 1.0, -1.0)   # nie von selbst ein Signal
    for i in sprung_an:
        d[i] += sprung
    nav = pd.Series(kurs / 0.92, index=tage)
    schluss = nav.to_numpy() * (1.0 + d)
    return pd.DataFrame({"Close": schluss, "Adj Close": schluss * 1.5, "Volume": stueck}, index=tage), nav


class TestSignal(unittest.TestCase):
    def test_abschlag_und_datenfehler(self):
        kurs, nav = _fonds()
        nav.iloc[5] = 1.0                                             # Aufschlag von mehreren hundert Prozent
        nav.iloc[6] = 0.0
        d = fs.abschlag(kurs, nav.drop(nav.index[7]))
        self.assertAlmostEqual(d.iloc[0], kurs["Close"].iloc[0] / nav.iloc[0] - 1.0)
        self.assertTrue(all(t not in d.index for t in TAGE[5:8]))
        self.assertLessEqual(d.abs().max(), fs.FEHLER_AB)

    def test_z_kennt_nur_die_tage_davor(self):
        kurs, nav = _fonds()
        d = fs.abschlag(kurs, nav)
        z = fs.z_werte(d)
        self.assertEqual(z.index[0], TAGE[fs.TAGE_MINDESTENS])        # davor zu wenige Tage
        davor = d.iloc[400 - 252:400]
        self.assertAlmostEqual(z.loc[SIGNAL], (d.loc[SIGNAL] - davor.mean()) / davor.std())
        spaeter = d.copy()
        spaeter.iloc[401:] += 0.2                                     # die Zukunft aendern
        self.assertAlmostEqual(fs.z_werte(spaeter).loc[SIGNAL], z.loc[SIGNAL])
        self.assertLess(z.loc[SIGNAL], fs.Z_GRENZE)


class TestPositionen(unittest.TestCase):
    def test_kauf_am_folgetag_und_verkauf_nach_63_kurstagen(self):
        kurs, nav = _fonds()
        gut, z = fs.fonds_positionen("ABC", kurs, nav)
        self.assertEqual((len(gut), z["signale"]), (1, 1))
        p = gut[0]
        self.assertEqual(p["tag"], SIGNAL)
        self.assertEqual(p["kurse"].index[0], TAGE[401])
        self.assertEqual((len(p["kurse"]), p["kurse"].index[-1]), (64, TAGE[401 + 63]))
        self.assertAlmostEqual(p["kurse"].iloc[0], kurs["Adj Close"].iloc[401])   # Ertrag mit Ausschuettungen
        self.assertAlmostEqual(p["abschlag_signal"], kurs["Close"].iloc[400] / nav.iloc[400] - 1.0)
        self.assertFalse(p["abschlag"])

    def test_sperre_bis_zum_verkaufstag(self):
        kurs, nav = _fonds(sprung_an=(400, 430, 464, 465))
        gut, z = fs.fonds_positionen("ABC", kurs, nav)
        self.assertEqual([p["tag"] for p in gut], [TAGE[400], TAGE[465]])       # Verkaufstag selbst ist noch gesperrt
        self.assertEqual(z["weg"]["Sperre"], 2)

    def test_gruende_fuer_den_wegfall(self):
        klein = fs.fonds_positionen("A", *_fonds(stueck=9_000.0))[1]            # rund 83.000 USD am Tag
        self.assertEqual(klein["weg"]["Umsatz zu klein"], 1)
        billig = fs.fonds_positionen("A", *_fonds(kurs=2.0, stueck=400_000.0))[1]
        self.assertEqual(billig["weg"]["Kurs unter 2 USD"], 1)
        kurs, nav = _fonds()
        luecke = kurs.drop(kurs.index[401:410])                                 # naechster Kurs erst 13 Tage spaeter
        self.assertEqual(fs.fonds_positionen("A", luecke, nav)[1]["weg"]["Kauf zu spät"], 1)
        ende = fs.fonds_positionen("A", kurs.iloc[:401], nav)[1]
        self.assertEqual(ende["weg"]["keine Kurse danach"], 1)

    def test_nur_signaltage_im_festgelegten_zeitraum(self):
        frueh = pd.bdate_range("2004-01-01", "2006-12-29")
        self.assertEqual(fs.fonds_positionen("A", *_fonds(tage=frueh))[1]["signale"], 0)
        spaet = pd.bdate_range("2021-01-01", "2022-12-30")
        gut, z = fs.fonds_positionen("A", *_fonds(sprung_an=(400, 470), tage=spaet))
        self.assertEqual((z["signale"], [p["tag"] for p in gut]), (1, [spaet[400]]))   # 470 liegt nach dem 30.9.2022
        self.assertLessEqual(gut[0]["kurse"].index[-1], pd.Timestamp("2022-12-31"))

    def test_kursende_vor_63_tagen_verkauft_zum_letzten_kurs(self):
        kurs, nav = _fonds()
        gut, _ = fs.fonds_positionen("A", kurs.iloc[:421], nav)
        self.assertEqual((len(gut[0]["kurse"]), gut[0]["kurse"].index[-1]), (20, TAGE[420]))


class TestRechnung(unittest.TestCase):
    def _daten(self):
        tage = pd.bdate_range("2006-12-01", "2022-12-30")
        a = pd.DataFrame({"Close": 10.0, "Adj Close": np.linspace(10, 30, len(tage)), "Volume": 1e5}, index=tage)
        b = a.assign(**{"Adj Close": 10.0})
        return {"A": {"kurs": a, "nav": a["Close"]}, "B": {"kurs": b, "nav": b["Close"]},
                "C": {"kurs": b.iloc[:300], "nav": b["Close"].iloc[:0]}}

    def test_vergleich_ist_das_mittel_aller_fonds_mit_kurs(self):
        daten = self._daten()
        v, n = fs.vergleich_monate(daten)
        self.assertEqual((len(v), str(v.index[0]), str(v.index[-1])), (192, "2007-01", "2022-12"))
        ende = daten["A"]["kurs"]["Adj Close"]
        erwartet = (ende[:"2007-01"].iloc[-1] / ende[:"2006-12"].iloc[-1] - 1.0) / 3.0        # B und C: 0 %
        self.assertAlmostEqual(v.iloc[0], erwartet)
        self.assertEqual((n.iloc[0], n.iloc[-1]), (3, 2))                                    # C endet 2008

    def test_regel_ist_mittel_der_gehaltenen_mit_kosten_und_null_ohne_position(self):
        tage = pd.bdate_range("2010-03-01", "2010-04-30")
        p = {"kurse": pd.Series(10.0, index=tage), "abschlag": False}
        q = {"kurse": pd.Series(np.linspace(10, 12, len(tage)), index=tage), "abschlag": False}
        regel, anzahl = fs.regel_monate([p, q], fs.KOSTEN_JE_SEITE)
        self.assertEqual((anzahl["2010-03"], anzahl["2010-05"], regel["2010-05"]), (2, 0, 0.0))
        maerz_q = q["kurse"][:"2010-03"].iloc[-1] / 10.0 * (1 - 0.003) - 1.0
        self.assertAlmostEqual(regel["2010-03"], (-0.003 + maerz_q) / 2.0)

    def test_abbruchgruende(self):
        gut = {"fonds": 146, "fehler": 7, "erster_fehler": ""}
        monate = pd.Series(30, index=pd.period_range(fs.FENSTER_VON, fs.FENSTER_BIS, freq="M"))
        fs.pruefen(gut, monate, [1] * 300)
        with self.assertRaises(fs.StudienAbbruch):
            fs.pruefen(dict(gut, fehler=8, erster_fehler="x"), monate, [1] * 300)
        with self.assertRaises(fs.StudienAbbruch):
            fs.pruefen(gut, monate.replace(30, 29), [1] * 300)
        with self.assertRaises(fs.StudienAbbruch):
            fs.pruefen(gut, monate, [1] * 299)


class TestDaten(unittest.TestCase):
    def test_ablage_und_holdout(self):
        anfragen = []

        def laden(symbol, von, bis):
            anfragen.append((symbol, von, bis))
            if symbol == "LEER":
                return pd.DataFrame(columns=fs.SPALTEN)
            return pd.DataFrame({"Close": 1.0, "Adj Close": 1.0, "Volume": 2.0}, index=pd.bdate_range("2022-12-01", "2022-12-30"))
        with tempfile.TemporaryDirectory() as ordner:
            erste = fs.reihe(laden, "ABC", Path(ordner))
            zweite = fs.reihe(laden, "ABC", Path(ordner))
            self.assertEqual(len(anfragen), 1)
            self.assertTrue(erste.index.equals(zweite.index))
            fs.reihe(laden, "LEER", Path(ordner))
            fs.reihe(laden, "LEER", Path(ordner))
            self.assertEqual(len(anfragen), 3)                        # leere Antworten werden neu versucht
        self.assertTrue(all(a[2] <= dt.date(2022, 12, 31) for a in anfragen))
        with self.assertRaises(ValueError):
            fs.yahoo_laden("ABC", fs.VON, dt.date(2023, 1, 1))


    def test_leere_antwort_fuer_bekannten_fonds_ist_ein_fehler(self):
        bekannt = fs.bekannt_aus_datencheck(Path(fs.__file__).parent / "ergebnisse" / "fonds_datencheck.md")
        self.assertEqual(sum(k for k, _ in bekannt.values()), 132)
        self.assertEqual(sum(n for _, n in bekannt.values()), 121)
        leer = lambda s, v, b: pd.DataFrame(columns=fs.SPALTEN)       # noqa: E731
        _, ohne = fs.alle_laden(leer, melden=lambda t: None)
        self.assertEqual(ohne["fehler"], 0)                           # unbekannte Kuerzel sind kein Fehler
        _, mit = fs.alle_laden(leer, melden=lambda t: None, bekannt=bekannt)
        self.assertEqual(mit["fehler"], 132)
        self.assertIn("Datencheck", mit["erster_fehler"])


class TestAblauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)
        self.alt = {n: getattr(fs, n) for n in ("LAUFZETTEL", "LAUFZETTEL_DEMO", "ARCHIV")}
        fs.LAUFZETTEL = self.ordner / "laufzettel_studien.jsonl"
        fs.LAUFZETTEL_DEMO = self.ordner / "laufzettel_studien_demo.jsonl"
        fs.ARCHIV = self.ordner / "kurse_archiv"

    def tearDown(self):
        for n, w in self.alt.items():
            setattr(fs, n, w)
        self.tmp.cleanup()

    def _aus(self):
        return ["--ausgabe", str(self.ordner / "aus")]

    def test_demo_fasst_den_echten_zettel_nicht_an(self):
        self.assertEqual(fs.main(["--demo", *self._aus()]), 0)
        self.assertFalse(fs.LAUFZETTEL.exists())
        self.assertIn("KÜNSTLICHE DATEN", (self.ordner / "aus" / "fonds_demo.md").read_text(encoding="utf-8"))

    def test_erster_lauf_zaehlt_der_zweite_nicht(self):
        cache = self.ordner / "cache"
        for _ in range(2):
            self.assertEqual(fs.main(self._aus(), laden=fs.demo_laden(), cache=cache), 0)
        self.assertTrue(any(cache.glob("*.csv.gz")))
        laeufe = fs.fruehere_laeufe(fs.LAUFZETTEL)
        self.assertEqual(len(laeufe), 2)
        daten = laeufe[0]["start"]["regeln"][fs.STUDIE]["daten"]
        self.assertEqual(set(daten), {"positionen", "vergleich"})
        self.assertLessEqual(daten["positionen"]["bis"], "2022-12-31")
        berichte = [json.loads(b.read_text(encoding="utf-8")) for b in sorted((self.ordner / "aus").glob("fonds_S*.json"))]
        self.assertEqual(sum("entscheidend bleibt der erste Lauf" in z["zaehlt"] for z in berichte), 1)
        self.assertEqual(berichte[0]["fenster"], {"von": "2007-01", "bis": "2022-12", "monate": 192})
        self.assertEqual(berichte[0]["haupt"], berichte[1]["haupt"])  # von der Platte kommt dasselbe heraus

    def test_abbruch_schreibt_keinen_zettel(self):
        self.assertEqual(fs.main(self._aus(), laden=fs.demo_laden(luecke=True)), 2)
        self.assertFalse(fs.LAUFZETTEL.exists())
        self.assertFalse((self.ordner / "aus").exists())


if __name__ == "__main__":
    unittest.main()
