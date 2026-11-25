"""Tests fuer den Datencheck der Insiderkaeufe. Alles kuenstlich, in Ordnern auf Zeit, ohne Netz."""
import datetime as dt
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import pandas as pd

from unternehmen import insider_datencheck as ic


def _zip(sub, own, tra, kopf=None) -> bytes:
    kopf = kopf or ic.TABELLEN
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for name, zeilen in (("SUBMISSION", sub), ("REPORTINGOWNER", own), ("NONDERIV_TRANS", tra)):
            z.writestr(f"ordner/{name}.tsv", "\n".join("\t".join(x) for x in [kopf[name], *zeilen]))
    return puffer.getvalue()


def _kaeufe(zeilen) -> pd.DataFrame:
    """(firma, tag, person, wert[, insider])"""
    return pd.DataFrame([{"firma": z[0], "ticker": "ABC", "gemeldet": pd.Timestamp(z[1]), "person": z[2],
                          "insider": z[4] if len(z) > 4 else True, "wert": z[3]} for z in zeilen],
                        columns=ic.KAUF_SPALTEN)


class TestLesen(unittest.TestCase):
    def test_nur_boersenkaeufe_aus_form_4(self):
        sub = [("A1", "05-JAN-2020", "4", "0000001234", "nyse: abc"), ("A2", "06-JAN-2020", "4/A", "0000001234", "ABC"),
               ("A3", "07-JAN-2020", "4", "0000001234", "NONE"), ("A4", "08-JAN-2020", "4", "0000001234", "ABC")]
        own = [("A1", "0000000077", "Director"), ("A2", "77", "Director"), ("A3", "88", "TenPercentOwner"),
               ("A4", "99", "Officer")]
        tra = [("A1", "P", "A", "100", "10"), ("A1", "P", "A", "50", "10"), ("A2", "P", "A", "100", "10"),
               ("A3", "P", "A", "10", ""), ("A4", "S", "D", "100", "10"), ("A4", "A", "A", "100", "0")]
        k = ic.kaeufe_aus_zip(_zip(sub, own, tra))
        self.assertEqual(len(k), 2)                                   # Korrektur 4/A und der Verkauf fallen weg
        a1 = k[k["person"] == "77"].iloc[0]
        self.assertEqual((a1["firma"], a1["ticker"], a1["wert"], bool(a1["insider"])), ("1234", "ABC", 1500.0, True))
        self.assertEqual(a1["gemeldet"], pd.Timestamp("2020-01-05"))
        a3 = k[k["person"] == "88"].iloc[0]
        self.assertEqual((a3["ticker"], bool(a3["insider"])), ("", False))          # Grossaktionaer ist kein Insider hier
        self.assertTrue(pd.isna(a3["wert"]))                                         # Preis fehlt: Wert unbekannt

    def test_anderes_datumsformat_und_fremder_aufbau(self):
        k = ic.kaeufe_aus_zip(_zip([("A1", "2020-01-05", "4", "1", "ABC")], [("A1", "7", "Officer")],
                                   [("A1", "P", "A", "1", "2")]))
        self.assertEqual(k["gemeldet"].iloc[0], pd.Timestamp("2020-01-05"))
        kopf = dict(ic.TABELLEN, SUBMISSION=("ACCESSION_NUMBER", "DATUM"))
        with self.assertRaises(ic.Aufbaufehler) as f:
            ic.kaeufe_aus_zip(_zip([("A1", "x")], [], [], kopf=kopf))
        self.assertIn("FILING_DATE", str(f.exception))
        self.assertIn("DATUM", str(f.exception))                      # sagt, was stattdessen da ist

    def test_kuerzel(self):
        for roh, soll in (("abc", "ABC"), ("NYSE:BRK-B", "BRK.B"), ("NONE", ""), ("n/a", ""), ("ABC DEF", ""),
                          ("TOOLONGX", ""), ("", "")):
            self.assertEqual(ic.ticker_sauber(roh), soll, roh)

    def test_quartale_enden_im_laufenden(self):
        q = ic.quartale(2025, dt.date(2026, 5, 2))
        self.assertEqual((q[0], q[-1], len(q)), ("2025q1", "2026q2", 6))


