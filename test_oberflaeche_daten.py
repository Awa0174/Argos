"""
Tests fuer die Datenbruecke der Oberflaeche (oberflaeche_daten.py) und die Holdout-Grenze der Lern-Programme.
Start:  python -m unittest test_oberflaeche_daten.py -v

Alles laeuft mit kuenstlichen Dateien in einem leeren Ordner. Das Internet bleibt aus, MetaTrader auch.
Wichtigster Test: Kontonummern, Order- und Dealnummern kommen nie in daten.json.
"""
import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import backtest_mit_risiko as b
import erster_backtest as eb
import oberflaeche_daten as od
import validierung as v


class TestHoldoutGrenze(unittest.TestCase):
    def test_ohne_holdout_schneidet_an_derselben_grenze_wie_die_regel_zentrale(self):
        daten = b.demo_daten(["SPY"], "2005-01-03", tage=5001, seed=7)
        entwicklung, start = v.teile_holdout(daten, 0.2)
        kurs, start_hier = eb.ohne_holdout(daten["SPY"]["Close"])
        self.assertEqual(start_hier, start)
        self.assertTrue(kurs.index.equals(entwicklung["SPY"].index))
        self.assertEqual(len(kurs), 4000)                    # 80 % von 5001 Tagen, abgerundet
        self.assertLess(kurs.index[-1], start)


def abendbericht(**anders) -> dict:
    """Ein Abendbericht wie in abendberichte.jsonl, mit den Feldern, die die Oberflaeche liest."""
    bericht = {
        "lauf_id": "L261129-231543-7bac", "kuenstlich": False, "tag": "2026-11-30", "modus": "handeln",
        "zeit_start": "2026-11-29T23:15:43+00:00", "zeit_ende": "2026-11-29T23:17:49+00:00",
        "fassungen": {"risiko_fassung": "notbremse", "risiko_parameter": {"sperre_nach_stop_tage": 14}},
        "regeln_heute": {"entschieden": ["SMA 200 (SPY)"], "schatten": 28, "stimmen": 29},
        "konto": {"demo": True, "waehrung": "EUR", "equity": 9999.78, "equity_ende": 9999.78,
                  "login": 12345678, "server": "Geheim-Server"},
        "symbole": [{"symbol": "US500", "letzte_kerze": "2026-11-27", "schluss": 7299.1, "investiert": False,
                     "status": "Schluss 7299.10 -> kein Einstieg", "auftraege": []}],
        "endzustand": {"positionen": {}, "orderfehler_in_folge": 0, "kaufsperre": False, "kaufsperre_grund": "",
                       "notaus": False, "notaus_grund": "", "abgebrochen": None},
        "auffaelligkeiten": [],
    }
    bericht.update(anders)
    return bericht


class TestAmpel(unittest.TestCase):
    JETZT = dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.timezone.utc)

    def test_gruen_wenn_alles_ruhig(self):
        self.assertEqual(od.ampel(abendbericht(), False, False, self.JETZT)["farbe"], "gruen")

    def test_rot_bei_notaus_achtung_oder_ohne_bericht(self):
        self.assertEqual(od.ampel(abendbericht(), True, False, self.JETZT)["farbe"], "rot")
        achtung = abendbericht(auffaelligkeiten=[{"stufe": "ACHTUNG", "text": "US500 abgelehnt"}])
        a = od.ampel(achtung, False, False, self.JETZT)
        self.assertEqual(a["farbe"], "rot")
        self.assertIn("US500 abgelehnt", a["gruende"][0])
        self.assertEqual(od.ampel(None, False, False, self.JETZT)["farbe"], "rot")

    def test_gelb_bei_kaufsperre_oder_altem_lauf(self):
        self.assertEqual(od.ampel(abendbericht(), False, True, self.JETZT)["farbe"], "gelb")
        spaeter = self.JETZT + dt.timedelta(days=3)
        a = od.ampel(abendbericht(), False, False, spaeter)
        self.assertEqual(a["farbe"], "gelb")
        self.assertIn("Tage her", a["gruende"][0])

    def test_ein_hinweis_allein_macht_nicht_gelb(self):
        hinweis = abendbericht(auffaelligkeiten=[{"stufe": "HINWEIS", "text": "keine freigegebene Regel"}])
        self.assertEqual(od.ampel(hinweis, False, False, self.JETZT)["farbe"], "gruen")


