"""Tests fuer unternehmen/insider_studie.py. Nur kuenstliche Daten, ohne Netz, nichts im Projektordner."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from unternehmen import insider_datencheck as ic
from unternehmen import insider_studie as st

T = dt.date(2020, 3, 2)                                               # ein Montag


def _kerzen(von, bis, kurs=10.0, stueck=50_000.0, anzahl=None):
    tage = pd.bdate_range(von, bis)
    tage = tage if anzahl is None else tage[:anzahl]
    kurse = kurs if hasattr(kurs, "__len__") else [kurs] * len(tage)
    return [{"t": t.strftime("%Y-%m-%dT05:00:00Z"), "c": float(c), "v": stueck} for t, c in zip(tage, kurse)]


def _quelle(davor=None, danach=None):
    """abrufen() mit festen Antworten; merkt sich jede Anfrage."""
    anfragen = []

    def abrufen(ticker, von, bis, stand, bereinigt):
        anfragen.append((ticker, von, bis, stand, bereinigt))
        gewaehlt = danach if bereinigt else davor
        return _kerzen(von, bis) if gewaehlt is None else gewaehlt(von, bis)
    abrufen.anfragen = anfragen
    return abrufen


def _pos(kurse, tage, verschwunden=False, abschlag=False):
    return {"ticker": "X", "tag": T, "grund": "", "kurse": pd.Series(kurse, index=pd.DatetimeIndex(tage)),
            "verschwunden": verschwunden, "abschlag": abschlag}


class TestSignale(unittest.TestCase):
    def _kaeufe(self, tage, wert=40_000.0, firma="1"):
        return pd.DataFrame([{"firma": firma, "ticker": "ABC", "gemeldet": pd.Timestamp(t), "person": f"p{i % 3}",
                              "insider": True, "wert": wert} for i, t in enumerate(tage)], columns=ic.KAUF_SPALTEN)

    def test_drei_kaeufer_und_kaufsumme(self):
        k = self._kaeufe(["2019-05-01", "2019-05-06", "2019-05-10"])
        s = st.signale(k)
        self.assertEqual(list(s["tag"]), [pd.Timestamp("2019-05-10")])
        self.assertTrue(st.signale(self._kaeufe(["2019-05-01", "2019-05-06", "2019-05-10"], wert=30_000.0)).empty)

    def test_nur_signaltage_im_festgelegten_zeitraum(self):
        frueh = self._kaeufe(["2016-03-01", "2016-03-02", "2016-03-03"])
        spaet = self._kaeufe(["2022-10-03", "2022-10-04", "2022-10-05"], firma="2")
        rand = self._kaeufe(["2022-09-28", "2022-09-29", "2022-09-30"], firma="3")
        s = st.signale(pd.concat([frueh, spaet, rand]))
        self.assertEqual(list(s["firma"]), ["3"])

    def test_ruhezeit_gilt_auch_ueber_den_rand(self):
        # Signal am 15.3.2016 (vor dem Fenster) sperrt die Firma bis Mitte Juni: die Kaeufe im April zaehlen nicht.
        k = self._kaeufe(["2016-03-13", "2016-03-14", "2016-03-15", "2016-04-20", "2016-04-21", "2016-04-22"])
        self.assertTrue(st.signale(k).empty)

    def test_quartale_enden_vor_dem_holdout(self):
        self.assertEqual((st.QUARTALE[0], st.QUARTALE[-1], len(st.QUARTALE)), ("2016q1", "2022q3", 27))


class TestKerzen(unittest.TestCase):
    KOPF = {"APCA-API-KEY-ID": "GEHEIM1", "APCA-API-SECRET-KEY": "GEHEIM2"}

    def test_holdout_wird_nie_abgefragt(self):
        def holer(adresse, kopf):
            raise AssertionError("darf nicht ins Netz")
        for bis, stand in ((dt.date(2023, 1, 1), T), (dt.date(2022, 12, 1), dt.date(2023, 1, 1))):
            with self.assertRaises(ValueError) as f:
                st.kerzen("ABC", T, bis, stand, True, self.KOPF, holer=holer)
            self.assertIn("Holdout", str(f.exception))

    def test_ablage_art_und_schluessel(self):
        gesehen = []

        def holer(adresse, kopf):
            gesehen.append(adresse)
            return json.dumps({"bars": [{"t": "2020-03-03T05:00:00Z", "c": 5, "v": 7, "o": 1},
                                        {"t": "2021-01-01T05:00:00Z", "c": 9, "v": 9}]}).encode()
        with tempfile.TemporaryDirectory() as d:
            a = st.kerzen("BRK.B", T, dt.date(2020, 3, 31), T, True, self.KOPF, holer=holer, cache=Path(d), pause=0)
            b = st.kerzen("BRK.B", T, dt.date(2020, 3, 31), T, True, self.KOPF, holer=holer, cache=Path(d), pause=0)
            st.kerzen("BRK.B", T, dt.date(2020, 3, 31), T, False, self.KOPF, holer=holer, cache=Path(d), pause=0)
            self.assertEqual(len(list(Path(d).iterdir())), 2)
        self.assertEqual(a, [{"t": "2020-03-03T05:00:00Z", "c": 5, "v": 7}])     # Kerze ausserhalb der Anfrage ist weg
        self.assertEqual(a, b)
        self.assertEqual(len(gesehen), 2)                                        # zweiter Aufruf kam von der Platte
        self.assertIn("adjustment=all", gesehen[0])
        self.assertIn("adjustment=raw", gesehen[1])
        self.assertIn("asof=2020-03-02", gesehen[0])
        self.assertTrue(all("GEHEIM" not in g for g in gesehen))


class TestPosition(unittest.TestCase):
    def test_kauf_am_folgetag_und_verkauf_nach_63_kerzen(self):
        q = _quelle()
        p = st.position(q, "ABC", T)
        self.assertEqual(p["grund"], "")
        self.assertEqual(p["kurse"].index[0], pd.Timestamp("2020-03-03"))
        self.assertEqual(len(p["kurse"]), 64)
        self.assertFalse(p["verschwunden"])
        davor, danach = q.anfragen
        self.assertEqual(davor[1:], (T - dt.timedelta(days=45), T - dt.timedelta(days=1), T, False))
        self.assertEqual(danach[1:], (T + dt.timedelta(days=1), T + dt.timedelta(days=100), T, True))

    def test_gruende_fuer_den_wegfall(self):
        faelle = {
            "kein Kürzel": ("", {}),
            "keine Kurse davor": ("A", {"davor": lambda v, b: []}),
            "zu wenige Kerzen davor": ("A", {"davor": lambda v, b: _kerzen(v, b, anzahl=14)}),
            "Umsatz außerhalb": ("A", {"davor": lambda v, b: _kerzen(v, b, stueck=9_000.0)}),         # 90.000 USD
            "Kurs unter 2 USD": ("A", {"davor": lambda v, b: _kerzen(v, b, kurs=1.99, stueck=100_000.0)}),
            "keine Kurse danach": ("A", {"danach": lambda v, b: []}),
            "Kauf zu spät": ("A", {"danach": lambda v, b: _kerzen(v + dt.timedelta(days=8), b)}),
        }
        for grund, (ticker, antworten) in faelle.items():
            self.assertEqual(st.position(_quelle(**antworten), ticker, T)["grund"], grund)
        gross = st.position(_quelle(davor=lambda v, b: _kerzen(v, b, stueck=1_000_001.0)), "A", T)   # > 10 Mio. USD
        self.assertEqual(gross["grund"], "Umsatz außerhalb")
        rand = st.position(_quelle(davor=lambda v, b: _kerzen(v, b, kurs=2.0, stueck=50_000.0)), "A", T)
        self.assertEqual(rand["grund"], "")                                    # 100.000 USD und 2,00 USD gelten noch

    def test_fehler_wird_gezaehlt_statt_abzubrechen(self):
        def kaputt(*a):
            raise RuntimeError("abgelehnt (403): adresse")
        p = st.position(kaputt, "A", T)
        self.assertEqual((p["grund"], p["fehler"]), ("Fehler", "abgelehnt (403): adresse"))

    def test_verschwundene_firma_und_abschlag(self):
        fallend = st.position(_quelle(danach=lambda v, b: _kerzen(v, b, kurs=np.linspace(10, 6, 20), anzahl=20)), "A", T)
        self.assertEqual((fallend["verschwunden"], fallend["abschlag"], len(fallend["kurse"])), (True, True, 20))
        steigend = st.position(_quelle(danach=lambda v, b: _kerzen(v, b, kurs=np.linspace(10, 14, 20), anzahl=20)), "A", T)
        self.assertEqual((steigend["verschwunden"], steigend["abschlag"]), (True, False))   # Uebernahme: kein Abschlag

    def test_ende_2022_ist_kein_verschwinden_und_fragt_nichts_aus_2023(self):
        tag = dt.date(2022, 9, 30)
        q = _quelle()
        p = st.position(q, "A", tag)
        self.assertEqual(q.anfragen[1][2], dt.date(2022, 12, 31))
        self.assertTrue(all(a[2] <= st.KURSE_BIS for a in q.anfragen))
        self.assertEqual((p["verschwunden"], p["kurse"].index[-1]), (False, pd.Timestamp("2022-12-29")))


class TestRechnen(unittest.TestCase):
    def test_monate_einer_position_mit_kosten(self):
        p = _pos([100.0, 110.0, 121.0], ["2020-03-03", "2020-03-31", "2020-04-15"])
        m = st.position_monate(p, 0.005)
        self.assertEqual([str(x) for x in m.index], ["2020-03", "2020-04"])
        self.assertAlmostEqual(m.iloc[0], 1.10 * 0.995 - 1)
        self.assertAlmostEqual(m.iloc[1], 1.10 * 0.995 - 1)
        ein_monat = st.position_monate(_pos([100.0, 110.0], ["2020-03-03", "2020-03-20"]), 0.005)
        self.assertAlmostEqual(ein_monat.iloc[0], 1.10 * 0.995 * 0.995 - 1)   # Kauf und Verkauf im selben Monat

    def test_abschlag_trifft_den_letzten_monat(self):
        p = _pos([100.0, 90.0, 80.0], ["2020-03-03", "2020-03-31", "2020-04-15"], verschwunden=True, abschlag=True)
        m = st.position_monate(p, 0.0)
        self.assertAlmostEqual(m.iloc[0], -0.10)
        self.assertAlmostEqual(m.iloc[1], 80 / 90 * 0.70 - 1)

    def test_regel_ist_mittel_der_gehaltenen_und_null_ohne_position(self):
        a = _pos([100.0, 110.0], ["2020-03-03", "2020-03-31"])
        b = _pos([100.0, 90.0, 99.0], ["2020-03-10", "2020-03-31", "2020-04-30"])
        regel, anzahl = st.regel_monate([a, b], 0.0)
        self.assertEqual(len(regel), 81)
        self.assertAlmostEqual(regel["2020-03"], 0.0)                         # +10 % und -10 %
        self.assertAlmostEqual(regel["2020-04"], 0.10)
        self.assertEqual((anzahl["2020-03"], anzahl["2020-04"], anzahl["2020-05"]), (2, 1, 0))
        self.assertEqual(regel["2020-05"], 0.0)

    def test_vorsprung_je_jahr(self):
        monate = pd.period_range("2019-01", "2020-12", freq="M")
        v = pd.Series(0.0, index=monate)
        gleich = st.je_jahr(pd.Series(0.01, index=monate), v)
        self.assertTrue(gleich["erfuellt"])                                    # jedes Jahr genau die Haelfte
        self.assertAlmostEqual(gleich["anteil"], 0.5)
        schief = pd.Series(0.0, index=monate)
        schief["2020-03"] = 0.5
        schief["2019-03"] = 0.1
        self.assertFalse(st.je_jahr(schief, v)["erfuellt"])
        self.assertFalse(st.je_jahr(v - 0.01, v)["erfuellt"])                  # kein Vorsprung: nicht erfuellt

    def test_drei_urteile(self):
        gut = {"1": True, "2": True, "3": True}
        self.assertEqual(st.urteil(0.2, gut)["art"], "bestaetigt")
        for name in gut:
            self.assertEqual(st.urteil(0.2, {**gut, name: False})["art"], "offen")
        for wert in (0.0, -0.1, float("nan")):
            self.assertEqual(st.urteil(wert, gut)["art"], "nicht_bestaetigt")

    def test_bedingungen_passen_zu_den_zahlen(self):
        abrufen = st.demo_abrufen(vorteil=0.0)
        sig = st.signale(st.demo_kaeufe(30))
        pos, _ = st.positionen_bilden(sig, abrufen, melden=lambda t: None)
        e = st.rechnen(pos, st.vergleich_monate(abrufen))
        h, b = e["haupt"], e["bedingungen"]
        self.assertEqual(e["fenster"]["monate"], 81)
        self.assertEqual(b["1_unterschied_belegt"], h["unterschied"] > 0 and h["p"] < 0.05)
        self.assertEqual(b["2_doppelte_kosten"], e["doppelte_kosten"] > 0)
        self.assertLess(e["doppelte_kosten"], h["unterschied"])                # doppelte Kosten sind schlechter
        self.assertAlmostEqual(h["sharpe_a"], e["kennzahlen"]["regel"]["sharpe"])


class TestAbbruch(unittest.TestCase):
    def test_vergleich_braucht_jeden_monat(self):
        luecke = lambda t, von, bis, s, b: [k for k in _kerzen(von, bis) if not k["t"].startswith("2019-06")]
        with self.assertRaises(st.StudienAbbruch):
            st.vergleich_monate(luecke)
        self.assertEqual(len(st.vergleich_monate(lambda t, von, bis, s, b: _kerzen(von, bis))), 81)

    def test_zu_viele_fehler_oder_zu_wenige_positionen(self):
        weg = dict.fromkeys(st.GRUENDE, 0)
        with self.assertRaises(st.StudienAbbruch):
            st.pruefen([1] * 400, {"signale": 1000, "weg": {**weg, "Fehler": 51}, "erster_fehler": "x"})
        with self.assertRaises(st.StudienAbbruch):
            st.pruefen([1] * 299, {"signale": 1000, "weg": weg, "erster_fehler": ""})
        st.pruefen([1] * 300, {"signale": 1000, "weg": {**weg, "Fehler": 50}, "erster_fehler": ""})


class TestAblauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)
        self.alt = {n: getattr(st, n) for n in ("LAUFZETTEL", "LAUFZETTEL_DEMO", "ARCHIV", "ERGEBNISSE",
                                                "POSITIONEN_MINDESTENS", "kaeufe_laden")}
        st.LAUFZETTEL = self.ordner / "laufzettel_studien.jsonl"
        st.LAUFZETTEL_DEMO = self.ordner / "laufzettel_studien_demo.jsonl"
        st.ARCHIV = self.ordner / "kurse_archiv"
        st.ERGEBNISSE = self.ordner / "aus"

    def tearDown(self):
        for n, w in self.alt.items():
            setattr(st, n, w)
        self.tmp.cleanup()

    def _aus(self):
        return ["--ausgabe", str(self.ordner / "aus")]

    def test_demo_fasst_den_echten_zettel_nicht_an(self):
        self.assertEqual(st.main(["--demo", *self._aus()]), 0)
        self.assertFalse(st.LAUFZETTEL.exists())
        self.assertIn("KÜNSTLICHE DATEN", (self.ordner / "aus" / "insider_demo.md").read_text(encoding="utf-8"))

    def test_erster_lauf_zaehlt_der_zweite_nicht(self):
        st.kaeufe_laden = lambda client=None, melden=print: st.demo_kaeufe(40)
        st.POSITIONEN_MINDESTENS = 100
        for _ in range(2):
            self.assertEqual(st.main(self._aus(), abrufen=st.demo_abrufen()), 0)
        laeufe = st.fruehere_laeufe(st.LAUFZETTEL)
        self.assertEqual(len(laeufe), 2)
        daten = laeufe[0]["start"]["regeln"][st.STUDIE]["daten"]
        self.assertEqual(set(daten), {"signale", "positionen", "vergleich"})
        self.assertLessEqual(daten["positionen"]["bis"], "2022-12-31")
        berichte = [json.loads(b.read_text(encoding="utf-8")) for b in sorted((self.ordner / "aus").glob("insider_S*.json"))]
        self.assertEqual(sum("entscheidend bleibt der erste Lauf" in z["zaehlt"] for z in berichte), 1)
        self.assertEqual(berichte[0]["fenster"], {"von": "2016-04", "bis": "2022-12", "monate": 81})

    def test_abbruch_schreibt_keinen_zettel(self):
        class Sec:
            def hole(self, adresse, unveraenderlich=False):
                raise RuntimeError("SEC nicht erreichbar")
        self.assertEqual(st.main(self._aus(), client=Sec(), abrufen=st.demo_abrufen()), 2)
        st.kaeufe_laden = lambda client=None, melden=print: st.demo_kaeufe(5)        # zu wenige Positionen
        self.assertEqual(st.main(self._aus(), abrufen=st.demo_abrufen()), 2)
        self.assertFalse(st.LAUFZETTEL.exists())


if __name__ == "__main__":
    unittest.main()