class TestKaufgruppen(unittest.TestCase):
    def test_gruppe_entsteht_am_tag_des_letzten_noetigen_kaeufers(self):
        k = _kaeufe([("1", "2020-01-02", "a", 10.0), ("1", "2020-01-10", "b", 10.0), ("1", "2020-01-10", "a", 5.0),
                     ("1", "2020-01-20", "c", 10.0)])
        g = ic.kaufgruppen(k, 3)
        self.assertEqual(len(g), 1)
        self.assertEqual((g["tag"].iloc[0], g["kaeufer"].iloc[0], g["wert"].iloc[0]), (pd.Timestamp("2020-01-20"), 3, 35.0))
        self.assertEqual(ic.kaufgruppen(k, 2)["tag"].iloc[0], pd.Timestamp("2020-01-10"))

    def test_zu_weit_auseinander_dieselbe_person_und_nichtinsider_zaehlen_nicht(self):
        weit = _kaeufe([("1", "2020-01-01", "a", 1.0), ("1", "2020-01-15", "b", 1.0), ("1", "2020-02-05", "c", 1.0)])
        self.assertTrue(ic.kaufgruppen(weit, 3).empty)                # a liegt am 5.2. mehr als 30 Tage zurueck
        gleich = _kaeufe([("1", "2020-01-01", "a", 1.0), ("1", "2020-01-02", "a", 1.0), ("1", "2020-01-03", "a", 1.0)])
        self.assertTrue(ic.kaufgruppen(gleich, 2).empty)
        fremd = _kaeufe([("1", "2020-01-01", "a", 1.0), ("1", "2020-01-02", "b", 1.0, False)])
        self.assertTrue(ic.kaufgruppen(fremd, 2).empty)
        zwei_firmen = _kaeufe([("1", "2020-01-01", "a", 1.0), ("2", "2020-01-02", "b", 1.0)])
        self.assertTrue(ic.kaufgruppen(zwei_firmen, 2).empty)

    def test_sperre_und_mindestwert(self):
        zeilen = [("1", "2020-01-01", "a", 60_000.0), ("1", "2020-01-02", "b", 60_000.0),
                  ("1", "2020-02-20", "c", 1.0), ("1", "2020-02-21", "d", 1.0),       # in der Sperre
                  ("1", "2020-06-01", "a", 1.0), ("1", "2020-06-02", "b", 1.0)]       # danach
        g = ic.kaufgruppen(_kaeufe(zeilen), 2)
        self.assertEqual(list(g["tag"]), [pd.Timestamp("2020-01-02"), pd.Timestamp("2020-06-02")])
        gross = ic.kaufgruppen(_kaeufe(zeilen), 2, mindestwert=100_000.0)
        self.assertEqual(list(gross["tag"]), [pd.Timestamp("2020-01-02")])

    def test_zaehlung_je_jahr(self):
        k = _kaeufe([("1", "2020-01-01", "a", 1.0), ("1", "2020-01-02", "b", 1.0), ("1", "2020-01-03", "c", 1.0),
                     ("2", "2021-03-01", "a", 1.0), ("2", "2021-03-02", "b", 1.0)])
        tabelle, haupt = ic.zaehlung(k)
        self.assertEqual(list(tabelle["ab 2 Käufer"]), [1, 1])
        self.assertEqual(list(tabelle["ab 3 Käufer"]), [1, 0])
        self.assertEqual(list(tabelle["ab 4 Käufer"]), [0, 0])
        self.assertEqual(len(haupt), 1)


