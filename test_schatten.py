"""
Tests fuer schatten_auswerten.py, ohne Internet.
Start:  python -m unittest test_schatten.py -v
"""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import regeln as rg
import schatten_auswerten as sa
import validierung as v


def kurse(ticker, tage=80, drift=0.002, start="2026-01-05"):
    """Ruhig steigende Kurse ohne Zufall: Open = Schluss des Vortags."""
    index = pd.bdate_range(start, periods=tage)
    daten = {}
    for k, t in enumerate(ticker):
        close = 100 * np.exp(np.cumsum(np.full(tage, drift * (k + 1))))
        opn = np.concatenate([[100.0], close[:-1]])
        daten[t] = pd.DataFrame({"Open": opn, "High": close, "Low": opn, "Close": close}, index=index)
    return daten


def stimmen(zeilen):
    """zeilen: (lauf, regel, ziel, freigegeben, gewicht, datum)"""
    df = pd.DataFrame(zeilen, columns=["lauf", "regel", "ziel", "freigegeben", "gewicht", "datum"])
    df["datum"] = pd.to_datetime(df["datum"])
    return df


class TestSchatten(unittest.TestCase):
    def setUp(self):
        self.kurse = kurse(["GLD", "SPY"])
        self.tage = self.kurse["GLD"].index

    def test_immer_investiert_ist_halten_minus_einstieg(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Immer drin", "GLD", 0, 1.0, t) for t in self.tage[:-1]])
        e = sa.auswerten(st, self.kurse).iloc[0]
        # Entscheidung am Abend von Tag 0, Kauf zur Eroeffnung von Tag 1 (= Schluss Tag 0)
        erwartet = self.kurse["GLD"]["Close"].iloc[-1] / self.kurse["GLD"]["Close"].iloc[0] - 1
        self.assertAlmostEqual(e["Rendite"], erwartet, delta=0.003)          # bis auf die Kosten des Einstiegs
        self.assertLess(e["Rendite"], erwartet)
        self.assertEqual(e["Tage"], len(self.tage) - 1)
        self.assertIn("zu kurz", e["Hinweis"])

    def test_immer_cash_bringt_nichts(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Nie drin", "GLD", 0, 0.0, t) for t in self.tage[:-1]])
        e = sa.auswerten(st, self.kurse).iloc[0]
        self.assertEqual(e["Rendite"], 0.0)
        self.assertGreater(e["Halten"], 0.1)

    def test_entscheidung_wirkt_erst_am_naechsten_tag(self):
        # Erst ab Tag 40 investiert: Der Gewinn von Tag 40 selbst darf NICHT mitzaehlen
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Spaet", "GLD", 0, float(i >= 40), t)
                      for i, t in enumerate(self.tage[:-1])])
        e = sa.auswerten(st, self.kurse).iloc[0]
        c = self.kurse["GLD"]["Close"]
        erwartet = c.iloc[-1] / c.iloc[40] - 1
        self.assertAlmostEqual(e["Rendite"], erwartet, delta=0.003)

    def test_luecken_gelten_als_letzte_entscheidung_und_werden_gemeldet(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Mit Pause", "GLD", 0, 1.0, t)
                      for i, t in enumerate(self.tage[:-1]) if not 20 <= i < 45])
        e = sa.auswerten(st, self.kurse).iloc[0]
        self.assertIn("Luecke", e["Hinweis"])
        self.assertGreater(e["Rendite"], 0.1)                                # blieb investiert

    def test_korb_regel_ueber_mehrere_maerkte(self):
        zeilen = []
        for t in self.tage[:-1]:
            lauf = f"{t:%Y-%m-%d} 22:00"
            zeilen += [(lauf, "Korb", "GLD", 0, 0.5, t), (lauf, "Korb", "SPY", 0, 0.0, t)]
        e = sa.auswerten(stimmen(zeilen), self.kurse).iloc[0]
        self.assertEqual(e["Maerkte"], 2)
        halb_gold = 0.5 * (self.kurse["GLD"]["Close"].iloc[-1] / self.kurse["GLD"]["Close"].iloc[0] - 1)
        self.assertAlmostEqual(e["Rendite"], halb_gold, delta=0.01)
        self.assertGreater(e["Halten"], e["Rendite"])                        # Vergleich haelt BEIDE Maerkte

    def test_fehlende_kurse_werden_gemeldet(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Fremd", "XYZ", 0, 1.0, t) for t in self.tage[:-1]])
        tab = sa.auswerten(st, self.kurse)
        self.assertIn("keine Kurse", tab.iloc[0]["Hinweis"])
        self.assertIn("Noch nichts auszuwerten", sa.bericht(tab))

    def test_datei_lesen_letzter_lauf_zaehlt(self):
        r = rg.Regel("SMA 200 (GLD)", "Grundregel", "GLD", v.sma_strategie, [{"sma": 5}], {"sma": 5},
                     {"GLD": self.kurse["GLD"]})
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "stimmen.csv"
            st = rg.stimmen_heute([r], {}, heute=self.tage[-1])
            rg.stimmen_protokollieren(st, datei)
            st[0]["gewicht"] = 0.25                                           # zweiter Lauf am selben Tag
            rg.stimmen_protokollieren(st, datei)
            fehler = dict(st[0], gewicht=None, datum=None, fehler="kaputt")   # Zeile ohne Gewicht
            rg.stimmen_protokollieren([fehler], datei)
            gelesen = sa.stimmen_lesen(datei)
        self.assertEqual(len(gelesen), 1)
        self.assertEqual(gelesen.iloc[0]["regel"], "SMA 200 (GLD)")
        self.assertEqual(gelesen.iloc[0]["gewicht"], 0.25)                    # genau der ZWEITE Lauf, kein anderer

    def test_uebungsregel_ist_im_bericht_als_uebung_zu_erkennen(self):
        zeilen = []
        for t in self.tage[:-1]:
            lauf = f"{t:%Y-%m-%d} 22:00"
            zeilen += [(lauf, "Bestanden", "GLD", 1, 0, 1.0, t), (lauf, "Uebt nur", "SPY", 0, 1, 1.0, t),
                       (lauf, "Schatten", "GLD", 0, 0, 0.0, t)]
        st = pd.DataFrame(zeilen, columns=["lauf", "regel", "ziel", "freigegeben", "uebung", "gewicht", "datum"])
        tab = sa.auswerten(st, self.kurse).set_index("Regel")
        self.assertEqual(tab["freigegeben"].to_dict(), {"Bestanden": "ja", "Uebt nur": "Uebung", "Schatten": "-"})
        self.assertIn("Uebung = handelt mit Spielgeld", sa.bericht(tab.reset_index()))

    def test_aeltere_datei_ohne_spalte_uebung_bleibt_lesbar(self):
        with tempfile.TemporaryDirectory() as d:
            datei = Path(d) / "stimmen.csv"
            datei.write_text("lauf;regel;bereich;ziel;mt5;freigegeben;gewicht;datum;fehler\n"
                             "2026-01-05 22:00;Alt;Test;GLD;XAUUSD;1;1.0;2026-01-05;\n", encoding="utf-8")
            gelesen = sa.stimmen_lesen(datei)
        self.assertEqual((gelesen.iloc[0]["freigegeben"], gelesen.iloc[0]["uebung"]), (1, 0))

    def test_unsicherheit_schrumpft_mit_der_zeit(self):
        self.assertGreater(sa.unsicherheit(0.5, 63), 3.5)                    # ein Vierteljahr: etwa +/- 4
        self.assertLess(sa.unsicherheit(0.5, 252 * 4), 1.1)

    def test_demo_lauf(self):
        with contextlib.redirect_stdout(io.StringIO()):
            text = sa.main(["--demo"])
        self.assertIn("KUENSTLICHE", text)
        self.assertIn("zu kurz", text)
        self.assertIn("ACHTUNG", text)


def zeile(tag, regel="A", ziel="GLD", gewicht="1.0", lauf=None, frei="0", uebung="0", fehler=""):
    """Eine Zeile so, wie stimmen_protokollieren sie schreibt (alle Felder als Text)."""
    lauf = lauf or f"{tag:%Y-%m-%d} 22:15:00"
    return [lauf, regel, "Test", ziel, "XAUUSD", frei, gewicht, f"{tag:%Y-%m-%d}", fehler, uebung]


def schreibe(datei: Path, zeilen, kopf=None, kodierung="utf-8", ende="\r\n"):
    text = ende.join(";".join(z) for z in [kopf or rg.STIMMEN_SPALTEN] + list(zeilen)) + ende
    datei.write_bytes(text.encode(kodierung))


class TestVerstummteRegeln(unittest.TestCase):
    """Fund der zweiten Gegenpruefung (mittel): Schrieb eine Regel nicht mehr mit (umbenannt, entfernt,
    Datenquelle dauerhaft weg), galt ihre LETZTE Stimme bis heute weiter. Sie stand mit hunderten Tagen,
    Rendite und Sharpe in der Tabelle, ohne jeden Hinweis, und schaltete die Warnung fuer alle aus."""

    def setUp(self):
        self.kurse = kurse(["GLD", "SPY"], tage=400)
        self.tage = self.kurse["GLD"].index

    def test_auswertung_endet_am_letzten_eintrag(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Alt", "GLD", 0, 1.0, t) for t in self.tage[:15]])
        e = sa.auswerten(st, self.kurse).iloc[0]
        self.assertEqual(e["Tage"], 14)                                      # frueher: 399
        self.assertEqual(e["bis"], self.tage[14])
        self.assertIn(f"seit {self.tage[14]:%d.%m.%Y} kein Eintrag mehr", e["Hinweis"])
        self.assertIn("zu kurz", e["Hinweis"])
        c = self.kurse["GLD"]["Close"]
        self.assertAlmostEqual(e["Rendite"], c.iloc[14] / c.iloc[0] - 1, delta=0.003)   # nur die gedeckten Tage

    def test_kurze_pause_am_ende_ist_noch_kein_verstummen(self):
        """Wochenende, Feiertag oder ein paar verpasste Abende: Die letzte Stimme gilt weiter wie bisher."""
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Laeuft", "GLD", 0, 1.0, t) for t in self.tage[:-6]])
        e = sa.auswerten(st, self.kurse).iloc[0]
        self.assertEqual(e["Tage"], len(self.tage) - 1)
        self.assertNotIn("kein Eintrag mehr", e["Hinweis"])

    def test_alte_regel_schaltet_die_warnung_nicht_aus(self):
        alt = [(f"{t:%Y-%m-%d} 22:00", "Alte Regel", "GLD", 0, 1.0, t) for t in self.tage[:300]]
        neu = [(f"{t:%Y-%m-%d} 22:00", "Neue Regel", "SPY", 0, 1.0, t) for t in self.tage[-31:]]
        tab = sa.auswerten(stimmen(alt + neu), self.kurse).set_index("Regel")
        self.assertEqual((tab.loc["Alte Regel", "Tage"], tab.loc["Neue Regel", "Tage"]), (299, 30))
        self.assertNotIn("zu kurz", tab.loc["Alte Regel", "Hinweis"])
        text = sa.bericht(tab.reset_index())
        self.assertIn("ACHTUNG: Erst 30 Handelstage", text)                  # frueher fehlte der Block ganz

    def test_warnung_nennt_die_kurzen_unter_den_laufenden_regeln(self):
        lang = [(f"{t:%Y-%m-%d} 22:00", "Lang", "GLD", 0, 1.0, t) for t in self.tage]
        kurz = [(f"{t:%Y-%m-%d} 22:00", "Kurz", "SPY", 0, 1.0, t) for t in self.tage[-31:]]
        text = sa.bericht(sa.auswerten(stimmen(lang + kurz), self.kurse))
        self.assertIn("ACHTUNG: 1 von 2 laufenden Regeln haben erst 30 Handelstage", text)

    def test_keine_warnung_wenn_alle_laufenden_regeln_lang_genug_laufen(self):
        lang = [(f"{t:%Y-%m-%d} 22:00", "Lang", "GLD", 0, 1.0, t) for t in self.tage]
        self.assertNotIn("ACHTUNG", sa.bericht(sa.auswerten(stimmen(lang), self.kurse)))

    def test_schreibt_keine_regel_mehr_mit_sagt_der_bericht_das(self):
        st = stimmen([(f"{t:%Y-%m-%d} 22:00", "Alt", "GLD", 0, 1.0, t) for t in self.tage[:300]])
        text = sa.bericht(sa.auswerten(st, self.kurse))
        self.assertIn(f"ACHTUNG: Seit dem {self.tage[299]:%d.%m.%Y} hat keine Regel mehr einen Eintrag", text)
        self.assertIn("paper_trading_mt5.py --handeln", text)

    def test_korb_endet_wenn_ein_markt_verstummt(self):
        """Ein Markt des Korbs hat jeden Abend einen Fehler: Sein letztes Gewicht galt frueher endlos weiter."""
        zeilen = []
        for i, t in enumerate(self.tage[:-1]):
            zeilen.append((f"{t:%Y-%m-%d} 22:00", "Korb", "GLD", 0, 0.5, t))
            if i < 20:
                zeilen.append((f"{t:%Y-%m-%d} 22:00", "Korb", "SPY", 0, 0.5, t))
        e = sa.auswerten(stimmen(zeilen), self.kurse).iloc[0]
        self.assertEqual(e["Tage"], 19)
        self.assertIn(f"seit {self.tage[19]:%d.%m.%Y} kein Eintrag mehr fuer SPY", e["Hinweis"])

    def test_spaeter_dazugekommener_markt_ist_keine_luecke(self):
        zeilen = []
        for i, t in enumerate(self.tage[:-1]):
            zeilen.append((f"{t:%Y-%m-%d} 22:00", "Korb", "GLD", 0, 0.5, t))
            if i >= 100:
                zeilen.append((f"{t:%Y-%m-%d} 22:00", "Korb", "SPY", 0, 0.5, t))
        e = sa.auswerten(stimmen(zeilen), self.kurse).iloc[0]
        self.assertEqual((e["Tage"], e["Hinweis"]), (len(self.tage) - 1, ""))

    def test_luecke_eines_einzelnen_marktes_wird_gemeldet(self):
        zeilen = []
        for i, t in enumerate(self.tage[:-1]):
            zeilen.append((f"{t:%Y-%m-%d} 22:00", "Korb", "GLD", 0, 0.5, t))
            if not 50 <= i < 90:
                zeilen.append((f"{t:%Y-%m-%d} 22:00", "Korb", "SPY", 0, 0.5, t))
        e = sa.auswerten(stimmen(zeilen), self.kurse).iloc[0]
        self.assertIn("Luecke von", e["Hinweis"])                            # frueher: kein Wort

    def test_entscheidung_an_einem_tag_ohne_gemeinsamen_kurs_wird_gemeldet(self):
        """Fund (niedrig): Fehlt einem Markt des Korbs an einem Tag der Kurs, wird die Entscheidung dieses
        Abends nicht oder erst spaeter gehandelt. Das steht jetzt wenigstens dabei."""
        k = {"GLD": self.kurse["GLD"], "SPY": self.kurse["SPY"].drop(self.tage[21])}
        zeilen = []
        for t in self.tage[:-1]:
            zeilen += [(f"{t:%Y-%m-%d} 22:00", "Korb", "GLD", 0, 0.5, t)]
            if t != self.tage[21]:
                zeilen += [(f"{t:%Y-%m-%d} 22:00", "Korb", "SPY", 0, 0.5, t)]
        e = sa.auswerten(stimmen(zeilen), k).iloc[0]
        self.assertEqual(e["ohne gemeinsamen Kurs"], 1)
        self.assertIn("1 Entscheidung(en) an Tagen ohne Kurs aller Maerkte", e["Hinweis"])
        ohne = sa.auswerten(stimmen(zeilen), self.kurse).iloc[0]
        self.assertEqual(ohne["ohne gemeinsamen Kurs"], 0)


class TestWirksamAbDemLauf(unittest.TestCase):
    """Fund der Bestandsaufnahme vom 21.11.2026: Im Schatten zaehlte nur das Datum der Stimme. Ein Lauf, der
    spaeter schrieb, als das Datum sagt, wirkte rueckwirkend: Die Auswertung handelte an Tagen, an denen es
    die Stimme noch nicht gab. Jetzt zaehlt eine Stimme fruehestens ab dem Tag ihres Laufs."""

    def setUp(self):
        self.kurse = kurse(["GLD"])
        self.tage = self.kurse["GLD"].index
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        self.datei = Path(self.ordner.name) / "regeln_stimmen.csv"

    def _rendite(self, zeilen):
        return sa.auswerten(stimmen(zeilen), self.kurse).iloc[0]["Rendite"]

    def _spaet(self, tag_daten: int, tag_lauf: int):
        """Bis Tag 39 nicht investiert. Dann eine Stimme 'investiert' mit Daten vom Tag tag_daten, geschrieben
        am Abend von Tag tag_lauf. Danach schreibt die Regel jeden Abend puenktlich weiter."""
        t = self.tage
        return ([(f"{t[i]:%Y-%m-%d} 22:00", "Spaet", "GLD", 0, 0.0, t[i]) for i in range(40)]
                + [(f"{t[tag_lauf]:%Y-%m-%d} 22:00", "Spaet", "GLD", 0, 1.0, t[tag_daten])]
                + [(f"{t[i]:%Y-%m-%d} 22:00", "Spaet", "GLD", 0, 1.0, t[i]) for i in range(tag_lauf + 1, len(t) - 1)])

    def test_verspaeteter_lauf_wirkt_nicht_rueckwirkend(self):
        c = self.kurse["GLD"]["Close"]
        puenktlich = self._rendite(self._spaet(40, 40))
        spaet = self._rendite(self._spaet(40, 43))               # Daten vom Tag 40, geschrieben am Tag 43
        self.assertAlmostEqual(puenktlich, c.iloc[-1] / c.iloc[40] - 1, delta=0.003)
        # Die spaete Stimme verdient erst ab der Eroeffnung von Tag 44 (= Schluss von Tag 43)
        self.assertAlmostEqual(spaet, c.iloc[-1] / c.iloc[43] - 1, delta=0.003)
        self.assertLess(spaet, puenktlich - 0.005)               # frueher waren beide gleich
        # Sie ist genau so gut wie eine Stimme, deren Daten auch vom Tag 43 sind
        self.assertEqual(spaet, self._rendite(self._spaet(43, 43)))

    def test_lauf_ohne_die_laufende_tageskerze_zaehlt_ab_dem_tag_des_laufs(self):
        """Der haeufige Fall: Der Lauf hat am Abend nur die Kerze von gestern. Vorher wurde schon zur
        Eroeffnung von heute gehandelt, also Stunden bevor die Stimme geschrieben war."""
        c = self.kurse["GLD"]["Close"]
        gestern = self._rendite(self._spaet(39, 40))
        self.assertAlmostEqual(gestern, c.iloc[-1] / c.iloc[40] - 1, delta=0.003)
        self.assertEqual(gestern, self._rendite(self._spaet(40, 40)))

    def test_datum_nach_dem_lauf_und_lauf_ohne_uhrzeit_bleiben_beim_datum(self):
        datum = pd.Series(pd.to_datetime(["2026-03-10", "2026-03-10", "2026-03-10"]))
        lauf = pd.Series(["2026-03-09 22:00:00", "", "2026-03-13 08:00:00"])
        self.assertEqual(sa.wirksam_ab(datum, lauf).dt.strftime("%Y-%m-%d").tolist(),
                         ["2026-03-10", "2026-03-10", "2026-03-13"])

    def test_alte_daten_an_mehreren_abenden_ueberschreiben_sich_nicht_rueckwirkend(self):
        """Dieselben alten Daten (Datum 01.09.), aber die Regel sagt am 07.09. etwas anderes als am 01.09.
        Vorher blieb nur die letzte Stimme uebrig und galt ab dem 01.09. Jetzt gilt jede ab ihrem Lauf."""
        t = pd.bdate_range("2026-09-01", periods=10)
        schreibe(self.datei, [zeile(t[0], gewicht="0.0", lauf="2026-09-01 22:15:00"),
                              zeile(t[0], gewicht="1.0", lauf="2026-09-07 22:15:00")])
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(gelesen["gewicht"].tolist(), [0.0, 1.0])
        self.assertEqual(gelesen["wirksam"].dt.strftime("%Y-%m-%d").tolist(), ["2026-09-01", "2026-09-07"])
        hinweis, = gelesen.attrs["hinweise"]
        self.assertIn("1 Stimme(n) wurden mehr als 3 Tage nach dem Datum ihrer Daten geschrieben", hinweis)
        self.assertIn("Daten vom 01.09.2026, Lauf am 07.09.2026", hinweis)
        self.assertIn("nicht rueckwirkend", hinweis)
        g = sa.gewichte_je_regel(gelesen)["A"]["GLD"]
        self.assertEqual(g.to_dict(), {pd.Timestamp("2026-09-01"): 0.0, pd.Timestamp("2026-09-07"): 1.0})

    def test_zeile_ohne_lesbare_uhrzeit_sagt_dass_sie_ab_ihrem_datum_zaehlt(self):
        """Fund der Gegenpruefung vom 21.11.2026: Ohne lesbaren Lauf zaehlt eine Zeile ab ihrem Datum, kann
        also vor ihrem Schreiben wirken. Der Hinweis nannte nur die Reihenfolge bei mehreren Laeufen."""
        t = pd.bdate_range("2026-09-01", periods=10)
        schreibe(self.datei, [zeile(t[0], lauf="2026-09-07T22:15:00"), zeile(t[1])])
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(gelesen["wirksam"].dt.strftime("%Y-%m-%d").tolist(), ["2026-09-01", "2026-09-02"])
        hinweis, = gelesen.attrs["hinweise"]
        self.assertIn("1 Zeile(n) haben in der Spalte lauf keine lesbare Uhrzeit. Sie zaehlen ab ihrem Datum",
                      hinweis)
        self.assertIn("besser aussehen lassen", hinweis)
        # Weicht sie am selben Tag einer Zeile mit Uhrzeit, zaehlt sie nicht und wird nicht genannt
        schreibe(self.datei, [zeile(t[0], gewicht="1.0"), zeile(t[0], gewicht="0.0", lauf="spaeter am Abend")])
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(gelesen["gewicht"].tolist(), [1.0])
        self.assertEqual(gelesen.attrs["hinweise"], [])

    def test_lauf_am_wochenende_zaehlt_ab_montag_und_ist_damit_einen_tag_zu_vorsichtig(self):
        """Bewusst so: Ohne Boersenkalender weiss die Auswertung nicht, dass am Samstag kein Handel war.
        Die Stimme steht am Samstag, gilt ab der Zeile vom Montag und wird am Dienstag gehandelt."""
        t, c = self.tage, self.kurse["GLD"]["Close"]
        freitag = next(i for i in range(40, 50) if t[i].dayofweek == 4)
        samstag = t[freitag] + pd.Timedelta(days=1)
        zeilen = ([(f"{t[i]:%Y-%m-%d} 22:00", "WE", "GLD", 0, 0.0, t[i]) for i in range(freitag)]
                  + [(f"{samstag:%Y-%m-%d} 10:00", "WE", "GLD", 0, 1.0, t[freitag])]
                  + [(f"{t[i]:%Y-%m-%d} 22:00", "WE", "GLD", 0, 1.0, t[i]) for i in range(freitag + 2, len(t) - 1)])
        e = sa.auswerten(stimmen(zeilen), self.kurse).iloc[0]
        self.assertAlmostEqual(e["Rendite"], c.iloc[-1] / c.iloc[freitag + 1] - 1, delta=0.003)
        self.assertLess(e["Rendite"], c.iloc[-1] / c.iloc[freitag] - 1 - 0.003)      # nicht schon ab Montag frueh
        self.assertIn("1 Entscheidung(en) an Tagen ohne Kurs aller Maerkte", e["Hinweis"])


class TestDateiLesen(unittest.TestCase):
    """Funde der zweiten Gegenpruefung rund um regeln_stimmen.csv: in Excel gespeichert (mittel), zwei
    Laeufe in derselben Minute, Namen wie NA oder None, halbe Zeilen (alle niedrig bis mittel)."""

    def setUp(self):
        self.tage = pd.bdate_range("2026-09-01", periods=40)
        self.ordner = tempfile.TemporaryDirectory()
        self.addCleanup(self.ordner.cleanup)
        self.datei = Path(self.ordner.name) / "regeln_stimmen.csv"

    def test_gleiche_uhrzeit_die_hintere_zeile_zaehlt(self):
        """Frueher wurde nach dem Text der Spalte lauf sortiert, und zwar nicht stabil: Bei 37 von 40
        Regeln blieb der ERSTE Lauf uebrig."""
        t = self.tage[0]
        erster = [zeile(t, regel=f"R{i:02d}", gewicht="0.0", lauf="2026-09-01 22:15") for i in range(40)]
        zweiter = [zeile(t, regel=f"R{i:02d}", gewicht="1.0", lauf="2026-09-01 22:15") for i in range(40)]
        schreibe(self.datei, erster + zweiter)
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(gelesen["gewicht"].tolist(), [1.0] * 40)

    def test_spaeterer_lauf_zaehlt_auch_wenn_er_in_der_datei_weiter_vorn_steht(self):
        """Wurde die Datei umsortiert (z. B. in Excel), entscheidet die Uhrzeit des Laufs."""
        t = self.tage[0]
        schreibe(self.datei, [zeile(t, gewicht="0.25", lauf="2026-09-01 23:00:05"),
                              zeile(t, gewicht="1.0", lauf="2026-09-01 22:15:00")])
        self.assertEqual(sa.stimmen_lesen(self.datei)["gewicht"].tolist(), [0.25])

    def test_schreiber_schreibt_sekunden_und_ein_datum_ohne_uhrzeit(self):
        r = rg.Regel("SMA 200 (GLD)", "Grundregel", "GLD", v.sma_strategie, [{"sma": 5}], {"sma": 5},
                     kurse(["GLD"]))
        rg.stimmen_protokollieren(rg.stimmen_heute([r], {}, heute=pd.Timestamp("2026-04-24")), self.datei)
        _, zeilen, _ = rg.protokoll_zeilen(self.datei)
        self.assertRegex(zeilen[0][0], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        self.assertRegex(zeilen[0][7], r"^\d{4}-\d{2}-\d{2}$")

    def test_namen_wie_na_none_null_nan_bleiben_erhalten(self):
        """pandas liest diese Texte von sich aus als 'leer'. Die Regel verschwand dann still, und mit dem
        (echten) Yahoo-Symbol NA brach das ganze Programm beim Sortieren der Maerkte ab."""
        namen = ["NA", "None", "null", "nan", "N/A", "NULL", "TRUE", "123"]
        schreibe(self.datei, [zeile(t, regel=n) for n in namen for t in self.tage[:3]]
                 + [zeile(t, regel="Ticker NA", ziel="NA") for t in self.tage[:3]])
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(sorted(gelesen["regel"].unique()), sorted(namen + ["Ticker NA"]))
        self.assertEqual(sorted(gelesen["ziel"].unique()), ["GLD", "NA"])     # sortieren geht: alles Text
        self.assertEqual(gelesen.attrs["hinweise"], [])

    def test_zeilen_ohne_namen_werden_gezaehlt_statt_still_weggelassen(self):
        schreibe(self.datei, [zeile(self.tage[0]), zeile(self.tage[1], regel=""), zeile(self.tage[2], ziel=" ")])
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(len(gelesen), 1)
        self.assertIn("2 Zeile(n) ohne Regelname oder ohne Markt", " ".join(gelesen.attrs["hinweise"]))

    def in_excel_gespeichert(self, zeilen):
        """So schreibt ein deutsches Excel die Datumsspalten zurueck: 01.09.2026 und 01.09.2026 22:15."""
        neu = []
        for z in zeilen:
            lauf, datum = pd.Timestamp(z[0]), pd.Timestamp(z[7])
            neu.append([f"{lauf:%d.%m.%Y %H:%M}"] + z[1:7] + [f"{datum:%d.%m.%Y}"] + z[8:])
        return neu

    def test_in_excel_gespeichert_liest_dasselbe_wie_vorher(self):
        """Fund (mittel): '01.09.2026' wurde als Monat.Tag gelesen. Mit Tagen nach dem 12. stuerzte die
        Auswertung dauerhaft ab; mit Tagen bis zum 12. rechnete sie still mit vertauschtem Tag und Monat."""
        zeilen = [zeile(t, gewicht=str(float(i % 3 == 0))) for i, t in enumerate(self.tage)]
        schreibe(self.datei, zeilen)
        vorher = sa.stimmen_lesen(self.datei)
        schreibe(self.datei, self.in_excel_gespeichert(zeilen))
        nachher = sa.stimmen_lesen(self.datei)
        self.assertEqual(nachher["datum"].tolist(), vorher["datum"].tolist())
        self.assertEqual(nachher["gewicht"].tolist(), vorher["gewicht"].tolist())
        self.assertEqual(nachher["datum"].iloc[0], pd.Timestamp("2026-09-01"))     # nicht der 9. Januar
        hinweis = " ".join(nachher.attrs["hinweise"])
        self.assertIn("40 Zeile(n) stehen im deutschen Datumsformat", hinweis)
        self.assertIn("nie speichern", hinweis)

    def test_kurze_datei_nur_mit_tagen_bis_zum_12_wird_nicht_vertauscht(self):
        zeilen = [zeile(t) for t in self.tage[:8]]                           # 1. bis 10. September
        schreibe(self.datei, self.in_excel_gespeichert(zeilen))
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(gelesen["datum"].tolist(), list(self.tage[:8]))

    def test_gemischte_datei_nach_excel_und_weiteren_abenden(self):
        alt, neu = [zeile(t) for t in self.tage[:20]], [zeile(t) for t in self.tage[20:]]
        schreibe(self.datei, self.in_excel_gespeichert(alt) + neu)
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(gelesen["datum"].tolist(), list(self.tage))
        self.assertEqual(gelesen["lauf"].is_monotonic_increasing, True)       # beide Schreibweisen richtig geordnet

    def test_unbekanntes_datumsformat_wird_nicht_geraten(self):
        zeilen = [zeile(t) for t in self.tage[:5]]
        zeilen[1][7], zeilen[2][7], zeilen[3][7] = "9/2/2026", "02.09.26", "2026-09-04 00:00"
        schreibe(self.datei, zeilen)
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(gelesen["datum"].tolist(), [self.tage[0], self.tage[4]])
        hinweis = " ".join(gelesen.attrs["hinweise"])
        self.assertIn("3 Zeile(n) haben ein Datum oder ein Gewicht, das sich nicht sicher lesen laesst", hinweis)
        self.assertIn("9/2/2026", hinweis)

    def test_verdorbenes_gewicht_wird_gezaehlt(self):
        """Excel kann aus 0.125 die Zahl 125 machen oder aus 1.5 ein Datum. So etwas ist kein Gewicht."""
        zeilen = [zeile(t) for t in self.tage[:5]]
        zeilen[1][6], zeilen[2][6], zeilen[3][6] = "125", "01. Mai", "0,5"
        schreibe(self.datei, zeilen)
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(gelesen["gewicht"].tolist(), [1.0, 0.5, 1.0])        # 0,5 mit Komma ist eindeutig
        self.assertIn("2 Zeile(n) haben ein Datum oder ein Gewicht", " ".join(gelesen.attrs["hinweise"]))

    def test_halbe_zeile_verdirbt_nur_sich_selbst(self):
        """Fund (mittel): Brach ein Lauf mitten im Schreiben ab, klebte der naechste Lauf seine erste Zeile
        an die halbe. Die Auswertung stuerzte dann ab, bis jemand die Zeile von Hand loeschte."""
        schreibe(self.datei, [zeile(self.tage[0])])
        with self.datei.open("ab") as f:
            f.write(b"2026-09-02 22:15:00;A;Test;GLD;XAUUSD")                 # Abbruch mitten in der Zeile
        r = rg.Regel("B", "Test", "GLD", v.sma_strategie, [{"sma": 5}], {"sma": 5}, kurse(["GLD"]))
        rg.stimmen_protokollieren(rg.stimmen_heute([r], {}, heute=pd.Timestamp("2026-04-24")), self.datei)
        gelesen = sa.stimmen_lesen(self.datei)
        self.assertEqual(sorted(gelesen["regel"]), ["A", "B"])                # die neue Zeile ist heil
        self.assertIn("1 Zeile(n) haben eine falsche Zahl von Feldern", " ".join(gelesen.attrs["hinweise"]))

    def test_schon_verklebte_zeile_laesst_die_auswertung_nicht_abstuerzen(self):
        schreibe(self.datei, [zeile(self.tage[0])])
        with self.datei.open("ab") as f:
            f.write(b"2026-09-02 22:15;B;Test;GLD;XAUUSD" + ";".join(zeile(self.tage[2])).encode() + b"\r\n")
        gelesen = sa.stimmen_lesen(self.datei)                                # frueher: ParserError
        self.assertEqual(len(gelesen), 1)

    def test_bom_und_ansi_von_excel_sind_lesbar(self):
        for kodierung in ("utf-8-sig", "cp1252"):
            with self.subTest(kodierung=kodierung):
                schreibe(self.datei, [zeile(self.tage[0], regel="Gro\u00dfe Regel", fehler="\u00fc")],
                         kodierung=kodierung)
                self.assertEqual(sa.stimmen_lesen(self.datei)["regel"].tolist(), ["Gro\u00dfe Regel"])

    def test_fehlende_spalte_gibt_eine_deutsche_meldung(self):
        schreibe(self.datei, [["x", "y"]], kopf=["Spalte1", "Spalte2"])
        with self.assertRaises(sa.StimmenFehler) as fehler:
            sa.stimmen_lesen(self.datei)
        self.assertIn("nicht mehr die erwartete Kopfzeile", str(fehler.exception))

    def test_leere_datei_ist_kein_fehler(self):
        self.datei.write_bytes(b"")
        self.assertTrue(sa.stimmen_lesen(self.datei).empty)

    def test_nachtrag_wird_mitgelesen(self):
        schreibe(self.datei, [zeile(self.tage[0])])
        schreibe(rg.nachtrag_datei(self.datei), [zeile(self.tage[1])])
        self.assertEqual(sa.stimmen_lesen(self.datei)["datum"].tolist(), list(self.tage[:2]))

    def haupt_lauf(self, kurse_dict):
        """main() ohne Internet: Stimmen aus self.datei, Kurse aus kurse_dict."""
        import alternativ.basis as basis
        aus = io.StringIO()
        with mock.patch.object(sa, "STIMMEN_DATEI", self.datei), \
                mock.patch.object(sa, "BERICHT_DATEI", Path(self.ordner.name) / "schatten_bericht.txt"), \
                mock.patch.object(basis, "lade_kurse", lambda ticker, start=None: {t: kurse_dict[t] for t in ticker}), \
                contextlib.redirect_stdout(aus):
            return sa.main([])

    def test_ganzer_lauf_mit_ticker_na_und_hinweisen_im_bericht(self):
        k = kurse(["GLD", "NA"], tage=60, start="2026-09-01")
        zeilen = [zeile(t) for t in self.tage] + [zeile(t, regel="Ticker NA", ziel="NA") for t in self.tage]
        zeilen[3][7] = "9/4/2026"
        schreibe(self.datei, zeilen)
        text = self.haupt_lauf(k)                                             # frueher: TypeError beim Sortieren
        self.assertIn("Ticker NA", text)
        self.assertIn("ACHTUNG zur Datei regeln_stimmen.csv: 1 Zeile(n) haben ein Datum oder ein Gewicht", text)
        self.assertEqual((Path(self.ordner.name) / "schatten_bericht.txt").read_text(encoding="utf-8"), text)

    def test_ganzer_lauf_mit_veraenderter_kopfzeile_erklaert_was_los_ist(self):
        schreibe(self.datei, [["x", "y"]], kopf=["Spalte1", "Spalte2"])
        text = self.haupt_lauf({})
        self.assertIn("laesst sich nicht lesen", text)
        self.assertIn("Kopfzeile", text)


if __name__ == "__main__":
    unittest.main()
