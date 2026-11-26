"""Tests fuer unternehmen/ueberraschung_studie.py. Nur kuenstliche Daten, ohne Netz, nichts im Projektordner."""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from unternehmen import insider_studie as st
from unternehmen import ueberraschung_studie as us
from unternehmen.test_insider_studie import _kerzen, _quelle

T = dt.date(2020, 3, 2)                                               # ein Montag


def _firma_mit_signal(sec):
    """Erste Demo-Firma, die Signale hat."""
    for nr in range(1001, 1100):
        cik = f"{nr:010d}"
        if nr % 10 and us.signale_aus(sec.companyfacts(cik), sec.submissions(cik)):
            return cik
    raise AssertionError("keine Demo-Firma mit Signal")


class TestSignale(unittest.TestCase):
    def setUp(self):
        self.sec = us.DemoSec()
        self.cik = _firma_mit_signal(self.sec)

    def test_schwelle_und_zeitraum(self):
        s = us.signale_aus(self.sec.companyfacts(self.cik), self.sec.submissions(self.cik))
        self.assertTrue(s)
        self.assertTrue(all(z["sue"] >= us.SUE_AB for z in s))
        self.assertTrue(all("2016-04-01" <= z["tag"] <= "2022-09-30" for z in s))
        self.assertEqual([z["tag"] for z in s], sorted(z["tag"] for z in s))

    def test_weglassen_fremder_zahlen_aendert_nichts(self):
        voll = self.sec.companyfacts(self.cik)
        voll["facts"]["us-gaap"]["Assets"] = {"units": {"USD": [{"end": "2019-12-31", "val": 5, "accn": "x", "form": "10-K",
                                                                 "filed": "2020-02-01"}]}}
        knapp = us.nur_noetiges(voll)
        self.assertNotIn("Assets", knapp["facts"]["us-gaap"])
        self.assertIn("NetIncomeLoss", knapp["facts"]["us-gaap"])
        sub = self.sec.submissions(self.cik)
        self.assertEqual(us.signale_aus(voll, sub), us.signale_aus(knapp, sub))

    def test_pressemitteilung_zieht_den_signaltag_vor(self):
        gerade = next(f"{n:010d}" for n in range(1002, 1100, 2) if n % 10 and us.signale_aus(
            self.sec.companyfacts(f"{n:010d}"), self.sec.submissions(f"{n:010d}")))
        s = us.signale_aus(self.sec.companyfacts(gerade), self.sec.submissions(gerade))
        self.assertTrue(all(z["presse"] for z in s))                  # gerade Firmen melden vorab per 8-K
        ohne = self.sec.submissions(gerade)
        behalten = [i for i, f in enumerate(ohne["filings"]["recent"]["form"]) if f != "8-K"]
        ohne["filings"]["recent"] = {k: [v[i] for i in behalten] for k, v in ohne["filings"]["recent"].items()}
        spaeter = us.signale_aus(self.sec.companyfacts(gerade), ohne)
        self.assertTrue(all(not z["presse"] for z in spaeter))
        self.assertGreater(spaeter[0]["tag"], s[0]["tag"])

    def test_firma_ablage_und_fehlerarten(self):
        with tempfile.TemporaryDirectory() as ordner:
            cache = Path(ordner) / "firmen"
            erste = us.firma(self.sec, self.cik, cache)
            self.assertEqual(erste["status"], "ok")

            class Kaputt:
                def companyfacts(self, cik):
                    raise RuntimeError("SEC nicht erreichbar")
                submissions = companyfacts
            self.assertEqual(us.firma(Kaputt(), self.cik, cache), erste)          # kommt von der Platte
            fehler = us.firma(Kaputt(), "0000000007", cache)
            self.assertEqual((fehler["status"], fehler["fehler"]), ("fehler", "SEC nicht erreichbar"))
            self.assertFalse((cache / "0000000007.json").exists())                # Fehler werden neu versucht
            leer = us.firma(self.sec, "0000001010", cache)                        # 404: Firma ohne Zahlen
            self.assertEqual(leer, {"status": "keine_zahlen", "signale": []})
            self.assertTrue((cache / "0000001010.json").exists())

    def test_tabelle_und_zaehlung(self):
        firmen = {f"{n:010d}": {"2020q1": f"T{n}"} for n in range(1000, 1030)}
        zeilen = []
        sig, z = us.signale(us.DemoSec(luecke=True), firmen, list(firmen), melden=zeilen.append)
        self.assertEqual(z["firmen"], 30)
        self.assertEqual(z["ok"] + z["keine_zahlen"] + z["fehler"], 30)
        self.assertEqual(z["keine_zahlen"], 3)
        self.assertEqual(z["fehler"], 9)
        self.assertEqual(z["erster_fehler"], "SEC nicht erreichbar")
        self.assertEqual(list(sig.columns), ["tag", "firma", "ticker", "sue", "presse"])
        self.assertTrue(sig["tag"].is_monotonic_increasing)
        self.assertTrue((sig["ticker"] == "T" + sig["firma"].str[-4:]).all())


