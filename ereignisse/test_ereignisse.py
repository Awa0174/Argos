"""Tests fuer ereignisse/ (Kalender, Register, Auswertung, Oel-Studie). Nur kuenstliche Kurse.

Start: python -m unittest ereignisse.test_ereignisse
"""
from __future__ import annotations

import contextlib
import csv
import datetime as dt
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
from ereignisse import auswertung, kalender, kuenstlich, register

NY = "America/New_York"


def ny(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz=NY)


class TestKalender(unittest.TestCase):
    def test_handelstage_je_jahr(self):
        # Zahl der Handelstage der NYSE (mit 11.09.2001, Hurrikan Sandy und den Trauertagen)
        for jahr, soll in [(2000, 252), (2001, 248), (2004, 252), (2007, 251), (2008, 253), (2012, 250),
                           (2016, 252), (2018, 251), (2020, 253), (2022, 251), (2025, 250)]:
            self.assertEqual(len(kalender.handelstage(f"{jahr}-01-01", f"{jahr}-12-31")), soll, jahr)

    def test_feiertage_und_sonderschliessungen(self):
        geschlossen = ["2001-09-11", "2001-09-14", "2020-04-10", "2018-12-05", "2025-01-09", "2012-10-29",
                       "2012-10-30", "2022-06-20", "2021-07-05", "2010-12-24", "2007-01-02", "2016-01-18"]
        offen = ["2001-09-17", "2021-12-31", "2021-06-18", "2011-12-30", "2019-12-24", "2016-11-30"]
        for t in geschlossen:
            self.assertFalse(kalender.ist_handelstag(t), t)
        for t in offen:
            self.assertTrue(kalender.ist_handelstag(t), t)
        self.assertFalse(kalender.ist_handelstag("2016-11-26"))      # Samstag

    def test_kurze_tage_nach_nyse(self):
        # Verkuerzt laut NYSE-Kalender (exchange_calendars XNYS 4.13.3), darunter die Einzelfaelle 1997, 1999, 2003
        kurz = ["2018-11-23", "2018-12-24", "2019-07-03", "2002-07-05", "2008-07-03", "2013-07-03", "2017-07-03",
                "1997-12-26", "1999-12-31", "2003-12-26", "2021-11-26", "2025-07-03"]
        # Voll gehandelt: Tage neben dem 4. Juli ohne Fruehschluss, 26.12.2008 und 2014, Silvester sonst
        voll = ["2018-11-21", "2018-12-27", "2019-07-08", "2015-07-02", "2020-07-02", "2016-07-05", "2019-07-05",
                "2021-07-02", "2022-07-01", "2002-07-03", "2013-07-05", "2008-12-26", "2014-12-26", "2021-12-31",
                "2001-07-05"]
        for t in kurz:
            self.assertTrue(kalender.ist_kurzer_tag(t), t)
        for t in voll:
            self.assertFalse(kalender.ist_kurzer_tag(t), t)
        self.assertEqual(kalender.schluss("2018-12-24").hour, 13)
        self.assertEqual(kalender.schlusszeit("1992-11-27"), dt.time(14, 0))       # bis 1992 um 14:00
        self.assertEqual(kalender.schlusszeit("1991-12-24"), dt.time(14, 0))
        self.assertEqual(kalender.schlusszeit("1991-11-29"), dt.time(16, 0))       # Black Friday erst ab 1992
        self.assertEqual(kalender.annahmeschluss("2003-12-26").strftime("%H:%M"), "12:50")
        # Vor 1993 schlossen verkuerzte Tage um 14:00, die Annahme gilt trotzdem bis 12:50 (HYPOTHESEN.md)
        self.assertEqual(kalender.annahmeschluss("1992-11-27").strftime("%H:%M"), "12:50")
        self.assertEqual(kalender.erster_handel(ny("1992-12-24 12:36")), (pd.Timestamp("1992-12-28"), "eroeffnung"))
        with self.assertRaises(ValueError):
            kalender.schlusszeit("2018-12-25")

    def test_erster_handel_eroeffnung_schluss_naechster_tag(self):
        self.assertEqual(kalender.erster_handel(ny("2016-11-30 09:15")), (pd.Timestamp("2016-11-30"), "eroeffnung"))
        self.assertEqual(kalender.erster_handel(ny("2016-11-30 09:16")), (pd.Timestamp("2016-11-30"), "schluss"))
        self.assertEqual(kalender.erster_handel(ny("2016-11-30 15:35")), (pd.Timestamp("2016-11-30"), "schluss"))
        self.assertEqual(kalender.erster_handel(ny("2016-11-30 15:36")), (pd.Timestamp("2016-12-01"), "eroeffnung"))
        # Wien 14:00 = New York 08:00 -> Eroeffnung desselben Tages
        self.assertEqual(kalender.erster_handel(pd.Timestamp("2016-11-30T14:00+01:00")),
                         (pd.Timestamp("2016-11-30"), "eroeffnung"))

    def test_erster_handel_wochenende_feiertag_kurzer_tag(self):
        # Sonntag 12.04.2020 (OPEC+) -> Montag; Samstag 14.09.2019 -> Montag
        self.assertEqual(kalender.erster_handel(ny("2020-04-12 14:00")), (pd.Timestamp("2020-04-13"), "eroeffnung"))
        self.assertEqual(kalender.erster_handel(ny("2019-09-14 04:00")), (pd.Timestamp("2019-09-16"), "eroeffnung"))
        # Heiligabend (kurz): bis 12:35 zum Schluss, danach erst nach Weihnachten
        self.assertEqual(kalender.erster_handel(ny("2018-12-24 12:35")), (pd.Timestamp("2018-12-24"), "schluss"))
        self.assertEqual(kalender.erster_handel(ny("2018-12-24 12:36")), (pd.Timestamp("2018-12-26"), "eroeffnung"))

    def test_bezugstag(self):
        self.assertEqual(kalender.bezugstag(ny("2016-11-30 08:00")), pd.Timestamp("2016-11-29"))
        self.assertEqual(kalender.bezugstag(ny("2016-11-30 16:01")), pd.Timestamp("2016-11-30"))
        self.assertEqual(kalender.bezugstag(ny("2016-11-30 16:00")), pd.Timestamp("2016-11-29"))
        self.assertEqual(kalender.bezugstag(ny("2020-04-12 14:00")), pd.Timestamp("2020-04-09"))   # Karfreitag zu
        # Verkuerzter Tag: Schluss um 13:00, eine Nachricht um 14:00 kam danach
        self.assertEqual(kalender.bezugstag(ny("2018-12-24 14:00")), pd.Timestamp("2018-12-24"))
        self.assertEqual(kalender.bezugstag(ny("2018-12-24 13:00")), pd.Timestamp("2018-12-21"))
        # 26.12.2003 war verkuerzt: Nachricht um 13:00, der Schlusskurs ab 12:36 ist der naechste Tag
        self.assertEqual(kalender.erster_handel(ny("2003-12-26 12:35")), (pd.Timestamp("2003-12-26"), "schluss"))
        self.assertEqual(kalender.erster_handel(ny("2003-12-26 12:36")), (pd.Timestamp("2003-12-29"), "eroeffnung"))
        # 05.07.2019 war ein voller Tag: bis 15:35 zum Schluss desselben Tages
        self.assertEqual(kalender.erster_handel(ny("2019-07-05 15:35")), (pd.Timestamp("2019-07-05"), "schluss"))
        self.assertEqual(kalender.bezugstag(ny("2019-07-05 14:00")), pd.Timestamp("2019-07-03"))

    def test_zeit_ohne_zone_und_ausserhalb(self):
        with self.assertRaises(ValueError):
            kalender.erster_handel("2016-11-30 08:00")
        with self.assertRaises(ValueError):
            kalender.ist_handelstag("1980-01-02")


