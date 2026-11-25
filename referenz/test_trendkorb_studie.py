"""
Tests der Studie "Trend-Korb gegen gehaltenen Korb" (referenz/trendkorb_studie.py).

Start (aus trading_ki, mit aktivierter .venv):  python -m unittest referenz.test_trendkorb_studie

Alles hier rechnet mit KUENSTLICHEN Kursen und schreibt nur in einen Ordner auf Zeit. Die Tests pruefen vor allem
das, was in HYPOTHESEN.md versprochen ist: dieselben Werte wie dort, nichts aus dem Holdout, Abbruch vor dem Rechnen,
wenn die Kurse nicht passen, und dass bekannte Antworten herauskommen (ohne Trend kein Vorteil, mit Trend einer).
"""
from __future__ import annotations

import contextlib
import datetime as dt
import functools
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import laufzettel
import trendkorb as tk
import validierung as v
from ereignisse import kalender
from referenz import trendkorb_studie as ts

SCHNELL = {"durchlaeufe": 20, "seed": 0}          # Zufalls-Timing in den Ablauf-Tests kurz halten


def mit_holdout_muell(roh: dict[str, pd.DataFrame], doppelt: bool = True) -> dict[str, pd.DataFrame]:
    """Haengt an jede Tabelle Zeilen ab dem 05.07.2022 mit Unsinn an: fehlende, negative und riesige Kurse und
    (doppelt=True) einen doppelten Tag. Nichts davon darf das Ergebnis aendern oder einen Abbruch ausloesen."""
    tage = kalender.handelstage(ts.HOLDOUT_AB, "2026-11-20")
    rng = np.random.default_rng(5)
    aus = {}
    for t, tab in roh.items():
        werte = rng.choice([np.nan, -3.0, 0.0, 1e9, 7.0], size=(len(tage), 3))
        muell = pd.DataFrame({"Open": werte[:, 0], "Close": werte[:, 1], "Adj Close": werte[:, 2]}, index=tage)
        for spalte in tab.columns:
            if spalte not in muell:
                muell[spalte] = 0.0
        muell = muell[tab.columns]
        if doppelt:
            muell = pd.concat([muell, muell.iloc[[3]]])
        muell.index.name = tab.index.name
        aus[t] = pd.concat([tab, muell])
    return aus


def herkunft_yahoo() -> dict:
    return {t: {"adresse": "yahoo", "abruf_utc": "2026-11-20T21:00:00Z", "sha256": "x" * 64} for t in ts.MAERKTE}


def zahlen_ohne_kurven(e: dict) -> str:
    return json.dumps(ts._json({k: w for k, w in e.items() if k != "kurven"}), sort_keys=True)


class TestFestgelegt(unittest.TestCase):
    def test_werte_passen_zu_hypothesen(self):
        import regeln as rg
        text = (ts.PROJEKT / "HYPOTHESEN.md").read_text(encoding="utf-8")
        eintrag = text.split(f"## {ts.STUDIE}")[1].split("\n## ")[0]
        h = rg.hypothesen_laden()[ts.STUDIE]
        self.assertTrue(h["vorab"] and h["vollstaendig"])
        for stelle in ["21.11.2026", 'kurse_aus_archiv(markt, "2026-11-21")', "05.07.2022", "06.02.2006",
                       "04.07.2022", "01.07.2022", "mehr als 20 Handelstage", "nicht von Yahoo", "Adj Close",
                       "mit 200 Tagen", "70 % gehaltener Korb und 30 % Cash", "nächsten Handelstags", "0,12 %",
                       "feste Gebühr von 1 je Order bei einem Konto von 10.000", "Cash bringt 0 % Zins",
                       "vom 261. gemeinsamen Kurstag", "20.02.2007 bis 01.07.2022", "3870 Messtage",
                       "vorteil_gegen(trend, halten, durchlaeufe=2000, block=20, seed=0)",
                       "p-Wert ist 0,05 oder größer", "weniger als 2520 Messtagen", "um mehr als 25 %",
                       "durchlaeufe=300, seed=0", "KostenModell().mal(2)", "erster Messtag bis 31.12.2011",
                       "01.01.2012 bis 31.12.2016", "01.01.2017 bis letzter Messtag", "Diese Studie ist keine zweite Tür"]:
            self.assertIn(stelle, eintrag, stelle)
        for t in ts.MAERKTE:
            self.assertIn(t, eintrag, t)
        self.assertEqual((ts.HOLDOUT_AB, ts.KURSSTAND, ts.QUELLE, ts.PRUEF_VON, ts.PRUEF_BIS, ts.KALENDER_BIS),
                         ("2022-07-05", "2026-11-21", "yahoo", "2006-02-06", "2022-07-04", "2022-07-01"))
        self.assertEqual((ts.MAX_FEHLTAGE, ts.MISCHUNG, ts.ALPHA, ts.MIN_TAGE, ts.VOLA_GRENZE, ts.VORLAUF),
                         (20, 0.70, 0.05, 2520, 0.25, 260))
        self.assertEqual(ts.BOOTSTRAP, {"durchlaeufe": 2000, "block": 20, "seed": 0})
        self.assertEqual(ts.ZUFALL, {"durchlaeufe": 300, "seed": 0})
        self.assertEqual(ts.PARAMS, {"sma": 200})
        self.assertEqual(ts.MAERKTE, ["SPY", "IWM", "EFA", "EEM", "VNQ", "IEF", "TLT", "LQD", "GLD", "DBC"])
        self.assertEqual([(a, b) for _, a, b in ts.TEILZEITEN],
                         [(None, "2011-12-31"), ("2012-01-01", "2016-12-31"), ("2017-01-01", None)])
        satz, fix, konto = ts.kosten_werte()
        self.assertAlmostEqual(satz, 0.0012, places=12)
        self.assertEqual((fix, konto), (1.0, 10_000))

    def test_erwartetes_messfenster_aus_dem_kalender(self):
        tage = kalender.handelstage(ts.PRUEF_VON, ts.KALENDER_BIS)
        fenster = tage[ts.VORLAUF:]
        self.assertEqual((str(fenster[0].date()), str(fenster[-1].date()), len(fenster)),
                         (ts.ERWARTET["von"], ts.ERWARTET["bis"], ts.ERWARTET["tage"]))

    def test_urteil(self):
        self.assertEqual(ts.urteil(0.5, 0.0, 2519)["art"], "kein Urteil")
        self.assertEqual(ts.urteil(0.1, 0.01, 2520)["art"], "nicht widerlegt")
        self.assertEqual(ts.urteil(0.1, 0.0, 3870)["art"], "nicht widerlegt")       # p kann genau 0 sein
        self.assertEqual(ts.urteil(0.1, 0.05, 3870)["art"], "widerlegt")
        self.assertEqual(ts.urteil(0.0, 0.0, 3870)["art"], "widerlegt")
        self.assertEqual(ts.urteil(-0.2, 0.9, 3870)["art"], "widerlegt")
        self.assertEqual(ts.urteil(float("nan"), 0.0, 3870)["art"], "kein Urteil")