class TestPosition(unittest.TestCase):
    def test_kauf_am_signaltag_und_verkauf_nach_63_kerzen(self):
        q = _quelle()
        p = us.position(q, "ABC", T)
        self.assertEqual(p["grund"], "")
        self.assertEqual(p["kurse"].index[0], pd.Timestamp(T))
        self.assertEqual(len(p["kurse"]), 64)
        davor, danach = q.anfragen
        self.assertEqual(davor[1:], (T - dt.timedelta(days=45), T - dt.timedelta(days=1), T, False))
        self.assertEqual(danach[1:], (T, T + dt.timedelta(days=100), T, True))

    def test_filter_sieht_den_signaltag_nicht(self):
        # Am Signaltag selbst springt der Kurs: Der Filter davor darf davon nichts wissen.
        q = _quelle(davor=lambda v, b: _kerzen(v, b, kurs=1.99, stueck=100_000.0))
        self.assertEqual(us.position(q, "A", T)["grund"], "Kurs unter 2 USD")
        self.assertEqual(len(q.anfragen), 1)
        self.assertLess(q.anfragen[0][2], T)

    def test_gruende_fuer_den_wegfall(self):
        faelle = {
            "keine Kurse davor": {"davor": lambda v, b: []},
            "zu wenige Kerzen davor": {"davor": lambda v, b: _kerzen(v, b, anzahl=14)},
            "Umsatz außerhalb": {"davor": lambda v, b: _kerzen(v, b, stueck=9_000.0)},
            "keine Kurse danach": {"danach": lambda v, b: []},
            "Kauf zu spät": {"danach": lambda v, b: _kerzen(v + dt.timedelta(days=8), b)},
        }
        for grund, antworten in faelle.items():
            self.assertEqual(us.position(_quelle(**antworten), "A", T)["grund"], grund)
        self.assertNotIn("kein Kürzel", us.GRUENDE)

    def test_fehler_wird_gezaehlt_holdout_bricht_ab(self):
        def kaputt(*a):
            raise RuntimeError("abgelehnt (403): adresse")
        self.assertEqual(us.position(kaputt, "A", T)["grund"], "Fehler")

        def holdout(*a):
            raise ValueError("Holdout: nach 2022 wird nichts abgefragt")
        with self.assertRaises(ValueError):
            us.position(holdout, "A", T)

    def test_ende_2022_fragt_nichts_aus_2023(self):
        q = _quelle()
        p = us.position(q, "A", dt.date(2022, 9, 30))
        self.assertTrue(all(a[2] <= st.KURSE_BIS and a[3] <= st.KURSE_BIS for a in q.anfragen))
        self.assertEqual((p["verschwunden"], p["kurse"].index[-1]), (False, pd.Timestamp("2022-12-28")))   # 64 Kerzen ab dem 30.9.

    def test_jedes_signal_wird_eine_position(self):
        sig = pd.DataFrame({"tag": pd.to_datetime(["2020-03-02", "2020-04-01"]), "firma": "1", "ticker": "A",
                            "sue": 2.5, "presse": True})
        gut, z = us.positionen_bilden(sig, _quelle())
        self.assertEqual((len(gut), z["signale"], sum(z["weg"].values())), (2, 2, 0))