# ---------------------------------------------------------------------------
def zeile(**aend) -> dict:
    w = {"id": "OPEC-2016-11-30", "familie": "A", "art": "A1", "titel": "Kuerzung", "gremium": "OPEC-Konferenz",
         "bekannt_ab": "2016-11-30T13:00+01:00", "bekannt_bis": "2016-11-30T15:30+01:00", "zeit_beleg": "Presse",
         "menge": "-1.2", "einheit": "mb/d", "maerkte": "Oel,XLE", "quelle": "https://www.opec.org/x", "quelle2": "",
         "konsens": "teilweise", "konsens_beleg": "", "begruendung": "neue Kuerzung", "sicherheit": "hoch",
         "eingetragen_am": "2026-11-22"}
    w.update(aend)
    return w


def register_zeilen(tage) -> list[dict]:
    """Abwechselnd Familie A (Kuerzung) und G (Erhoehung), je mit passender Menge."""
    return [zeile(id=f"P{i}", familie="AG"[i % 2], menge="-1.2" if i % 2 == 0 else "0.5",
                  bekannt_ab=f"{t.date()}T14:00+01:00", bekannt_bis=f"{t.date()}T14:30+01:00")
            for i, t in enumerate(tage)]


def schreibe(pfad: Path, zeilen: list[dict], spalten=register.SPALTEN, bom: bool = False) -> Path:
    with open(pfad, "w", newline="", encoding="utf-8-sig" if bom else "utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(spalten), delimiter=";")
        w.writeheader()
        w.writerows(zeilen)
    return pfad


class TestRegister(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def fehler(self, zeilen, **kw) -> str:
        with self.assertRaises(register.RegisterFehler) as ctx:
            register.lade(schreibe(self.ordner / "r.csv", zeilen, **kw), {"A", "G"})
        return str(ctx.exception)

    def test_gueltig_mit_bom_und_sortiert(self):
        z = [zeile(id="B", bekannt_ab="2016-12-10T10:00Z", bekannt_bis="2016-12-10T12:00Z"), zeile()]
        tab = register.lade(schreibe(self.ordner / "r.csv", z, bom=True), {"A", "G"})
        self.assertEqual(list(tab["id"]), ["OPEC-2016-11-30", "B"])
        self.assertAlmostEqual(tab["menge"].iloc[0], -1.2)

    def test_jeder_fehler_mit_zeile(self):
        self.assertIn("Zeitzone", self.fehler([zeile(bekannt_ab="2016-11-30T13:00")]))
        self.assertIn("vor bekannt_ab", self.fehler([zeile(bekannt_bis="2016-11-30T12:00+01:00")]))
        self.assertIn("laenger als", self.fehler([zeile(bekannt_bis="2016-12-05T12:00+01:00")]))
        self.assertIn("gibt es hier nicht", self.fehler([zeile(familie="X")]))
        self.assertIn("steht schon in Zeile 2", self.fehler([zeile(), zeile()]))
        self.assertIn("http", self.fehler([zeile(quelle="opec.org")]))
        self.assertIn("konsens", self.fehler([zeile(konsens="ja")]))
        self.assertIn("keine Zahl", self.fehler([zeile(menge="-1,2")]))
        self.assertIn("'titel' ist leer", self.fehler([zeile(titel="")]))
        self.assertIn("Zeile 3", self.fehler([zeile(id="A1"), zeile(id="A 2")]))

    def test_spalten_streng(self):
        self.assertIn("es fehlen", self.fehler([{k: v for k, v in zeile().items() if k != "konsens"}],
                                               spalten=[s for s in register.SPALTEN if s != "konsens"]))
        pfad = self.ordner / "r.csv"
        pfad.write_text(";".join(register.SPALTEN) + "\n" + ";".join(zeile().values()) + ";zu viel\n",
                        encoding="utf-8")
        with self.assertRaises(register.RegisterFehler):
            register.lade(pfad, {"A"})

    def test_zeilennummer_mit_leerzeilen_und_mehrzeiligem_feld(self):
        pfad = self.ordner / "r.csv"
        gut = ";".join(zeile(id="A1").values())
        mehrzeilig = ";".join(f'"{v}\nweiter"' if k == "begruendung" else v for k, v in zeile(id="A2").items())
        schlecht = ";".join(zeile(id="A3", konsens="ja").values())
        # Zeile 1 Kopf, 2 gut, 3 und 4 leer, 5 der fehlerhafte Eintrag
        pfad.write_text("\n".join([";".join(register.SPALTEN), gut, "", "", schlecht]) + "\n", encoding="utf-8")
        with self.assertRaises(register.RegisterFehler) as ctx:
            register.lade(pfad, {"A"})
        self.assertIn("Zeile 5: konsens", str(ctx.exception))
        # Ein Feld ueber zwei Zeilen (Zeile 5 und 6) ist ein Fehler, gemeldet in der Zeile, in der es beginnt
        pfad.write_text("\n".join([";".join(register.SPALTEN), gut, "", "", mehrzeilig, schlecht]) + "\n",
                        encoding="utf-8")
        with self.assertRaises(register.RegisterFehler) as ctx:
            register.lade(pfad, {"A"})
        self.assertIn("Zeile 5: Ein Feld geht", str(ctx.exception))

    def test_vergessenes_anfuehrungszeichen_verschluckt_nichts(self):
        """Ohne schliessendes Anfuehrungszeichen las der Leser frueher bis zum naechsten weiter: Die Ereignisse
        dazwischen verschwanden still, und das erste bekam die Zeiten eines spaeteren."""
        pfad = self.ordner / "r.csv"
        zeilen = [";".join(zeile(id="A1", titel='"Wiener Beschluss').values()),
                  ";".join(zeile(id="A2", bekannt_ab="2017-11-30T13:00+01:00",
                                 bekannt_bis="2017-11-30T15:00+01:00").values()),
                  ";".join(zeile(id="A3", titel='"Wien+" Kuerzung', bekannt_ab="2018-12-07T12:00+01:00",
                                 bekannt_bis="2018-12-07T14:00+01:00").values())]
        pfad.write_text("\n".join([";".join(register.SPALTEN)] + zeilen) + "\n", encoding="utf-8")
        with self.assertRaises(register.RegisterFehler) as ctx:
            register.lade(pfad, {"A"})
        self.assertIn("Zeile 2", str(ctx.exception))

    def test_kleinigkeiten_mit_klarer_meldung(self):
        pfad = self.ordner / "r.csv"
        kopf = ";".join(register.SPALTEN)
        gut = ";".join(zeile().values())
        faelle = [
            ((kopf + ";\n" + gut + "\n").encode("utf-8"), "ohne Namen"),
            ((kopf + "\n" + gut + "\n").encode("utf-32"), "UTF-32"),
            ((kopf + "\n" + gut + "\n").encode("utf-16-le"), "Null-Zeichen"),
            (b"\xef\xbb\xbf" + (kopf + "\n" + gut + "\n").encode("utf-8") + b"x;\n\xd6", "Zeile 4:"),
        ]
        for inhalt, wort in faelle:
            pfad.write_bytes(inhalt)
            with self.assertRaises(register.RegisterFehler) as ctx:
                register.lade(pfad, {"A"})
            self.assertIn(wort, str(ctx.exception))
        for menge in ("-inf", "1_000", "\u22121.2", "nan", "-1,2"):
            self.assertIn("keine Zahl", self.fehler([zeile(menge=menge)]), menge)
        # Am Rand des Kalenders: in New York noch 1989
        self.assertIn("1990 bis 2035", self.fehler([zeile(bekannt_ab="1990-01-01T03:00+08:00",
                                                          bekannt_bis="1990-01-01T06:00+08:00")]))
        schreibe(pfad, [zeile()])
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("gesperrt")):
            with self.assertRaises(register.RegisterFehler) as ctx:
                register.lade(pfad, {"A"})
        self.assertIn("anderen Programm offen", str(ctx.exception))

    def test_falsche_kodierung_und_fehlende_datei(self):
        pfad = self.ordner / "r.csv"
        text = ";".join(register.SPALTEN) + "\n" + ";".join(zeile(titel="K\u00fcrzung").values()) + "\n"
        for kodierung, wort in (("cp1252", "Zeile 2"), ("utf-16", "UTF-16")):
            pfad.write_bytes(text.encode(kodierung))
            with self.assertRaises(register.RegisterFehler) as ctx:
                register.lade(pfad, {"A"})
            self.assertIn(wort, str(ctx.exception))
            self.assertIn("UTF-8", str(ctx.exception))
        with self.assertRaises(register.RegisterFehler) as ctx:
            register.lade(self.ordner / "gibt_es_nicht.csv", {"A"})
        self.assertIn("gibt es nicht", str(ctx.exception))

    def test_nur_kopfzeile_ist_leer_aber_gueltig(self):
        pfad = self.ordner / "r.csv"
        pfad.write_text(";".join(register.SPALTEN) + "\n", encoding="utf-8")
        tab = register.zeitpunkte(register.lade(pfad, {"A"}))
        self.assertEqual(len(tab), 0)
        self.assertEqual(len(register.abstand_regel(tab)), 0)

    def test_verworfene(self):
        spalten = register.SPALTEN_VERWORFEN
        ok = register.lade(schreibe(self.ordner / "v.csv", [{**zeile(familie="unklar"), "familie_wenn_gezaehlt": "A"}],
                                    spalten), {"A", "G"}, verworfen=True)
        self.assertEqual(ok["familie_wenn_gezaehlt"].iloc[0], "A")
        with self.assertRaises(register.RegisterFehler):
            register.lade(schreibe(self.ordner / "v.csv", [{**zeile(familie="A"), "familie_wenn_gezaehlt": ""}],
                                   spalten), {"A", "G"}, verworfen=True)
        with self.assertRaises(register.RegisterFehler):
            register.lade(schreibe(self.ordner / "v.csv", [{**zeile(familie="keine"), "familie_wenn_gezaehlt": "Z"}],
                                   spalten), {"A", "G"}, verworfen=True)

    def test_abstand_regel_woertlich(self):
        tage = kalender.handelstage("2016-01-04", "2016-06-30")
        z = [zeile(id=f"E{k}", bekannt_ab=f"{tage[k].date()}T08:00-05:00", bekannt_bis=f"{tage[k].date()}T08:00-05:00")
             for k in (0, 15, 30, 60, 79)]
        tab = register.abstand_regel(register.zeitpunkte(register.lade(schreibe(self.ordner / "r.csv", z), {"A"})))
        # E15 liegt 15 Tage nach E0, E30 nur 15 nach E15: beide zaehlen nicht. E79 liegt 19 nach E60.
        self.assertEqual(dict(zip(tab["id"], tab["zaehlt"])),
                         {"E0": True, "E15": False, "E30": False, "E60": True, "E79": False})
        self.assertIn("E15", tab.set_index("id").loc["E30", "grund"])


# ---------------------------------------------------------------------------
def ereignisse_alle(tage, abstand: int, uhrzeit: str = "08:00", start: int = 300, anzahl: int = 40) -> pd.DataFrame:
    zeilen = []
    for i, t in enumerate(tage[start::abstand][:anzahl]):
        bis = ny(f"{t.date()} {uhrzeit}")
        tag, art = kalender.erster_handel(bis)
        zeilen.append({"id": f"E{i}", "familie": "A", "bezugstag": kalender.bezugstag(bis), "einstieg_tag": tag,
                       "einstieg_art": art})
    return pd.DataFrame(zeilen)


class TestAuswertung(unittest.TestCase):
    TAGE = kalender.handelstage("2003-01-01", "2016-12-31")

    def test_genaue_rechnung_von_hand(self):
        tage = kalender.handelstage("2015-01-01", "2016-12-31")
        markt = pd.DataFrame({"Open": 100.0, "Close": 100.0}, index=tage)
        rng = np.random.default_rng(1)
        wert = pd.DataFrame({"Close": 50 * np.exp(np.cumsum(rng.normal(0, 0.01, len(tage))))}, index=tage)
        wert["Open"] = wert["Close"].shift(1).fillna(50)
        markt["Close"] = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(tage))))
        markt["Open"] = markt["Close"].shift(1).fillna(100)
        bezug, einstieg = pd.Timestamp("2016-06-01"), pd.Timestamp("2016-06-02")
        wert.loc[einstieg, "Open"] = wert.loc[bezug, "Close"] * 1.10
        ev = pd.DataFrame([{"id": "X", "familie": "A", "bezugstag": bezug, "einstieg_tag": einstieg,
                            "einstieg_art": "eroeffnung"}])
        tab, pfad = auswertung.ereignis_tabelle(wert, markt, ev)
        z = tab.iloc[0]
        b = z["beta"]
        m = markt
        soll_luecke = 0.10 - b * (m.loc[einstieg, "Open"] / m.loc[bezug, "Close"] - 1)
        self.assertAlmostEqual(z["luecke"], soll_luecke, places=12)
        tag5 = tage[tage.get_loc(einstieg) + 4]
        soll5 = (wert.loc[tag5, "Close"] / wert.loc[einstieg, "Open"] - 1) - \
            b * (m.loc[tag5, "Close"] / m.loc[einstieg, "Open"] - 1)
        self.assertAlmostEqual(z["handelbar_5"], soll5, places=12)
        self.assertAlmostEqual(pfad.loc["X", 0], 0.0)
        self.assertAlmostEqual(pfad.loc["X", "E"], soll_luecke, places=12)

    def test_luecke_ist_nicht_handelbar(self):
        ev = ereignisse_alle(self.TAGE, 60)
        markt, wert = kuenstlich.markt_und_wert("2002-01-01", "2017-06-30", beta=1.2, saat=3, ereignisse=ev,
                                                luecke=0.057, fat_tails=False, vola_eigen=0.008)
        tab, _ = auswertung.ereignis_tabelle(wert, markt, ev)
        self.assertTrue((tab["grund"] == "").all())
        self.assertAlmostEqual(tab["luecke"].mean(), 0.057, delta=0.004)
        self.assertLess(abs(tab["handelbar_5"].mean()), 0.006)
        self.assertAlmostEqual(tab["beta"].mean(), 1.2, delta=0.05)

    def test_nachlauf_wird_gefunden_auch_bei_einstieg_zum_schluss(self):
        ev = ereignisse_alle(self.TAGE, 60, uhrzeit="11:00")
        self.assertTrue((ev["einstieg_art"] == "schluss").all())
        markt, wert = kuenstlich.markt_und_wert("2002-01-01", "2017-06-30", saat=4, ereignisse=ev, luecke=0.03,
                                                nachlauf=0.02, fat_tails=False, vola_eigen=0.006)
        tab, _ = auswertung.ereignis_tabelle(wert, markt, ev)
        self.assertAlmostEqual(tab["luecke"].mean(), 0.03, delta=0.004)
        self.assertAlmostEqual(tab["handelbar_5"].mean(), 0.02, delta=0.004)
        self.assertLess(auswertung.vorzeichen_tausch_p(tab["handelbar_5"]), 0.001)

    def test_holdout_wird_nicht_gelesen(self):
        ev = ereignisse_alle(kalender.handelstage("2003-01-01", "2023-12-31"), 60, anzahl=80)
        markt, wert = kuenstlich.markt_und_wert("2002-01-01", "2023-12-31", saat=5, ereignisse=ev)
        kaputt = wert.copy()
        kaputt.loc[kaputt.index >= "2022-07-05", ["Open", "Close"]] = np.nan
        tab1, _ = auswertung.ereignis_tabelle(wert, markt, ev, holdout_ab="2022-07-05")
        tab2, _ = auswertung.ereignis_tabelle(kaputt, markt, ev, holdout_ab="2022-07-05")
        pd.testing.assert_frame_equal(tab1, tab2)
        im_holdout = tab1[tab1["grund"].str.contains("Holdout")]
        self.assertGreater(len(im_holdout), 0)
        letzte = tab1[tab1["grund"] == ""]["einstieg_tag"].max()
        self.assertLess(letzte, pd.Timestamp("2022-07-05"))

    def test_fehlende_kurstage_werden_gemeldet(self):
        ev = ereignisse_alle(self.TAGE, 200, anzahl=3)
        markt, wert = kuenstlich.markt_und_wert("2002-01-01", "2017-06-30", saat=6, ereignisse=ev)
        luecke = wert.drop(ev["einstieg_tag"].iloc[0] + pd.Timedelta(days=0)).drop(
            kalender.handelstage(ev["einstieg_tag"].iloc[1], ev["einstieg_tag"].iloc[1] + pd.Timedelta(days=9))[3])
        tab, _ = auswertung.ereignis_tabelle(luecke, markt, ev)
        self.assertIn("fehlt", tab["grund"].iloc[0])
        self.assertIn("fehlen", tab["grund"].iloc[1])
        self.assertEqual(tab["grund"].iloc[2], "")

    def test_bereinigt_mit_adj_close(self):
        tage = kalender.handelstage("2020-01-01", "2020-01-31")
        roh = pd.DataFrame({"Open": 100.0, "Close": 100.0, "Adj Close": 98.0}, index=tage)
        b = auswertung.bereinigt(roh)
        self.assertTrue(np.allclose(b["Open"], 98.0))
        with self.assertRaises(ValueError):
            auswertung.bereinigt(pd.concat([roh, roh.iloc[:1]]))

    def test_tests_von_hand(self):
        self.assertAlmostEqual(auswertung.vorzeichen_tausch_p([1, 2, 3]), 0.25)
        self.assertAlmostEqual(auswertung.vorzeichentest_p([1, 1, 1, 1, 1]), 0.0625)
        self.assertAlmostEqual(auswertung.vertauschung_p([1, 2], [3, 4]), 2 / 6)
        h = auswertung.holm({"a": 0.01, "b": 0.04, "c": 0.03, "d": float("nan")})
        self.assertAlmostEqual(h["a"], 0.03)
        self.assertAlmostEqual(h["b"], 0.06)
        self.assertAlmostEqual(h["c"], 0.06)
        self.assertTrue(np.isnan(h["d"]))

    def test_zufallszweig_fest_und_plausibel(self):
        x = np.random.default_rng(0).normal(0.5, 1, 40)
        p1 = auswertung.vorzeichen_tausch_p(x, ziehungen=20_000)
        p2 = auswertung.vorzeichen_tausch_p(x, ziehungen=20_000)
        self.assertEqual(p1, p2)
        self.assertLess(p1, 0.05)
        self.assertGreater(auswertung.vertauschung_p(x[:20], x[20:], ziehungen=20_000), 0.05)

    def test_fehlalarme_bei_doppelter_schwankung(self):
        """Ohne Effekt, aber nach dem Ereignis doppelte Schwankung: Die alte Studie schlug hier in 25 % der Laeufe
        an. Der Vorzeichen-Tausch-Test darf es nur in etwa 5 % tun."""
        ev = ereignisse_alle(kalender.handelstage("2003-01-01", "2012-12-31"), 80, anzahl=20)
        treffer = 0
        laeufe = 120
        for s in range(laeufe):
            markt, wert = kuenstlich.markt_und_wert("2002-01-01", "2013-06-30", saat=100 + s, ereignisse=ev,
                                                    schwankung_danach=2.0)
            tab, _ = auswertung.ereignis_tabelle(wert, markt, ev)
            treffer += auswertung.vorzeichen_tausch_p(tab["handelbar_5"]) < 0.05
        self.assertLess(treffer / laeufe, 0.10)