class TestPruefen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.roh = ts.kurse_kuenstlich(saat=3)

    def kopie(self) -> dict[str, pd.DataFrame]:
        return {t: tab.copy() for t, tab in self.roh.items()}

    def abbruch(self, roh, herkunft=None) -> str:
        with self.assertRaises(ts.StudienAbbruch) as ctx:
            ts.pruefen_und_bereinigen(roh, herkunft)
        return str(ctx.exception)

    def test_saubere_kurse_gehen_durch(self):
        kurse, befund = ts.pruefen_und_bereinigen(self.kopie(), herkunft_yahoo())
        self.assertEqual(befund["fehlen"], [])
        self.assertEqual(befund["gemeinsame_tage"], befund["nyse_tage"])
        index = kurse["SPY"].index
        self.assertEqual(index[0], pd.Timestamp(tk.START))
        self.assertLess(index[-1], pd.Timestamp(ts.HOLDOUT_AB))
        for t in ts.MAERKTE:
            self.assertEqual(list(kurse[t].columns), ["Open", "Close"])
            self.assertTrue(kurse[t].index.equals(index))
            # bereinigt: Close = Adj Close, Open mit demselben Faktor
            roh = self.roh[t].loc[index]
            self.assertTrue(np.allclose(kurse[t]["Close"], roh["Adj Close"]))
            self.assertTrue(np.allclose(kurse[t]["Open"], roh["Open"] * roh["Adj Close"] / roh["Close"]))

    def test_nicht_yahoo(self):
        herkunft = herkunft_yahoo()
        herkunft["GLD"]["adresse"] = "stooq"
        self.assertIn("GLD: Der Abruf stammt nicht von Yahoo (Quelle: stooq)", self.abbruch(self.kopie(), herkunft))
        herkunft["GLD"] = {}
        self.assertIn("Quelle: unbekannt", self.abbruch(self.kopie(), herkunft))

    def test_spalte_fehlt_und_markt_fehlt(self):
        roh = self.kopie()
        roh["EEM"] = roh["EEM"].drop(columns=["Adj Close"])
        del roh["DBC"]
        text = self.abbruch(roh)
        self.assertIn("EEM: Spalte Adj Close fehlt", text)
        self.assertIn("DBC: keine Kurse", text)

    def test_schlechte_werte_nur_an_genutzten_tagen(self):
        for spalte, wert, tag in (("Adj Close", np.nan, "2010-03-01"), ("Close", 0.0, "2022-07-01"),
                                  ("Open", -1.0, "2006-02-06")):
            roh = self.kopie()
            roh["SPY"].loc[tag, spalte] = wert
            self.assertIn(f"SPY: {spalte} fehlt oder ist nicht größer als null an 1 Tagen (zum Beispiel {tag})",
                          self.abbruch(roh), (spalte, tag))
        roh = self.kopie()
        roh["SPY"].loc["1999-03-01", "Adj Close"] = np.nan            # vor dem 06.02.2006: zaehlt nicht
        roh["SPY"].loc["2005-03-01", "Close"] = -5.0
        ts.pruefen_und_bereinigen(roh, None)

    def test_zu_viele_fehlende_handelstage(self):
        tage = self.roh["VNQ"].loc["2015-01-01":"2016-12-31"].index
        roh = self.kopie()
        roh["VNQ"] = roh["VNQ"].drop(tage[:21])
        self.assertIn("fehlen 21 Handelstage der NYSE als gemeinsamer Kurstag (erlaubt sind 20)", self.abbruch(roh))
        roh = self.kopie()
        roh["VNQ"] = roh["VNQ"].drop(tage[:20])
        _, befund = ts.pruefen_und_bereinigen(roh, None)
        self.assertEqual(len(befund["fehlen"]), 20)

    def test_doppelter_tag_vor_dem_holdout(self):
        roh = self.kopie()
        roh["IEF"] = pd.concat([roh["IEF"], roh["IEF"].loc[["2012-05-01"]]])
        self.assertIn("IEF: Die Kurstabelle hat doppelte Tage", self.abbruch(roh))

    def test_holdout_muell_wird_vor_jeder_pruefung_abgeschnitten(self):
        roh = {t: ts.vor_dem_holdout(tab) for t, tab in mit_holdout_muell(self.kopie()).items()}
        for tab in roh.values():
            self.assertLess(tab.index.max(), pd.Timestamp(ts.HOLDOUT_AB))
        kurse, _ = ts.pruefen_und_bereinigen(roh, herkunft_yahoo())
        sauber, _ = ts.pruefen_und_bereinigen(self.kopie(), herkunft_yahoo())
        for t in ts.MAERKTE:
            pd.testing.assert_frame_equal(kurse[t], sauber[t])
        # auch mit Zeitzone und Uhrzeit im Index (wie Yahoo manchmal liefert)
        mit_zone = self.kopie()["SPY"]
        mit_zone.index = mit_zone.index.tz_localize("America/New_York") + pd.Timedelta(hours=9, minutes=30)
        mit_zone = mit_holdout_muell({"SPY": mit_zone.tz_localize(None)}, doppelt=False)["SPY"]
        mit_zone.index = mit_zone.index.tz_localize("America/New_York")
        geschnitten = ts.vor_dem_holdout(mit_zone)
        self.assertEqual(geschnitten.index.max().date(), dt.date(2022, 7, 1))