class MitOrdner(unittest.TestCase):
    """Jeder Test bekommt einen leeren Ordner als trading_ki."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self._tmp.name)
        self._patch = mock.patch.object(od, "ORDNER", self.ordner)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        self._tmp.cleanup()

    def jsonl(self, name: str, zeilen: list[dict]) -> None:
        (self.ordner / name).write_text("".join(json.dumps(z) + "\n" for z in zeilen), encoding="utf-8")


class TestNichtsGeheimes(MitOrdner):
    def test_keine_konto_order_oder_dealnummer_in_den_daten(self):
        self.jsonl("abendberichte.jsonl", [abendbericht()])
        self.jsonl("paper_auftraege.jsonl", [
            {"art": "ABSICHT", "lauf_id": "L1", "nr": 2, "zeit": "2026-11-25T17:40:15+00:00", "auftrag_id": "L1-1",
             "symbol": "XAUUSD", "aktion": "KAUF", "menge": 0.01, "kurs": 3506.54, "stop": 3130.48,
             "grund": "Probeorder", "konto": 87654321},
            {"art": "ANTWORT", "lauf_id": "L1", "nr": 3, "auftrag_id": "L1-1", "klasse": "ausgefuehrt",
             "text": "", "retcode": 10009, "kommentar": "Request executed", "order": 11592940337,
             "deal": 11362299181},
            {"art": "ABGLEICH", "lauf_id": "L1", "nr": 4, "auftrag_id": "L1-1", "ergebnis": "bestaetigt"},
        ])
        (self.ordner / "paper_zustand.json").write_text(json.dumps(
            {"hoechststand": 10000.0, "letzter_kontostand": 9999.78, "login": 12345678, "passwort": "x"}),
            encoding="utf-8")
        (self.ordner / "schluessel.env").write_text("FRED_KEY=geheim123\n", encoding="utf-8")
        text = json.dumps({"heute": od.abschnitt_heute(), "paper": od.abschnitt_paper()}, default=str)
        for geheim in ("12345678", "87654321", "11592940337", "11362299181", "Geheim-Server", "geheim123",
                       "passwort", "login"):
            self.assertNotIn(geheim, text)
        paper = od.abschnitt_paper()
        self.assertEqual(paper["auftraege"][0]["klasse"], "ausgefuehrt")
        self.assertEqual(paper["auftraege"][0]["abgleich"], "bestaetigt")
        self.assertEqual(paper["risiko"]["fassung"], "notbremse")


class TestHeute(MitOrdner):
    def test_ohne_dateien_kein_absturz_und_rote_ampel(self):
        h = od.abschnitt_heute()
        self.assertIsNone(h["lauf"])
        self.assertIsNone(h["schatten"])
        self.assertEqual(h["ampel"]["farbe"], "rot")

    def test_kuenstliche_berichte_und_kaputte_zeilen_zaehlen_nicht(self):
        echt = abendbericht()
        kuenstlich = abendbericht(lauf_id="L-KUENSTLICH", kuenstlich=True)
        (self.ordner / "abendberichte.jsonl").write_text(
            json.dumps(echt) + "\n" + json.dumps(kuenstlich) + "\n{halbe Zeile", encoding="utf-8")
        h = od.abschnitt_heute()
        self.assertEqual(h["lauf"]["lauf_id"], echt["lauf_id"])
        self.assertEqual(len(h["verlauf"]), 1)

    def test_notaus_datei_wird_erkannt(self):
        self.jsonl("abendberichte.jsonl", [abendbericht()])
        (self.ordner / "NOTAUS.txt").write_text("von Hand", encoding="utf-8")
        h = od.abschnitt_heute()
        self.assertTrue(h["notaus"])
        self.assertEqual(h["ampel"]["farbe"], "rot")


class TestStudien(MitOrdner):
    def setUp(self):
        super().setUp()
        (self.ordner / "status").mkdir()
        (self.ordner / "status" / "studien.json").write_text(json.dumps({"stand": "2026-11-30", "urteile": {}, "studien": [
            {"studie": "Trend-Korb", "datum": "2026-11-23", "lauf_id": "S1", "urteil": "widerlegt", "kern": "k", "notiz": "n"},
            {"studie": "Odd-Lot", "datum": "2026-11-29", "lauf_id": None, "urteil": "ruht", "kern": "k", "notiz": "n"},
        ]}), encoding="utf-8")

    def test_ohne_laufzettel_stehen_die_studien_trotzdem_da(self):
        s = od.abschnitt_studien()
        self.assertFalse(s["laufzettel_da"])
        self.assertEqual([x["studie"] for x in s["studien"]], ["Trend-Korb", "Odd-Lot"])
        self.assertIsNone(s["studien"][0]["lauf"])

    def test_zahlen_und_bericht_aus_dem_laufzettel(self):
        (self.ordner / "referenz" / "ergebnisse").mkdir(parents=True)
        (self.ordner / "referenz" / "ergebnisse" / "trendkorb_S1.md").write_text("# Bericht\n\n**widerlegt**",
                                                                                  encoding="utf-8")
        self.jsonl("laufzettel_studien.jsonl", [
            {"art": "LAUFZETTEL", "lauf_id": "S1", "nr": 1, "studie": "Studie: Trend-Korb", "kuenstlich": False},
            {"art": "ERGEBNIS", "lauf_id": "S1", "nr": 2, "urteil": {"art": "widerlegt", "text": "widerlegt"},
             "haupt": {"unterschied": 0.1293, "p": 0.2185},
             "bericht": "C:\\Users\\X\\Documents\\trading_ki\\referenz\\ergebnisse\\trendkorb_S1.md"},
        ])
        lauf = od.abschnitt_studien()["studien"][0]["lauf"]
        self.assertEqual(lauf["bericht_datei"], "referenz/ergebnisse/trendkorb_S1.md")
        self.assertIn("**widerlegt**", lauf["bericht"])
        self.assertEqual(lauf["haupt"], "Sharpe-Unterschied +0,13, p 0,218")

    def test_kuenstlicher_lauf_wird_nicht_gezeigt(self):
        self.jsonl("laufzettel_studien.jsonl", [
            {"art": "LAUFZETTEL", "lauf_id": "S1", "nr": 1, "studie": "Studie", "kuenstlich": True},
            {"art": "ERGEBNIS", "lauf_id": "S1", "nr": 2, "haupt": {"unterschied": 0.5, "p": 0.001}},
        ])
        self.assertIsNone(od.abschnitt_studien()["studien"][0]["lauf"])

    def test_oel_studie_nennt_netto_je_ereignis(self):
        self.assertEqual(od.haupt_text({"netto_mittel": -0.012621, "p": 0.343094}), "netto -1,26 % je Ereignis, p 0,343")

    def test_echte_liste_im_repo_ist_lesbar(self):
        echte = json.loads((Path(__file__).parent / "status" / "studien.json").read_text(encoding="utf-8"))
        for s in echte["studien"]:
            self.assertIn(s["urteil"], echte["urteile"], s["studie"])


class TestIdeen(MitOrdner):
    def test_katalog_in_abschnitte(self):
        (self.ordner / "ideen").mkdir()
        (self.ordner / "ideen" / "IDEENKATALOG.md").write_text(
            "# Titel\n\nVorwort\n\n## Neue Ideen\n\n### I-1: A\n\ntext\n\n## Verworfen\n\n(noch nichts)\n",
            encoding="utf-8")
        d = od.abschnitt_ideen()
        self.assertTrue(d["da"])
        self.assertEqual([a["titel"] for a in d["abschnitte"]], ["Neue Ideen", "Verworfen"])
        self.assertIn("### I-1: A", d["abschnitte"][0]["text"])

    def test_ohne_katalog(self):
        self.assertFalse(od.abschnitt_ideen()["da"])


class TestKern(unittest.TestCase):
    def test_demo_rechnet_und_markiert_den_kern(self):
        k = od.abschnitt_kern(demo=True)
        namen = {r["regel"]: r for r in k["regeln"]}
        self.assertTrue(namen["SMA 200 (SPY)"]["kern"])
        self.assertFalse(namen["SMA 200 (GLD)"]["kern"])
        self.assertEqual(k["regeln"][0]["regel"], "SMA 200 (SPY)")     # Kern zuerst
        self.assertEqual(k["min_tage"], 252)
        json.dumps(k, allow_nan=False)                                  # gueltiges JSON, kein NaN

    def test_ohne_stimmen_kein_internet(self):
        import schatten_auswerten as sa
        with tempfile.TemporaryDirectory() as t, \
                mock.patch.object(sa, "STIMMEN_DATEI", Path(t) / "regeln_stimmen.csv"):
            k = od.abschnitt_kern(demo=False)
        self.assertEqual(k["regeln"], [])
        self.assertIn("gibt es noch nicht", k["hinweise"][0])


class TestGesamt(MitOrdner):
    def test_lokal_auffrischen_laesst_kern_stehen(self):
        alt = {"erzeugt": "x", "demo": False, "abschnitte": {"kern": {"ok": True, "daten": {"regeln": ["alt"]}}}}
        neu = od.lokal_auffrischen(alt)
        self.assertEqual(neu["abschnitte"]["kern"]["daten"]["regeln"], ["alt"])
        self.assertEqual(set(neu["abschnitte"]), {"kern", "heute", "paper", "studien", "ideen"})
        self.assertFalse(neu["abschnitte"]["studien"]["ok"])          # studien.json fehlt hier: Fehler, kein Absturz


if __name__ == "__main__":
    unittest.main()