# ---------------------------------------------------------------------------
class TestOelStudie(unittest.TestCase):
    def test_werte_passen_zu_hypothesen(self):
        import regeln as rg
        from ereignisse import oel_studie as o
        text = (Path(o.PROJEKT) / "HYPOTHESEN.md").read_text(encoding="utf-8")
        eintrag = text.split(f"## {o.STUDIE}")[1].split("\n## ")[0]     # nur dieser Eintrag
        h = rg.hypothesen_laden()[o.STUDIE]
        self.assertTrue(h["vorab"] and h["vollstaendig"])
        self.assertAlmostEqual(o.kosten_rundreisen(), 0.0052, places=10)
        for stelle in ["0,52 %", "05.07.2022", "weniger als 12 Ereignissen", "250 Handelstagen (mindestens 120)",
                       "10 Handelstage vor dem Bezugskurs", "weniger als 20 Handelstage", "15 Minuten", "bis 9:15",
                       "bis 15:35", "12:35", "Familie A, XLE", "bis zum 5. Schlusskurs", "1., 5. und 20.",
                       "Tag -5 bis +20", "p-Wert ist 0,05 oder gr\u00f6\u00dfer", "XLE", "XOP", "JETS", "SPY"]:
            self.assertIn(stelle, eintrag, stelle)
        self.assertEqual((o.HOLDOUT_AB, o.MIN_N, o.ABSTAND_TAGE, o.HAUPT, o.ALPHA),
                         ("2022-07-05", 12, 20, ("A", "XLE", 5), 0.05))
        self.assertEqual((o.FENSTER.vorher, o.FENSTER.nachher, o.FENSTER.horizonte, o.FENSTER.schaetz_tage,
                          o.FENSTER.schaetz_min, o.FENSTER.abstand), (5, 20, (1, 5, 20), 250, 120, 10))
        self.assertEqual(kalender.REAKTION, pd.Timedelta(minutes=15))

    def test_urteil(self):
        from ereignisse import oel_studie as o

        def z(n, netto, p):
            return [{"familie": "A", "fonds": "XLE", "groesse": "handelbar_5", "n": n, "netto_mittel": netto,
                     "p_tausch": p, "p_vorzeichen": p}]
        self.assertTrue(o.urteil(z(11, 0.02, 0.001))["text"].startswith("kein Urteil"))
        self.assertTrue(o.urteil(z(12, 0.02, 0.01))["text"].startswith("nicht widerlegt"))
        self.assertTrue(o.urteil(z(12, 0.02, 0.05))["text"].startswith("widerlegt"))
        self.assertTrue(o.urteil(z(30, -0.001, 0.001))["text"].startswith("widerlegt"))
        self.assertTrue(o.urteil([])["text"].startswith("kein Urteil"))

    def test_probelauf_von_anfang_bis_ende(self):
        from ereignisse import oel_studie as o
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            tage = kalender.handelstage("2001-01-01", "2023-12-31")
            zeilen = register_zeilen(tage[::120])
            mitte = tage[120 * 8 + 60].date()         # ein verworfener Kandidat genau zwischen zwei Ereignissen
            zeilen.append(zeile(id=o.FALL_ID, familie="F", bekannt_ab="2022-02-24T05:00+02:00",
                                bekannt_bis="2022-02-24T06:00+02:00", menge=""))
            reg = schreibe(d / "reg.csv", zeilen)
            verw = schreibe(d / "verw.csv", [{**zeile(id="V1", familie="unklar", bekannt_ab=f"{mitte}T10:00Z",
                                                      bekannt_bis=f"{mitte}T11:00Z"), "familie_wenn_gezaehlt": "A"}],
                            register.SPALTEN_VERWORFEN)
            with mock.patch.object(o, "LAUFZETTEL_DEMO", d / "lz.jsonl"):
                rc = o.main(["--demo", "--register", str(reg), "--verworfen", str(verw), "--ausgabe", str(d / "aus")])
            self.assertEqual(rc, 0)
            md = (d / "aus" / "oel_demo.md").read_text(encoding="utf-8")
            self.assertIn("K\u00dcNSTLICHE KURSE", md)
            self.assertIn("Kontrolle mit den verworfenen", md)
            self.assertIn("Fassung 1 von 1", md)
            self.assertIn("netto \u00fcber 0", md)
            daten = json.loads((d / "aus" / "oel_demo.json").read_text(encoding="utf-8"))
            # In die Kurse ist kein Nachlauf gelegt: Das Urteil muss "widerlegt" sein
            self.assertTrue(daten["urteil"]["text"].startswith("widerlegt"))
            luecke = next(x for x in daten["zahlen"] if (x["familie"], x["fonds"], x["groesse"]) ==
                          ("A", "XLE", "luecke"))
            self.assertGreater(luecke["mittel"], 0.02)
            self.assertTrue((d / "aus" / "oel_demo.png").exists())
            self.assertTrue((d / "aus" / "oel_demo_fall.png").exists())
            zettel = [json.loads(z) for z in (d / "lz.jsonl").read_text(encoding="utf-8").splitlines()]
            self.assertTrue(zettel[0]["lauf_id"].startswith("S"))
            self.assertEqual([z["art"] for z in zettel], ["LAUFZETTEL", "ERGEBNIS"])
            for e in daten["ereignisse"]:
                if e["status"].startswith("XLE ja"):
                    self.assertLess(e["einstieg_tag"], "2022-07-05")
            # Holm ueber ALLE Nebenzahlen: auch A gegen G und die Kontrolle
            schluessel = set(daten["holm"])
            self.assertTrue(any(k.startswith("A-G|") for k in schluessel))
            self.assertTrue(any(k.startswith("Kontrolle|A|") for k in schluessel))
            # Zeilen, an denen der verworfene Kandidat nichts aendert (Familie G), zaehlen nicht doppelt
            self.assertFalse(any(k.startswith("Kontrolle|G|") for k in schluessel))
            self.assertNotIn("A|XLE|handelbar_5", schluessel)
            mit_n = sum(1 for z in daten["zahlen"] if z.get("n"))
            geaendert = o.kontrolle_geaendert(daten["zahlen"], daten["kontrolle"]["zahlen"])
            self.assertEqual(len(schluessel), mit_n - 1 + len(daten["vergleich"]) + len(geaendert))
            self.assertIn("A: Mittel / Median", md)
            self.assertIn("Gegenbeispiele je Familie stehen oben", md)
            haupt = next(x for x in daten["zahlen"] if (x["familie"], x["fonds"], x["groesse"]) == o.HAUPT_SCHLUESSEL)
            self.assertAlmostEqual(haupt["netto_ueber_null"], 1 - len(haupt["gegenbeispiele"]) / haupt["n"])

    def lauf_echt(self, o, d: Path, reg: Path, verw: Path, *args) -> tuple[int, str]:
        """Ein Lauf ueber den Weg mit echten Kursen, aber mit kuenstlichen Kursen statt echtdaten/."""
        ereignisse = o.vorbereiten(*o.register_laden(reg, verw))["haupt"]
        with mock.patch.object(o, "kurse_echt", lambda: (o.kurse_kuenstlich(ereignisse), {})), \
                mock.patch.object(o, "LAUFZETTEL", d / "lz.jsonl"), mock.patch.object(o, "ARCHIV", d / "archiv"), \
                contextlib.redirect_stdout(io.StringIO()) as aus:
            rc = o.main(["--register", str(reg), "--verworfen", str(verw), "--ausgabe", str(d / "aus"), *args])
        return rc, aus.getvalue()

    def test_versuche_aenderungen_und_nachrechnen(self):
        """Aendert sich die Liste, steht das im Bericht und es ist ein neuer Versuch. Jeder Lauf hat einen eigenen
        Bericht. Mit --kurse-von kommen mit den eingefrorenen Kursen dieselben Zahlen heraus."""
        from ereignisse import oel_studie as o
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            tage = kalender.handelstage("2003-01-01", "2021-12-31")[::250]
            reg = schreibe(d / "reg.csv", register_zeilen(tage))
            verw = d / "verw.csv"
            rc1, text1 = self.lauf_echt(o, d, reg, verw)
            self.assertEqual(rc1, 0, text1)
            schreibe(reg, register_zeilen(tage)[:-1] + [zeile(id="NEU", familie="A", bekannt_ab="2021-09-01T10:00Z",
                                                              bekannt_bis="2021-09-01T11:00Z")])
            rc2, text2 = self.lauf_echt(o, d, reg, verw)
            self.assertEqual(rc2, 0, text2)
            berichte = sorted((d / "aus").glob("oel_S*.md"))
            self.assertEqual(len(berichte), 2)
            laeufe = list(laufzettel.lese(d / "lz.jsonl"))
            zweiter = (d / "aus" / f"oel_{laeufe[1]}.md").read_text(encoding="utf-8")
            self.assertIn("Fassung 2 von 2", zweiter)
            self.assertIn(f"Gegen\u00fcber Lauf {laeufe[0]}", zweiter)
            self.assertIn("reg.csv, neu: NEU", zweiter)
            self.assertIn(f"reg.csv, weggefallen: P{len(tage) - 1}", zweiter)
            # Nachrechnen mit den eingefrorenen Kursen des zweiten Laufs: gleiche Zahlen, gleiche Fassung
            rc3, text3 = self.lauf_echt(o, d, reg, verw, "--kurse-von", laeufe[1])
            self.assertEqual(rc3, 0, text3)
            laeufe = list(laufzettel.lese(d / "lz.jsonl"))
            j2 = json.loads((d / "aus" / f"oel_{laeufe[1]}.json").read_text(encoding="utf-8"))
            j3 = json.loads((d / "aus" / f"oel_{laeufe[2]}.json").read_text(encoding="utf-8"))
            self.assertEqual(j2["zahlen"], j3["zahlen"])
            self.assertEqual(j3["versuch"]["fassung_nr"], 2)
            dritter = (d / "aus" / f"oel_{laeufe[2]}.md").read_text(encoding="utf-8")
            self.assertIn(f"Nachgerechnet mit den eingefrorenen Kursen aus Lauf {laeufe[1]}", dritter)
            self.assertIn(f"Gegen\u00fcber Lauf {laeufe[1]}", dritter)
            self.assertIn("**Gleich.**", dritter)
            # Lauf 1 mit der Liste von heute nachrechnen: verglichen wird mit Lauf 1, und es kommt etwas anderes heraus
            rc4, text4 = self.lauf_echt(o, d, reg, verw, "--kurse-von", laeufe[0])
            self.assertEqual(rc4, 0, text4)
            laeufe = list(laufzettel.lese(d / "lz.jsonl"))
            vierter = (d / "aus" / f"oel_{laeufe[3]}.md").read_text(encoding="utf-8")
            self.assertIn(f"Gegen\u00fcber Lauf {laeufe[0]}", vierter)
            self.assertIn("reg.csv, neu: NEU", vierter)
            self.assertIn("**Nicht gleich.**", vierter)

    def test_versuche_zaehlt_auch_laeufe_ohne_ergebnis_und_alte_eintraege(self):
        from ereignisse import oel_studie as o
        jetzt = {"register": "r2", "verworfen": "leer", "code_studie": "c", "kosten": 0.0052,
                 "zeilen_register": {"A": "1"}, "zeilen_verworfen": {}, "datei_register": "oel_register.csv",
                 "datei_verworfen": "oel_verworfen.csv"}
        alt = {"lauf_id": "S1", "zeit": "2026-11-21T23:30:00+00:00", "studie": o.STUDIE, "register": "alt"}
        ohne_ende = {**jetzt, "lauf_id": "S2", "zeit": "2026-11-22T01:00:00+00:00", "studie": o.STUDIE,
                     "register": "r1", "zeilen_register": {"A": "0"}}
        v = o.versuche({"S1": {"start": alt, "ende": {"urteil": {}}}, "S2": {"start": ohne_ende, "ende": None}}, jetzt)
        self.assertEqual((v["fassung_nr"], v["versuche"]), (3, 3))
        self.assertEqual(v["vorher"], "S2")
        self.assertFalse(v["vorher_fertig"])
        self.assertEqual(v["aenderungen"], ["oel_register.csv, ge\u00e4ndert: A"])
        v1 = o.versuche({"S1": {"start": alt, "ende": {"urteil": {}}}}, jetzt, bezug="S1")
        self.assertTrue(all("nicht" in a for a in v1["aenderungen"]), v1["aenderungen"])
        self.assertFalse(any("Kosten ge\u00e4ndert" in a for a in v1["aenderungen"]))

    def test_laufzettel_nicht_schreibbar_steht_im_bericht(self):
        from ereignisse import oel_studie as o
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            reg = schreibe(d / "reg.csv", register_zeilen(kalender.handelstage("2003-01-01", "2021-12-31")[::400]))
            ereignisse = o.vorbereiten(*o.register_laden(reg, d / "verw.csv"))["haupt"]
            (d / "archiv").write_text("keine Ablage")                # ein Ordner, der eine Datei ist
            with mock.patch.object(o, "kurse_echt", lambda: (o.kurse_kuenstlich(ereignisse), {})), \
                    mock.patch.object(o, "LAUFZETTEL", d / "fehlt" / "lz.jsonl"), \
                    mock.patch.object(o, "ARCHIV", d / "archiv"), contextlib.redirect_stdout(io.StringIO()) as aus:
                self.assertEqual(o.main(["--register", str(reg), "--ausgabe", str(d / "aus")]), 0)
            self.assertIn("HINWEIS: Der Laufzettel lie\u00df sich nicht schreiben", aus.getvalue())
            md = next((d / "aus").glob("oel_S*.md")).read_text(encoding="utf-8")
            self.assertIn("Der Laufzettel lie\u00df sich nicht schreiben", md)
            self.assertIn("nicht in archiv/ einfrieren", md)

    def test_leeres_register_und_auswahlregel(self):
        from ereignisse import oel_studie as o
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            leer = schreibe(d / "leer.csv", [])
            with contextlib.redirect_stdout(io.StringIO()) as aus:
                self.assertEqual(o.main(["--nur-pruefen", "--register", str(leer)]), 0)
                self.assertEqual(o.main(["--demo", "--register", str(leer), "--ausgabe", str(d / "aus")]), 2)
            self.assertIn("noch kein Ereignis", aus.getvalue())
            falsch = [zeile(id="A-KLEIN", menge="-0.05"), zeile(id="G-MINUS", familie="G", menge="-1",
                                                                 bekannt_ab="2017-03-01T10:00Z",
                                                                 bekannt_bis="2017-03-01T11:00Z"),
                      zeile(id="A-1999", bekannt_ab="1999-03-23T10:00Z", bekannt_bis="1999-03-23T11:00Z"),
                      zeile(id="L-KLEIN", familie="L", menge="-0.5", bekannt_ab="2018-03-01T10:00Z",
                            bekannt_bis="2018-03-01T11:00Z"),
                      zeile(id="A-OHNE", menge="", bekannt_ab="2019-03-01T10:00Z", bekannt_bis="2019-03-01T11:00Z"),
                      zeile(id="A-EINHEIT", einheit="bpd", bekannt_ab="2020-03-01T10:00Z",
                            bekannt_bis="2020-03-01T11:00Z")]
            with self.assertRaises(register.RegisterFehler) as ctx:
                o.register_laden(schreibe(d / "r.csv", falsch), d / "v.csv")
            meldung = str(ctx.exception)
            for zeile_nr in range(2, 8):
                self.assertIn(f"Zeile {zeile_nr}:", meldung)
            self.assertIn("erst ab dem 01.01.2000", meldung)
            self.assertIn("braucht eine Menge", meldung)

    def test_holdout_vor_dem_bereinigen_und_fehlende_pakete(self):
        from ereignisse import oel_studie as o
        tage = kalender.handelstage("2021-01-01", "2023-06-30")
        roh = pd.DataFrame({"Open": 10.0, "Close": 10.0, "Adj Close": 9.0}, index=tage)
        roh = pd.concat([roh, roh.loc[["2023-03-01"]]])           # doppelter Tag nur im Holdout
        quellen = mock.Mock()
        quellen.kurse_aus_archiv.return_value = (roh, {})
        with mock.patch.dict(sys.modules, {"echtdaten": mock.Mock(quellen=quellen), "echtdaten.quellen": quellen}):
            kurse, _ = o.kurse_echt()
        self.assertLess(kurse["XLE"].index.max(), pd.Timestamp(o.HOLDOUT_AB))
        fehlt = ModuleNotFoundError("No module named 'yfinance'", name="yfinance")
        with mock.patch.dict(sys.modules, {"echtdaten": None}), \
                mock.patch("builtins.__import__", side_effect=fehlt):
            with self.assertRaises(SystemExit) as ctx:
                o.kurse_echt()
        self.assertIn("yfinance", str(ctx.exception))

    def test_pwert_und_median_je_familie(self):
        from ereignisse import bericht
        self.assertEqual(bericht.pwert(204 / 4096), "0,0498")
        self.assertEqual(bericht.pwert(0.05), "0,050")
        self.assertEqual(bericht.pwert(0.0123), "0,012")
        self.assertEqual(bericht.pwert(0.0001), "< 0,001")
        spalten = list(range(-5, 1)) + ["E"] + list(range(1, 21))
        rng = np.random.default_rng(1)
        pfade = {"XLE": {f: pd.DataFrame(rng.normal(0, 0.01, (n, len(spalten))), columns=spalten)
                         for f, n in (("A", 6), ("G", 3), ("L", 1))}}
        aufrufe = []
        echt = bericht._linie
        with tempfile.TemporaryDirectory() as d, \
                mock.patch.object(bericht, "_linie", lambda ax, w, farbe, **kw: (aufrufe.append((farbe, kw)),
                                                                                  echt(ax, w, farbe, **kw))):
            bericht.chart(pfade, {"A": "A", "G": "G", "L": "L"}, Path(d) / "c.png", "Test")
        punktiert = {farbe for farbe, kw in aufrufe if kw.get("stil") == ":"}
        self.assertEqual(punktiert, set(bericht.FARBEN))

    def test_nur_pruefen_ohne_kurse(self):
        from ereignisse import oel_studie as o
        with tempfile.TemporaryDirectory() as d:
            reg = schreibe(Path(d) / "reg.csv", [zeile()])
            with mock.patch.object(o, "kurse_echt", side_effect=AssertionError("keine Kurse lesen")):
                self.assertEqual(o.main(["--nur-pruefen", "--register", str(reg), "--verworfen",
                                         str(Path(d) / "fehlt.csv")]), 0)
            schreibe(Path(d) / "reg.csv", [zeile(bekannt_ab="2016-11-30")])
            self.assertEqual(o.main(["--nur-pruefen", "--register", str(reg)]), 2)