class TestRechnen(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kurse, _ = ts.pruefen_und_bereinigen(ts.kurse_kuenstlich(saat=11), None)
        cls.e = ts.rechnen(cls.kurse)

    def test_ohne_trend_kein_belegter_vorteil(self):
        h = self.e["haupt"]
        self.assertNotEqual(self.e["urteil"]["art"], "nicht widerlegt", h)
        self.assertTrue(h["unterschied"] <= 0 or h["p"] >= 0.05, h)

    def test_mit_trend_ein_klarer_vorteil(self):
        kurse, _ = ts.pruefen_und_bereinigen(ts.kurse_kuenstlich(saat=11, trend=0.3), None)
        with mock.patch.object(ts, "ZUFALL", SCHNELL):
            e = ts.rechnen(kurse)
        self.assertEqual(e["urteil"]["art"], "nicht widerlegt", e["haupt"])
        self.assertGreater(e["haupt"]["unterschied"], 0.3)
        self.assertLess(e["haupt"]["p"], 0.01)

    def test_hauptzahl_ist_vorteil_gegen(self):
        index = self.kurse["SPY"].index
        fenster = index[ts.VORLAUF:]
        kosten = v.KostenModell()
        r_t = v.simuliere(self.kurse, tk.strategie(self.kurse, ts.PARAMS), kosten, "open").renditen.loc[fenster]
        r_h = v.simuliere(self.kurse, tk.korb_halten(self.kurse), kosten, "open").renditen.loc[fenster]
        sig = v.vorteil_gegen(r_t, r_h, 2000, 20, 0)
        h = self.e["haupt"]
        self.assertEqual((h["unterschied"], h["p"]), (float(sig.sharpe_jahr), float(sig.p_wert)))
        self.assertAlmostEqual(h["sharpe_trend"] - h["sharpe_halten"], h["unterschied"], places=12)
        # doppelte Kosten und Teilzeiten rechnen mit derselben Formel
        self.assertAlmostEqual(ts.sharpe_wie_hauptzahl(r_t), h["sharpe_trend"], places=12)
        teil = r_t.loc["2012-01-01":"2016-12-31"]
        self.assertAlmostEqual(self.e["teilzeiten"][1]["sharpe_trend"], ts.sharpe_wie_hauptzahl(teil), places=12)

    def test_messfenster_und_orders(self):
        f = self.e["fenster"]
        self.assertEqual((f["von"], f["bis"], f["tage"]), (ts.ERWARTET["von"], ts.ERWARTET["bis"], ts.ERWARTET["tage"]))
        self.assertLess(pd.Timestamp(f["bis"]), pd.Timestamp(ts.HOLDOUT_AB))
        k = self.e["koerbe"]
        self.assertEqual((k["halten"]["orders"], k["mischung"]["orders"]), (0, 0))   # Kaeufe liegen vor dem Fenster
        self.assertGreater(k["trend"]["orders"], 0)
        self.assertEqual(k["halten"]["kosten_jahr"], 0.0)
        self.assertGreater(k["trend"]["kosten_jahr"], 0.0)
        self.assertEqual(sum(t["tage"] for t in self.e["teilzeiten"]), f["tage"])
        inv = k["trend"]["investiert"]
        self.assertAlmostEqual(inv["ganz"] + inv["teilweise"] + inv["gar_nicht"], 1.0, places=12)
        self.assertTrue(0 < inv["mittel"] < 1)

    def test_mischung_haelt_die_gekauften_stuecke_und_cash(self):
        k, m = self.e["koerbe"], self.e["mischung"]
        kosten = v.KostenModell()
        einsatz = kosten.konto * ts.MISCHUNG
        betrag = einsatz / len(ts.MAERKTE)
        cash = kosten.konto - einsatz * (1 + kosten.satz()) - len(ts.MAERKTE) * kosten.gebuehr_fix
        wert = cash + sum(betrag * self.kurse[t].Close / self.kurse[t].Open.iloc[1] for t in ts.MAERKTE)
        renditen = wert.pct_change().iloc[ts.VORLAUF:]
        self.assertAlmostEqual(k["mischung"]["sharpe"], renditen.mean() / renditen.std() * np.sqrt(252), places=10)
        self.assertAlmostEqual(k["mischung"]["schwankung"], renditen.std() * np.sqrt(252), places=10)
        self.assertAlmostEqual(m["vola_verhaeltnis"], k["mischung"]["schwankung"] / k["trend"]["schwankung"])
        self.assertEqual(m["aehnlich"], abs(m["vola_verhaeltnis"] - 1) <= 0.25)
        self.assertAlmostEqual(self.e["doppelt"]["sharpe_halten"], self.e["haupt"]["sharpe_halten"], places=12)
        self.assertLess(self.e["doppelt"]["sharpe_trend"], self.e["haupt"]["sharpe_trend"])

    def test_holdout_aendert_nichts(self):
        roh = mit_holdout_muell(ts.kurse_kuenstlich(saat=11), doppelt=True)
        kurse, _ = ts.pruefen_und_bereinigen({t: ts.vor_dem_holdout(tab) for t, tab in roh.items()}, None)
        self.assertEqual(zahlen_ohne_kurven(ts.rechnen(kurse)), zahlen_ohne_kurven(self.e))
        self.assertLess(max(k.index.max() for k in self.e["kurven"].values()), pd.Timestamp(ts.HOLDOUT_AB))
        # Schutz in rechnen(): Kurse ab dem Holdout duerfen gar nicht erst ankommen
        tag = pd.Timestamp(ts.HOLDOUT_AB)
        mit = {t: pd.concat([k, k.iloc[[-1]].set_axis([tag])]) for t, k in self.kurse.items()}
        with self.assertRaises(ts.StudienAbbruch):
            ts.rechnen(mit)

    def test_zu_kurzes_fenster(self):
        kurz = {t: k.iloc[:ts.VORLAUF + 1] for t, k in self.kurse.items()}
        with self.assertRaises(ts.StudienAbbruch):
            ts.rechnen(kurz)
        e = ts.urteil(0.5, 0.0, 300)
        self.assertEqual(e["art"], "kein Urteil")


def archiv_anlegen(ordner: Path, saat: int = 7) -> None:
    """Ein Kursarchiv wie in echtdaten/: je Markt ein Yahoo-Abruf vom 20.11.2026 (mit Unsinn ab dem Holdout) und ein
    spaeterer Abruf vom 22.11.2026, der die Studie abbrechen liesse, wenn sie ihn naehme."""
    from echtdaten import archiv
    gut = mit_holdout_muell(ts.kurse_kuenstlich(saat=saat))
    schlecht = ts.kurse_kuenstlich(saat=saat + 1)
    for t in ts.MAERKTE:
        for tab, zeit in ((gut[t], dt.datetime(2026, 11, 20, 21, 0, tzinfo=dt.timezone.utc)),
                          (schlecht[t].assign(Close=-1.0), dt.datetime(2026, 11, 22, 8, 0, tzinfo=dt.timezone.utc))):
            inhalt = tab.to_csv(lineterminator="\n").encode("utf-8")
            archiv.ablegen("kurse", t, inhalt, "csv", adresse="yahoo", ordner=ordner, zeit=zeit,
                           abdruck=archiv.abdruck_tabelle(tab))


class TestAblauf(unittest.TestCase):
    def lauf(self, d: Path, *args, archiv_ordner: Path | None = None) -> tuple[int, str]:
        echt = functools.partial(ts.kurse_echt, archiv_ordner)
        with mock.patch.object(ts, "kurse_echt", echt), mock.patch.object(ts, "LAUFZETTEL", d / "lz.jsonl"), \
                mock.patch.object(ts, "LAUFZETTEL_DEMO", d / "lz_demo.jsonl"), \
                mock.patch.object(ts, "ARCHIV", d / "kurse_archiv"), mock.patch.object(ts, "ZUFALL", SCHNELL), \
                mock.patch.object(ts, "ERGEBNISSE", d / "repo_ergebnisse"), \
                contextlib.redirect_stdout(io.StringIO()) as aus:
            rc = ts.main([*args, "--ausgabe", str(d / "aus")])
        return rc, aus.getvalue()

    def test_demo_schreibt_nur_in_den_ordner_auf_zeit(self):
        echte = [ts.LAUFZETTEL, ts.LAUFZETTEL_DEMO, ts.ARCHIV]
        vorher = [(p.exists(), p.stat().st_mtime if p.exists() else None) for p in echte]
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            rc, text = self.lauf(d, "--demo")
            self.assertEqual(rc, 0, text)
            self.assertIn("KÜNSTLICHE KURSE", text)
            namen = sorted(p.name for p in (d / "aus").iterdir())
            self.assertEqual(namen, ["trendkorb_demo.json", "trendkorb_demo.md", "trendkorb_demo.png"])
            md = (d / "aus" / "trendkorb_demo.md").read_text(encoding="utf-8")
            self.assertIn("**KÜNSTLICHE KURSE. Dieser Bericht zeigt nur, dass das Programm läuft.", md)
            self.assertIn("Entscheidend: nichts, es sind künstliche Kurse.", md)
            self.assertNotIn("Weicht ab", md)
            zettel = [json.loads(z) for z in (d / "lz_demo.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertEqual([z["art"] for z in zettel], [laufzettel.START, laufzettel.ENDE])
            self.assertTrue(zettel[0]["kuenstlich"])
            self.assertFalse((d / "lz.jsonl").exists())
            self.assertFalse((d / "kurse_archiv").exists())
            j = json.loads((d / "aus" / "trendkorb_demo.json").read_text(encoding="utf-8"))
            self.assertTrue(j["kuenstlich"])
            self.assertNotIn("kurven", j)
        self.assertEqual(vorher, [(p.exists(), p.stat().st_mtime if p.exists() else None) for p in echte])

    def test_echter_weg_versuche_und_nachrechnen(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archiv_anlegen(d / "echt")
            roh, herkunft = ts.kurse_echt(d / "echt")
            self.assertTrue(all(h["abruf_utc"].startswith("2026-11-20") and h["adresse"] == "yahoo"
                                for h in herkunft.values()))
            self.assertTrue(all(tab.index.max() < pd.Timestamp(ts.HOLDOUT_AB) for tab in roh.values()))
            rc1, text1 = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc1, 0, text1)
            laeufe = list(laufzettel.lese(d / "lz.jsonl"))
            self.assertEqual(len(laeufe), 1)
            erster = laeufe[0]
            md1 = (d / "aus" / f"trendkorb_{erster}.md").read_text(encoding="utf-8")
            self.assertIn("Dies ist der erste vollständige Lauf mit echten Kursen. Er entscheidet.", md1)
            self.assertIn("2026-11-20 21:00", md1)
            self.assertNotIn("KÜNSTLICH", md1)
            self.assertTrue(any((d / "kurse_archiv").iterdir()))
            # zweiter Lauf, gleiche Fassung: zaehlt nicht als neuer Versuch, entscheidend bleibt der erste
            rc2, text2 = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc2, 0, text2)
            zweiter = list(laufzettel.lese(d / "lz.jsonl"))[1]
            md2 = (d / "aus" / f"trendkorb_{zweiter}.md").read_text(encoding="utf-8")
            self.assertIn("Fassung 1 von 1", md2)
            self.assertIn(f"Entscheidend bleibt der erste vollständige Lauf {erster}", md2)
            self.assertIn(f"Verglichen mit dem Lauf {erster}: nichts geändert.", md2)
            # nachrechnen mit den eingefrorenen Kursen: gleiche Hauptzahl
            rc3, text3 = self.lauf(d, "--kurse-von", erster, archiv_ordner=d / "echt")
            self.assertEqual(rc3, 0, text3)
            self.assertIn("Nachgerechnet: Gleich.", text3)
            dritter = list(laufzettel.lese(d / "lz.jsonl"))[2]
            j1 = json.loads((d / "aus" / f"trendkorb_{erster}.json").read_text(encoding="utf-8"))
            j3 = json.loads((d / "aus" / f"trendkorb_{dritter}.json").read_text(encoding="utf-8"))
            self.assertEqual(j1["haupt"], j3["haupt"])
            self.assertEqual((j1["studie_name"], j1["kuenstlich"], Path(j1["datei"]).name),
                             (ts.STUDIE, False, f"trendkorb_{erster}.md"))
            self.assertEqual(laufzettel.lese(d / "lz.jsonl")[erster]["start"]["ausgabe"], str((d / "aus").resolve()))
            self.assertEqual(j1["koerbe"], j3["koerbe"])
            # andere Mischung: neuer Versuch, und das steht im Bericht
            with mock.patch.object(ts, "MISCHUNG", 0.6):
                rc4, text4 = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc4, 0, text4)
            self.assertIn("Fassung 2 von 2", text4)
            self.assertIn("Mischung geändert", text4)
            vierter = list(laufzettel.lese(d / "lz.jsonl"))[3]
            md4 = (d / "aus" / f"trendkorb_{vierter}.md").read_text(encoding="utf-8")
            self.assertIn(f"Entscheidend bleibt der erste vollständige Lauf {erster}", md4)

    def test_abbruch_ohne_laufzettel(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archiv_anlegen(d / "echt")
            with mock.patch.object(ts, "KURSSTAND", "2026-11-23"):         # nimmt den schlechten Abruf
                rc, text = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc, 2, text)
            self.assertIn("Close fehlt oder ist nicht größer als null", text)
            self.assertIn("Nichts gerechnet, kein Laufzettel, kein Versuch.", text)
            self.assertFalse((d / "lz.jsonl").exists())
            self.assertFalse((d / "aus").exists())
            rc, text = self.lauf(d, archiv_ordner=d / "leer")
            self.assertEqual(rc, 2, text)
            self.assertIn("SPY: Im Archiv von echtdaten/ gibt es keinen Abruf bis einschließlich 21.11.2026", text)
            self.assertIn("Ein neuer Abruf hilft deshalb nicht", text)
            rc, text = self.lauf(d, "--kurse-von", "S999")
            self.assertEqual(rc, 2, text)
            self.assertIn("Den Laufzettel S999 gibt es", text)
            self.assertFalse((d / "lz.jsonl").exists())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ts.main(["--demo", "--kurse-von", "S1"]), 2)

    def test_ohne_laufzettel_wird_nicht_gerechnet(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archiv_anlegen(d / "echt")
            (d / "gesperrt").write_text("eine Datei, kein Ordner")
            echt = functools.partial(ts.kurse_echt, d / "echt")
            with mock.patch.object(ts, "kurse_echt", echt), \
                    mock.patch.object(ts, "LAUFZETTEL", d / "gesperrt" / "lz.jsonl"), \
                    mock.patch.object(ts, "ARCHIV", d / "kurse_archiv"), \
                    mock.patch.object(ts, "ERGEBNISSE", d / "repo_ergebnisse"), \
                    contextlib.redirect_stdout(io.StringIO()) as aus:
                rc = ts.main(["--ausgabe", str(d / "aus")])
            self.assertEqual(rc, 2, aus.getvalue())
            self.assertIn("Der Laufzettel ließ sich nicht schreiben", aus.getvalue())
            self.assertIn("Nichts gerechnet, kein Versuch.", aus.getvalue())
            self.assertFalse((d / "aus").exists())

    def test_ergebnis_eintrag_fehlt_erster_lauf_bleibt_entscheidend(self):
        import auftragsbuch as ab
        original = ab.Auftragsbuch.schreibe

        def ende_gesperrt(buch, art, **felder):
            if art == laufzettel.ENDE:
                buch.nicht_geschrieben.append("PermissionError: gerade gesperrt")
                return {}
            return original(buch, art, **felder)

        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archiv_anlegen(d / "echt")
            with mock.patch.object(ab.Auftragsbuch, "schreibe", ende_gesperrt):
                rc1, text1 = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc1, 0, text1)
            self.assertIn("Er gilt trotzdem als vollständig", text1)
            laeufe = laufzettel.lese(d / "lz.jsonl")
            erster = list(laeufe)[0]
            self.assertIsNone(laeufe[erster]["ende"])
            md1 = (d / "aus" / f"trendkorb_{erster}.md").read_text(encoding="utf-8")
            self.assertIn("Er entscheidet.", md1)
            self.assertIn("## Hinweis nach dem Lauf", md1)
            j1 = json.loads((d / "aus" / f"trendkorb_{erster}.json").read_text(encoding="utf-8"))
            with mock.patch.object(ts, "MISCHUNG", 0.6):
                rc2, text2 = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc2, 0, text2)
            zweiter = list(laufzettel.lese(d / "lz.jsonl"))[1]
            md2 = (d / "aus" / f"trendkorb_{zweiter}.md").read_text(encoding="utf-8")
            self.assertIn(f"Entscheidend bleibt der erste vollständige Lauf {erster} ({j1['urteil']['text']})", md2)
            self.assertNotIn("Er entscheidet.", md2)
            self.assertNotIn("Ohne Ergebnis abgebrochen", md2)
            with mock.patch.object(ab.Auftragsbuch, "schreibe", ende_gesperrt):
                rc3, text3 = self.lauf(d, "--demo")
                rc4, text4 = self.lauf(d, "--kurse-von", erster)
            self.assertEqual((rc3, rc4), (0, 0), text3 + text4)
            self.assertIn("Das ist ein Probelauf, er zählt nie. Es ist nichts zu tun.", text3)
            self.assertIn("Dieser Lauf rechnet nur nach und entscheidet nichts. Es ist nichts zu tun.", text4)
            self.assertNotIn("vollständig", text3 + text4)
            self.assertIn("Nachgerechnet: Gleich.", text4)          # Vergleich ueber die Zahlen des ersten Laufs

    def test_laufzettel_verloren_erster_lauf_bleibt_entscheidend(self):
        """Ging laufzettel_studien.jsonl verloren (Umzug ohne die Datei), entscheidet weiter der erste Lauf, denn seine
        Zahlen liegen noch im Ergebnisordner (im Repo)."""
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archiv_anlegen(d / "echt")
            rc1, text1 = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc1, 0, text1)
            erster = list(laufzettel.lese(d / "lz.jsonl"))[0]
            (d / "lz.jsonl").unlink()
            with mock.patch.object(ts, "MISCHUNG", 0.6):                 # andere Fassung: neuer Versuch
                rc2, text2 = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc2, 0, text2)
            self.assertIn(f"Versuch: Fassung 2 von 2, geändert gegenüber {erster}: Mischung geändert", text2)
            zweiter = list(laufzettel.lese(d / "lz.jsonl"))[0]
            md2 = (d / "aus" / f"trendkorb_{zweiter}.md").read_text(encoding="utf-8")
            self.assertIn(f"Entscheidend bleibt der erste vollständige Lauf {erster}", md2)
            self.assertIn(f"Ergebnisse früherer Läufe, die im Laufzettel fehlen (zählen bei der Frage, welcher Lauf "
                          f"entscheidet): {erster}.", md2)
            self.assertNotIn("Er entscheidet.", md2)
            # Probelaeufe und Nachrechnungen in demselben Ordner zaehlen dabei nicht
            gefunden = ts.ergebnisse_ohne_zettel({}, [d / "aus"])
            self.assertEqual(sorted(gefunden), sorted([erster, zweiter]))

    def test_weitere_abbrueche(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archiv_anlegen(d / "echt")
            # eine Archivdatei nach dem Abruf veraendert: Pruefsumme passt nicht
            from echtdaten import archiv
            eintrag = archiv.stand_bis("kurse", "GLD", ts.KURSSTAND, d / "echt")
            import gzip
            (d / "echt" / eintrag["datei"]).write_bytes(gzip.compress(b"Date,Open\n2010-01-04,1\n"))
            rc, text = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc, 2, text)
            self.assertIn("GLD: Der Abruf im Archiv lässt sich nicht lesen", text)
            self.assertFalse((d / "lz.jsonl").exists())
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            archiv_anlegen(d / "echt")
            rc, text = self.lauf(d, archiv_ordner=d / "echt")
            self.assertEqual(rc, 0, text)
            erster = list(laufzettel.lese(d / "lz.jsonl"))[0]
            # eingefrorene Kurse weg
            start = laufzettel.lese(d / "lz.jsonl")[erster]["start"]
            tlt = start["regeln"][ts.STUDIE]["daten"]["TLT"]
            (d / "kurse_archiv" / tlt["datei"]).unlink()
            rc, text = self.lauf(d, "--kurse-von", erster)
            self.assertEqual(rc, 2, text)
            self.assertIn(f"Die Kurse von TLT aus {erster} sind nicht mehr da", text)
            # ein Lauf einer anderen Studie und ein Lauf ohne Kurse eines Marktes
            fremd = laufzettel.neu(d / "lz.jsonl", vorsatz="S", studie="Studie: Öl-Angebotsschocks")
            ohne = laufzettel.neu(d / "lz.jsonl", vorsatz="S", studie=ts.STUDIE,
                                  regeln={ts.STUDIE: {"daten": {"SPY": start["regeln"][ts.STUDIE]["daten"]["SPY"]}}})
            rc, text = self.lauf(d, "--kurse-von", fremd.lauf_id)
            self.assertIn("gehört nicht zu dieser Studie", text)
            rc, text = self.lauf(d, "--kurse-von", ohne.lauf_id)
            self.assertIn(f"Im Laufzettel {ohne.lauf_id} fehlen die Kurse von IWM", text)
        kaputt = ImportError("cannot import name 'quellen'")
        with mock.patch.dict(sys.modules, {"echtdaten": None}), mock.patch("builtins.__import__", side_effect=kaputt):
            with self.assertRaises(ts.StudienAbbruch) as ctx:
                ts.kurse_echt()
        self.assertIn("echtdaten/ lässt sich nicht laden", str(ctx.exception))

    def test_fehlendes_paket_und_fehlender_ordner(self):
        fehlt = ModuleNotFoundError("No module named 'yfinance'", name="yfinance")
        with mock.patch.dict(sys.modules, {"echtdaten": None}), mock.patch("builtins.__import__", side_effect=fehlt):
            with self.assertRaises(ts.StudienAbbruch) as ctx:
                ts.kurse_echt()
        self.assertIn("python -m pip install yfinance", str(ctx.exception))
        with mock.patch.dict(sys.modules, {"echtdaten": None}):
            with self.assertRaises(ts.StudienAbbruch) as ctx:
                ts.kurse_echt()
        self.assertIn("Der Ordner echtdaten/ fehlt", str(ctx.exception))
        self.assertNotIn("echtdaten.starten", str(ctx.exception))