class TestKurse(unittest.TestCase):
    def test_stichprobe_ist_fest_und_nur_mit_kuerzel(self):
        g = pd.DataFrame({"firma": [str(i) for i in range(40)], "ticker": ["" if i % 4 == 0 else f"T{chr(65 + i % 26)}" for i in range(40)],
                          "tag": [pd.Timestamp("2020-01-01") + pd.Timedelta(days=20 * i) for i in range(40)],
                          "kaeufer": 3, "wert": 1.0})
        a, b = ic.stichprobe(g, je_jahr=5), ic.stichprobe(g.sample(frac=1, random_state=3), je_jahr=5)
        pd.testing.assert_frame_equal(a, b)
        self.assertTrue((a["ticker"] != "").all())
        self.assertTrue((a.groupby(a["tag"].dt.year).size() <= 5).all())

    def test_probe_liest_nach_dem_meldetag_keine_preise(self):
        tag, heute, anfragen = dt.date(2020, 3, 2), dt.date(2026, 1, 1), []

        def abrufen(ticker, von, bis, stand):
            anfragen.append((von, bis, stand))
            tage = pd.bdate_range(von, bis)
            if von > tag:
                return [{"t": t.isoformat()} for t in tage[:50]]        # ohne Preis: wer ihn liest, scheitert
            return [{"t": t.isoformat(), "c": 2.0, "v": 1000 * (i + 1)} for i, t in enumerate(tage)]

        e = ic.kursprobe(abrufen, "ABC", tag, heute)
        self.assertEqual(e["fehler"], "")
        self.assertEqual((e["lage"], e["danach"], e["preis"]), ("endet früher", 50, 2.0))
        self.assertLess(anfragen[0][1], tag)                             # Fenster davor endet vor dem Meldetag
        self.assertTrue(all(a[2] == tag for a in anfragen))              # Kuerzel gilt zum Meldetag

    def test_lagen(self):
        tag = dt.date(2020, 3, 2)
        voll = lambda t, von, bis, s: [{"t": "x", "c": 1.0, "v": 1.0}] * len(pd.bdate_range(von, bis))
        self.assertEqual(ic.kursprobe(voll, "A", tag, dt.date(2026, 1, 1))["lage"], "vollständig")
        self.assertEqual(ic.kursprobe(lambda *a: [], "A", tag, dt.date(2026, 1, 1))["lage"], "keine Kurse")

        def kaputt(*a):
            raise RuntimeError("abgelehnt (403): adresse")
        e = ic.kursprobe(kaputt, "A", tag, dt.date(2026, 1, 1))
        self.assertEqual((e["lage"], e["fehler"]), ("Fehler", "abgelehnt (403): adresse"))
        frisch = ic.kursprobe(voll, "A", tag, tag + dt.timedelta(days=1))    # gestern gemeldet: danach gibt es nichts
        self.assertEqual((frisch["lage"], frisch["erwartet"]), ("vollständig", 0))

    def test_abruf_blaettert_und_schickt_die_schluessel_nur_im_kopf(self):
        gesehen = []

        def holer(adresse, kopf):
            gesehen.append((adresse, kopf))
            if "page_token" not in adresse:
                return json.dumps({"bars": [{"t": "1", "c": 1, "v": 1}], "next_page_token": "weiter"}).encode()
            return json.dumps({"bars": None, "next_page_token": None}).encode()

        kopf = {"APCA-API-KEY-ID": "GEHEIM1", "APCA-API-SECRET-KEY": "GEHEIM2"}
        k = ic.tageskurse("ABC", dt.date(2020, 1, 1), dt.date(2020, 2, 1), dt.date(2020, 2, 2), kopf, holer=holer)
        self.assertEqual(len(k), 1)
        self.assertEqual(len(gesehen), 2)
        self.assertIn("asof=2020-02-02", gesehen[0][0])
        self.assertIn("timeframe=1Day", gesehen[0][0])
        self.assertTrue(all("GEHEIM" not in adresse for adresse, _ in gesehen))
        self.assertEqual(gesehen[0][1]["APCA-API-KEY-ID"], "GEHEIM1")


class TestAblauf(unittest.TestCase):
    def test_demo_schreibt_bericht_ohne_netz(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ic.main(["--demo", "--ausgabe", d]), 0)
            text = (Path(d) / "insider_datencheck_demo.md").read_text(encoding="utf-8")
        self.assertIn("KÜNSTLICHE DATEN", text)
        self.assertIn("keine Renditen", text)
        self.assertIn("| 2016 | 24 | 24 | 20 |", text)
        self.assertIn("endet früher", text)
        self.assertIn("Demo liefert nur 2016 und 2017", text)             # fehlende Quartale stehen im Bericht

    def test_ohne_kurse_fragt_alpaca_nicht(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ic.main(["--demo", "--ohne-kurse", "--ausgabe", d]), 0)
            text = (Path(d) / "insider_datencheck_demo.md").read_text(encoding="utf-8")
        self.assertIn("Nicht geprüft (Start mit --ohne-kurse)", text)

    def test_kaputtes_quartal_haelt_den_lauf_nicht_auf(self):
        class Sec:
            def hole(self, adresse, unveraenderlich=False):
                if "2016q2" in adresse:
                    return b"kein zip"
                if "2016q3" in adresse:
                    raise RuntimeError("SEC nicht erreichbar")
                return ic.demo_zip(2016, 1)
        k, verlauf = ic.sec_laden(dt.date(2016, 9, 30), client=Sec(), melden=lambda t: None)
        self.assertEqual([bool(v["hinweis"]) for v in verlauf], [False, True, True])
        self.assertEqual(len(k), 18)


if __name__ == "__main__":
    unittest.main()