class TestEchtesRegister(unittest.TestCase):
    """Die mitgelieferten Listen ereignisse/oel_register.csv und oel_verworfen.csv laden ohne Fehler und halten die
    pruefbaren Teile der Regel ein. Es werden keine Kurse gelesen."""

    def test_listen_laden_und_passen_zur_regel(self):
        from ereignisse import oel_studie as o
        if not o.REGISTER.exists():
            self.skipTest("oel_register.csv fehlt")
        reg, verw = o.register_laden()
        self.assertEqual(o.regel_pruefen(reg, o.REGISTER.name), [])
        self.assertEqual(set(reg["familie"]) - set(o.FAMILIEN) - {o.FALL}, set())
        self.assertEqual(list(reg.loc[reg["familie"] == o.FALL, "id"]), [o.FALL_ID])
        self.assertTrue(set(verw["familie"]) <= register.VERWORFEN_FAMILIEN)
        ids = list(reg["id"]) + list(verw["id"])
        self.assertEqual(len(ids), len(set(ids)), "eine id steht doppelt")
        for tab in (reg, verw):
            self.assertTrue(tab["quelle"].str.startswith("http").all())
        teile = o.vorbereiten(reg, verw)
        self.assertEqual(len(teile["fall"]), 1)
        self.assertGreater(int(teile["haupt"]["zaehlt"].sum()), 0)
        with mock.patch.object(o, "kurse_echt", side_effect=AssertionError("keine Kurse lesen")), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(o.main(["--nur-pruefen"]), 0)


if __name__ == "__main__":
    unittest.main()