class TestVersuche(unittest.TestCase):
    def test_entscheidend_ist_der_erste_vollstaendige_echte_lauf(self):
        basis = {"studie": ts.STUDIE, "kursstand": "k1", "code_studie": "c1", "kosten": [0.0012, 1.0, 10000],
                 "mischung": 0.7}
        frueher = {
            "S1": {"start": {**basis, "lauf_id": "S1", "kuenstlich": True}, "ende": {"urteil": {"text": "demo"}}},
            "S2": {"start": {**basis, "lauf_id": "S2"}, "ende": None},                         # abgebrochen
            "S3": {"start": {**basis, "lauf_id": "S3", "kurse_von": "S9"}, "ende": {"urteil": {"text": "nach"}}},
            "S4": {"start": {**basis, "lauf_id": "S4"}, "ende": {"urteil": {"text": "widerlegt: x"},
                                                                 "haupt": {"unterschied": 0.1, "p": 0.2}}},
            "S5": {"start": {**basis, "lauf_id": "S5", "kursstand": "k2"},
                   "ende": {"urteil": {"text": "nicht widerlegt: y"}}},
            "X1": {"start": {"studie": "andere Studie", "lauf_id": "X1"}, "ende": {"urteil": {}}},
        }
        jetzt = {**basis, "code_studie": "c2"}
        e = ts.versuche(frueher, jetzt)
        self.assertEqual(e["entscheidend"], {"lauf": "S4", "urteil": "widerlegt: x", "quelle": "Laufzettel",
                                             "haupt": {"unterschied": 0.1, "p": 0.2}})
        self.assertEqual((e["versuche"], e["fassung_nr"]), (3, 3))       # k1/c1, k2/c1, k1/c2
        self.assertEqual(e["vorher"], "S5")
        self.assertEqual(sorted(e["aenderungen"]),
                         ["Code der Studie (referenz/, trendkorb.py, validierung.py, ereignisse/auswertung.py, "
                          "ereignisse/kalender.py) geändert", "Kursstand geändert"])
        self.assertEqual(e["unvollstaendig"], ["S2"])
        e = ts.versuche(frueher, basis, bezug="S4")
        self.assertEqual((e["versuche"], e["fassung_nr"], e["aenderungen"]), (2, 1, []))
        self.assertEqual(e["vorher_haupt"], {"unterschied": 0.1, "p": 0.2})
        # Ein Lauf ohne Ergebnis-Eintrag ist vollstaendig, wenn seine Zahlen (.json) geschrieben sind
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "trendkorb_S2.json").write_text(json.dumps({"urteil": {"text": "nicht widerlegt: z"},
                                                                  "haupt": {"unterschied": 0.3, "p": 0.01}}),
                                                      encoding="utf-8")
            frueher["S2"]["start"]["ausgabe"] = d
            e = ts.versuche(frueher, jetzt)
            self.assertEqual(e["entscheidend"], {"lauf": "S2", "urteil": "nicht widerlegt: z", "quelle": "trendkorb_S2.json",
                                                 "haupt": {"unterschied": 0.3, "p": 0.01}})
            self.assertEqual(e["unvollstaendig"], [])
            self.assertEqual(ts.versuche(frueher, basis, bezug="S2")["vorher_haupt"], {"unterschied": 0.3, "p": 0.01})
        # Ausgabeordner im Laufzettel veraltet (Projekt umgezogen): Die Zahlen liegen in referenz/ergebnisse
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "trendkorb_S2.json").write_text(json.dumps({"urteil": {"text": "widerlegt: w"},
                                                                  "haupt": {"unterschied": 0.0, "p": 0.5}}),
                                                      encoding="utf-8")
            frueher["S2"]["start"]["ausgabe"] = "/gibt/es/nicht/mehr"
            with mock.patch.object(ts, "ERGEBNISSE", Path(d)):
                self.assertEqual(ts.versuche(frueher, jetzt)["entscheidend"]["lauf"], "S2")
            self.assertEqual(ts.versuche(frueher, jetzt)["entscheidend"]["lauf"], "S4")
            # eine .json ohne Urteil belegt nichts
            (Path(d) / "trendkorb_S2.json").write_text(json.dumps({"haupt": {}}), encoding="utf-8")
            with mock.patch.object(ts, "ERGEBNISSE", Path(d)):
                self.assertEqual(ts.versuche(frueher, jetzt)["entscheidend"]["lauf"], "S4")
        frueher["S2"]["start"].pop("ausgabe")
        # Ergebnisse ohne Laufzettel: Der zeitlich erste vollstaendige Lauf entscheidet
        frueh = {"S0": {"urteil": "widerlegt: frueh", "haupt": {}, "quelle": "trendkorb_S0.json"}}
        spaet = {"S9": {"urteil": "widerlegt: spaet", "haupt": {}, "quelle": "trendkorb_S9.json"}}
        self.assertEqual(ts.versuche(frueher, jetzt, ohne_zettel=frueh)["entscheidend"]["lauf"], "S0")
        e = ts.versuche(frueher, jetzt, ohne_zettel=spaet)
        self.assertEqual((e["entscheidend"]["lauf"], e["ohne_zettel"]), ("S4", ["S9"]))
        self.assertEqual((e["vorher"], e["fassung_unbekannt"], e["versuche"]), ("S9", ["S9"], 3))
        self.assertEqual(e["aenderungen"], ["Fassung dieses Laufs unbekannt (seine Zahlen nennen sie nicht)"])
        mit = {"S9": {**spaet["S9"], "fassung": {**basis, "mischung": 0.5}}}
        e = ts.versuche(frueher, jetzt, ohne_zettel=mit)
        self.assertEqual((e["vorher"], e["fassung_unbekannt"], e["versuche"], e["fassung_nr"]), ("S9", [], 4, 4))
        self.assertEqual(sorted(e["aenderungen"]), sorted(["Mischung geändert", "Code der Studie (referenz/, "
                                                           "trendkorb.py, validierung.py, ereignisse/auswertung.py, "
                                                           "ereignisse/kalender.py) geändert"]))
        self.assertEqual(ts._ausgabe_text(ts.PROJEKT / "referenz" / "ergebnisse"), "referenz/ergebnisse")
        self.assertEqual(ts._ordner("referenz/ergebnisse"), ts.PROJEKT / "referenz" / "ergebnisse")
        leer = ts.versuche({}, basis)
        self.assertEqual((leer["versuche"], leer["fassung_nr"], leer["entscheidend"], leer["vorher"]), (1, 1, None, None))

    def test_code_studie_umfasst_die_richtigen_dateien(self):
        with mock.patch.object(laufzettel, "code_abdruck", return_value={"referenz/trendkorb_studie.py": "a",
                                                                         "trendkorb.py": "b", "validierung.py": "c",
                                                                         "signale.py": "d"}):
            eins = ts.code_studie()
        with mock.patch.object(laufzettel, "code_abdruck", return_value={"referenz/trendkorb_studie.py": "a",
                                                                         "trendkorb.py": "b", "validierung.py": "c",
                                                                         "signale.py": "ANDERS"}):
            self.assertEqual(ts.code_studie(), eins)
        with mock.patch.object(laufzettel, "code_abdruck", return_value={"referenz/trendkorb_studie.py": "a",
                                                                         "trendkorb.py": "ANDERS", "validierung.py": "c"}):
            self.assertNotEqual(ts.code_studie(), eins)
        basis = {"referenz/trendkorb_studie.py": "a", "trendkorb.py": "b", "validierung.py": "c",
                 "ereignisse/auswertung.py": "e", "ereignisse/kalender.py": "f", "ereignisse/oel_studie.py": "g"}
        with mock.patch.object(laufzettel, "code_abdruck", return_value=basis):
            zwei = ts.code_studie()
        for datei in ("ereignisse/auswertung.py", "ereignisse/kalender.py", "referenz/neu.py"):
            with mock.patch.object(laufzettel, "code_abdruck", return_value={**basis, datei: "ANDERS"}):
                self.assertNotEqual(ts.code_studie(), zwei, datei)
        with mock.patch.object(laufzettel, "code_abdruck", return_value={**basis, "ereignisse/oel_studie.py": "X"}):
            self.assertEqual(ts.code_studie(), zwei)
        self.assertTrue(any(k.startswith("referenz/") for k in laufzettel.code_abdruck()))
        self.assertFalse(any(Path(k).name.startswith("test_") for k in laufzettel.code_abdruck()))


if __name__ == "__main__":
    unittest.main()