class TestPruefen(unittest.TestCase):
    def test_zu_viele_sec_fehler_brechen_ab(self):
        weg = dict.fromkeys(us.GRUENDE, 0)
        z = {"signale": 1000, "weg": weg, "erster_fehler": ""}
        gut = {"firmen": 2000, "fehler": 100, "erster_fehler": ""}
        us.pruefen(gut, [1] * 300, z)
        with self.assertRaises(us.StudienAbbruch):
            us.pruefen(dict(gut, fehler=101, erster_fehler="x"), [1] * 300, z)
        with self.assertRaises(us.StudienAbbruch):
            us.pruefen(gut, [1] * 299, z)


class TestAblauf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)
        self.alt = {n: getattr(us, n) for n in ("LAUFZETTEL", "LAUFZETTEL_DEMO", "ARCHIV")}
        us.LAUFZETTEL = self.ordner / "laufzettel_studien.jsonl"
        us.LAUFZETTEL_DEMO = self.ordner / "laufzettel_studien_demo.jsonl"
        us.ARCHIV = self.ordner / "kurse_archiv"

    def tearDown(self):
        for n, w in self.alt.items():
            setattr(us, n, w)
        self.tmp.cleanup()

    def _aus(self):
        return ["--ausgabe", str(self.ordner / "aus")]

    def test_demo_fasst_den_echten_zettel_nicht_an(self):
        self.assertEqual(us.main(["--demo", *self._aus()]), 0)
        self.assertFalse(us.LAUFZETTEL.exists())
        self.assertIn("KÜNSTLICHE DATEN", (self.ordner / "aus" / "ueberraschung_demo.md").read_text(encoding="utf-8"))

    def test_erster_lauf_zaehlt_der_zweite_nicht(self):
        cache = self.ordner / "firmen"
        for _ in range(2):
            self.assertEqual(us.main(self._aus(), client=us.DemoSec(), abrufen=st.demo_abrufen(), firmen_cache=cache), 0)
        self.assertTrue(any(cache.glob("*.json")))
        laeufe = us.fruehere_laeufe(us.LAUFZETTEL)
        self.assertEqual(len(laeufe), 2)
        daten = laeufe[0]["start"]["regeln"][us.STUDIE]["daten"]
        self.assertEqual(set(daten), {"signale", "positionen", "vergleich"})
        self.assertLessEqual(daten["positionen"]["bis"], "2022-12-31")
        berichte = [json.loads(b.read_text(encoding="utf-8"))
                    for b in sorted((self.ordner / "aus").glob("ueberraschung_S*.json"))]
        self.assertEqual(sum("entscheidend bleibt der erste Lauf" in z["zaehlt"] for z in berichte), 1)
        self.assertEqual(berichte[0]["fenster"], {"von": "2016-04", "bis": "2022-12", "monate": 81})
        self.assertEqual(berichte[0]["positionen"]["anzahl"], berichte[1]["positionen"]["anzahl"])

    def test_abbruch_schreibt_keinen_zettel(self):
        class Sec:
            def hole(self, adresse, unveraenderlich=False):
                raise RuntimeError("SEC nicht erreichbar")
        self.assertEqual(us.main(self._aus(), client=Sec(), abrufen=st.demo_abrufen()), 2)
        self.assertEqual(us.main(self._aus(), client=us.DemoSec(luecke=True), abrufen=st.demo_abrufen()), 2)
        self.assertFalse(us.LAUFZETTEL.exists())
        self.assertFalse((self.ordner / "aus").exists())


if __name__ == "__main__":
    unittest.main()
