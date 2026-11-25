"""
Tests fuer den Laufzettel (laufzettel.py), ohne Internet und nur mit kuenstlichen Zahlen.
Start:  python -m unittest test_laufzettel.py -v
"""
import contextlib
import gzip
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

import laufzettel as lz


def kurse(tage=300, seed=1, start="2015-01-05") -> pd.DataFrame:
    """Kuenstliche Kurstabelle mit krummen Zahlen (alle Nachkommastellen belegt) und einer Ganzzahl-Spalte."""
    rng = np.random.default_rng(seed)
    close = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, tage)))
    tabelle = pd.DataFrame({"Open": close * (1 + rng.normal(0, 0.002, tage)), "Close": close,
                            "Volume": rng.integers(1000, 9_000_000, tage)},
                           index=pd.bdate_range(start, periods=tage, name="Date"))
    tabelle.iloc[5, 0] = np.nan                      # eine Luecke, wie sie Yahoo manchmal liefert
    return tabelle


class TestFingerabdruck(unittest.TestCase):
    def test_gleiche_tabelle_gleicher_abdruck_und_jede_aenderung_ein_anderer(self):
        a = kurse()
        self.assertEqual(lz.abdruck(a), lz.abdruck(a.copy()))
        self.assertEqual(len(lz.abdruck(a)), 16)
        winzig = a.copy()
        winzig.iloc[100, 1] = np.nextafter(winzig.iloc[100, 1], np.inf)      # die kleinste moegliche Aenderung
        self.assertNotEqual(lz.abdruck(a), lz.abdruck(winzig))
        self.assertNotEqual(lz.abdruck(a), lz.abdruck(a.iloc[:-1]))          # eine Zeile weniger
        verschoben = a.copy()
        verschoben.index = verschoben.index + pd.Timedelta(days=7)           # gleiche Zahlen, andere Tage
        self.assertNotEqual(lz.abdruck(a), lz.abdruck(verschoben))

    def test_stand_nennt_zeilen_tage_spalten(self):
        a = kurse(tage=300)
        s = lz.stand(a)
        self.assertEqual((s["zeilen"], s["von"], s["spalten"], s["reihe"], s["tage"]),
                         (300, "2015-01-05", ["Open", "Close", "Volume"], False, True))
        self.assertEqual(s["bis"], f"{a.index[-1]:%Y-%m-%d}")
        self.assertEqual(s["abdruck"], lz.abdruck(a))
        reihe = lz.stand(a["Close"])
        self.assertEqual((reihe["reihe"], reihe["spalten"]), (True, ["Close"]))
        leer = lz.stand(a.iloc[:0])
        self.assertEqual((leer["zeilen"], leer["von"], leer["bis"]), (0, None, None))
        json.dumps(s)                                # der Stand muss sich als JSON schreiben lassen

    def test_dateiname_ohne_stoerende_zeichen(self):
        self.assertEqual(lz.datei_name("GC=F", "abc"), "GC_F_abc.csv.gz")
        self.assertEqual(lz.datei_name("^GSPC", "abc"), "_GSPC_abc.csv.gz")
        self.assertEqual(lz.datei_name("alt:oel", "abc"), "alt_oel_abc.csv.gz")
        self.assertEqual(lz.datei_name("DX-Y.NYB", "abc"), "DX-Y.NYB_abc.csv.gz")


class TestArchiv(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.archiv = Path(self.tmp.name) / lz.ARCHIV

    def tearDown(self):
        self.tmp.cleanup()

    def test_auftauen_warnt_nicht_und_uebersteht_den_wegfall_der_angabe(self):
        """pandas 3.1 warnt, dass float_precision wegfaellt. Die Warnung bleibt stumm, und ohne die Angabe
        (spaeteres pandas) wird trotzdem gelesen."""
        import warnings
        a = kurse(tage=300, seed=3)
        eintrag = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            pd.testing.assert_frame_equal(lz.auftauen("SPY", eintrag, self.archiv), a, check_exact=True,
                                          check_freq=False)
        echt = pd.read_csv

        def ohne_angabe(*args, **kwargs):
            if "float_precision" in kwargs:
                raise TypeError("read_csv() got an unexpected keyword argument 'float_precision'")
            return echt(*args, float_precision="round_trip", **kwargs)     # so genau liest pandas dann von selbst
        with mock.patch.object(lz.pd, "read_csv", ohne_angabe):
            pd.testing.assert_frame_equal(lz.auftauen("SPY", eintrag, self.archiv), a, check_exact=True,
                                          check_freq=False)

    def test_einfrieren_und_auftauen_liefert_genau_dieselbe_tabelle(self):
        """Der Kern: Eine Nachrechnung mit eingefrorenen Kursen ist nur dann dieselbe Rechnung, wenn jede Zahl
        bis zur letzten Stelle zurueckkommt."""
        a = kurse(tage=3000, seed=7)
        eintrag = lz.einfrieren({"GC=F": a}, self.archiv)["GC=F"]
        self.assertNotIn("nicht_abgelegt", eintrag)
        self.assertTrue((self.archiv / eintrag["datei"]).exists())
        zurueck = lz.auftauen("GC=F", eintrag, self.archiv)
        pd.testing.assert_frame_equal(zurueck, a, check_exact=True, check_freq=False)
        self.assertEqual(zurueck.index.name, "Date")
        self.assertEqual(lz.abdruck(zurueck), eintrag["abdruck"])

    def test_eine_reihe_kommt_als_reihe_mit_namen_zurueck(self):
        reihe = kurse(seed=3)["Close"].rename("alt:oel")
        eintrag = lz.einfrieren({"alt:oel": reihe}, self.archiv)["alt:oel"]
        self.assertNotIn("nicht_abgelegt", eintrag)
        zurueck = lz.auftauen("alt:oel", eintrag, self.archiv)
        pd.testing.assert_series_equal(zurueck, reihe, check_exact=True, check_freq=False)

    def test_zahlenart_der_spalten_und_der_tage_kommt_zurueck(self):
        """Im Text der Tabelle steht nicht, ob eine Spalte float32 oder float64 ist und ob die Tage in Sekunden
        oder Nanosekunden gezaehlt werden. Beides steht deshalb im Zettel und wird beim Zurueckholen gesetzt."""
        a = kurse(seed=5)
        a["Close"] = a["Close"].astype("float32")
        a["Sitz"] = "NYSE"
        for einheit in ("s", "us", "ns"):
            b = a.copy()
            b.index = b.index.as_unit(einheit)
            eintrag = lz.einfrieren({"SPY": b}, self.archiv)["SPY"]
            self.assertNotIn("nicht_abgelegt", eintrag, einheit)
            self.assertEqual(eintrag["index_art"], f"datetime64[{einheit}]")
            zurueck = lz.auftauen("SPY", eintrag, self.archiv)
            self.assertEqual(str(zurueck.index.dtype), f"datetime64[{einheit}]")
            self.assertEqual([str(x) for x in zurueck.dtypes], [str(x) for x in b.dtypes])
            pd.testing.assert_frame_equal(zurueck, b, check_exact=True, check_freq=False)

    def test_gleiche_tabelle_wird_nur_einmal_abgelegt_eine_geaenderte_daneben(self):
        a = kurse(seed=1)
        erste = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
        datei = self.archiv / erste["datei"]
        inhalt, zeit = datei.read_bytes(), datei.stat().st_mtime_ns
        zweite = lz.einfrieren({"SPY": a.copy()}, self.archiv)["SPY"]
        self.assertEqual(zweite, erste)
        self.assertEqual((datei.read_bytes(), datei.stat().st_mtime_ns), (inhalt, zeit))   # nicht neu geschrieben
        b = a.copy()
        b.iloc[-1, 1] += 0.01                        # Yahoo hat einen alten Kurs nachtraeglich geaendert
        dritte = lz.einfrieren({"SPY": b}, self.archiv)["SPY"]
        self.assertNotEqual(dritte["datei"], erste["datei"])
        self.assertEqual(len(list(self.archiv.iterdir())), 2)
        self.assertEqual(sorted(p.suffix for p in self.archiv.iterdir()), [".gz", ".gz"])   # keine halbe Datei
        # die alte Fassung ist weiter da und unveraendert
        pd.testing.assert_frame_equal(lz.auftauen("SPY", erste, self.archiv), a, check_exact=True, check_freq=False)

    def test_derselbe_inhalt_ergibt_dieselbe_datei_auf_jedem_rechner(self):
        """Im gepackten Archiv steht keine Uhrzeit: Zwei Laeufe mit denselben Kursen erzeugen dieselben Bytes."""
        a = kurse(seed=2)
        eintrag = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
        andere = Path(self.tmp.name) / "anderer_rechner"
        lz.einfrieren({"SPY": a}, andere)
        self.assertEqual((self.archiv / eintrag["datei"]).read_bytes(), (andere / eintrag["datei"]).read_bytes())

    def test_ohne_archiv_wird_nur_gemessen(self):
        eintrag = lz.einfrieren({"SPY": kurse()}, None)["SPY"]
        self.assertEqual(eintrag["zeilen"], 300)
        self.assertNotIn("datei", eintrag)
        self.assertFalse(self.archiv.exists())

    def test_was_keine_tabelle_ist_steht_mit_grund_im_zettel(self):
        ergebnis = lz.einfrieren({"SPY": kurse(), "modell": {"gewichte": [1, 2]}}, self.archiv)
        self.assertEqual(ergebnis["modell"], {"nicht_abgelegt": "keine Tabelle (dict)"})
        self.assertIn("datei", ergebnis["SPY"])

    def test_tabelle_die_nicht_genau_zurueckkommt_wird_gemeldet_statt_still_verfaelscht(self):
        """Zwei Kopfzeilen (so liefert Yahoo manchmal mehrere Maerkte): Das Zurueckholen ergaebe eine andere
        Tabelle. Dann darf sie nicht als eingefroren gelten."""
        a = kurse()
        a.columns = pd.MultiIndex.from_product([["SPY"], a.columns])
        eintrag = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
        self.assertIn("nicht_abgelegt", eintrag)

    def test_beschaedigte_datei_im_archiv_wird_beim_naechsten_einfrieren_ersetzt(self):
        """Fund der Gegenpruefung zu Etappe 3: Eine halb kopierte Datei blieb fuer immer liegen, und jede spaetere
        Ablage derselben Tabelle galt als nicht eingefroren, obwohl der richtige Inhalt im Speicher lag."""
        a = kurse(seed=4)
        eintrag = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
        datei = self.archiv / eintrag["datei"]
        gut = datei.read_bytes()
        datei.write_bytes(gut[: len(gut) // 3])
        wieder = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
        self.assertNotIn("nicht_abgelegt", wieder)
        self.assertEqual(wieder["ersetzt"], "beschaedigte Datei im Archiv neu geschrieben")
        self.assertEqual(datei.read_bytes(), gut)
        pd.testing.assert_frame_equal(lz.auftauen("SPY", wieder, self.archiv), a, check_exact=True, check_freq=False)

    def test_jedes_umgekippte_byte_wird_erkannt_und_ersetzt(self):
        """Fund der Pruefung der Reparaturen vom 21.11.2026: Mitten im gepackten Inhalt beschaedigt (Kopie vom
        USB-Stick, Bitfehler) warf das Lesen zlib.error. Das wurde nicht abgefangen: Der ganze Laufzettel des
        Laufs fiel aus, und die Datei wurde nie ersetzt."""
        a = kurse(seed=4)
        eintrag = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
        datei = self.archiv / eintrag["datei"]
        gut = datei.read_bytes()
        # Kopf und Ende ganz, dazwischen jedes 13. Byte (alle Bytes dauern eine Minute)
        stellen = sorted(set(range(64)) | set(range(64, len(gut) - 64, 13)) | set(range(len(gut) - 64, len(gut))))
        for stelle in stellen:
            with self.subTest(stelle=stelle):
                kaputt = bytearray(gut)
                kaputt[stelle] ^= 0xFF
                datei.write_bytes(bytes(kaputt))
                if 4 <= stelle <= 9:                  # Zeit, Packstufe und System im gzip-Kopf: Inhalt bleibt gleich
                    pd.testing.assert_frame_equal(lz.auftauen("SPY", eintrag, self.archiv), a, check_exact=True,
                                                  check_freq=False)
                    continue
                with self.assertRaises(lz.ArchivFehler):
                    lz.auftauen("SPY", eintrag, self.archiv)
                wieder = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
                self.assertNotIn("nicht_abgelegt", wieder)
                self.assertEqual(datei.read_bytes(), gut)

    def test_veraenderte_fehlende_oder_kaputte_datei_faellt_auf(self):
        a = kurse()
        eintrag = lz.einfrieren({"SPY": a}, self.archiv)["SPY"]
        datei = self.archiv / eintrag["datei"]
        gut = datei.read_bytes()
        geaendert = a.copy()
        geaendert.iloc[10, 1] += 1.0
        datei.write_bytes(gzip.compress(lz.tabelle_als_text(geaendert), mtime=0))
        with self.assertRaisesRegex(lz.ArchivFehler, "wurde veraendert"):
            lz.auftauen("SPY", eintrag, self.archiv)
        datei.write_bytes(gut[: len(gut) // 2])       # halbe Datei (Platte voll, Kopie abgebrochen)
        with self.assertRaisesRegex(lz.ArchivFehler, "laesst sich nicht lesen"):
            lz.auftauen("SPY", eintrag, self.archiv)
        datei.unlink()
        with self.assertRaisesRegex(lz.ArchivFehler, "fehlt im Ordner kurse_archiv"):
            lz.auftauen("SPY", eintrag, self.archiv)


class TestZettel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = Path(self.tmp.name)
        self.datei, self.archiv = self.d / lz.DATEI, self.d / lz.ARCHIV

    def tearDown(self):
        self.tmp.cleanup()

    def lauf(self, daten: dict, ergebnis: bool = True, **felder):
        regeln = {"Regel A": {"daten": lz.einfrieren(daten, self.archiv)}}
        zettel = lz.neu(self.datei, art_des_laufs="Gesamt-Lauf", regeln=regeln, **felder)
        if ergebnis:
            zettel.schreibe(lz.ENDE, freigegeben=[], regeln={"Regel A": {"params": {"sma": 200}}})
        return zettel.lauf_id

    def test_zettel_haelt_code_umgebung_und_einstellungen_fest(self):
        kennung = self.lauf({"SPY": kurse()}, seed=2516, zufall=200)
        self.assertRegex(kennung, r"^P\d{6}-\d{6}-[0-9a-f]{4}$")            # P wie Prueflauf, nicht L wie Abendlauf
        lauf = lz.lese(self.datei)[kennung]
        start = lauf["start"]
        self.assertEqual(start["code"], lz.code_abdruck())
        for datei in ("regeln_pruefen.py", "regeln.py", "validierung.py", "laufzettel.py", "trendkorb.py",
                      "alternativ/basis.py", "modelle/regel.py"):
            self.assertIn(datei, start["code"])                           # auch die Module der Strategien
        self.assertFalse([d for d in start["code"] if Path(d).name.startswith("test_")])
        self.assertNotIn("nicht lesbar", start["code"].values())
        self.assertEqual(sorted(start["umgebung"]), sorted(["python", *lz.PAKETE]))
        self.assertEqual((start["seed"], start["zufall"], start["nr"]), (2516, 200, 1))
        self.assertEqual(lauf["ende"]["regeln"]["Regel A"]["params"], {"sma": 200})

    def test_code_abdruck_sieht_jede_programmdatei_und_nennt_aenderungen(self):
        """Fund der Gegenpruefung zu Etappe 3: Der Fingerabdruck umfasste nur vier Dateien. Eine Aenderung an
        der Strategie in trendkorb.py oder in alternativ/ blieb beim Nachrechnen unerkannt."""
        projekt = self.d / "projekt"
        dateien = {"a.py": "x = 1", "unter/b.py": "y = 2", "test_a.py": "t = 1", ".venv/lib/c.py": "z = 3",
                   "__pycache__/d.py": "w = 4", "kurse_archiv/e.py": "v = 5"}
        for datei, text in dateien.items():
            (projekt / datei).parent.mkdir(parents=True, exist_ok=True)
            (projekt / datei).write_text(text, encoding="utf-8")
        damals = lz.code_abdruck(projekt)
        self.assertEqual(sorted(damals), ["a.py", "unter/b.py"])
        (projekt / "unter/b.py").write_text("y = 3", encoding="utf-8")
        (projekt / "neu.py").write_text("n = 1", encoding="utf-8")
        (projekt / "a.py").unlink()
        self.assertEqual(lz.code_vergleich(damals, lz.code_abdruck(projekt)),
                         ["geaendert: unter/b.py", "neu: neu.py", "weg: a.py"])
        self.assertEqual(lz.code_vergleich(damals, damals), [])

    def test_abgebrochener_lauf_hat_einen_anfang_aber_kein_ergebnis(self):
        """Der erste Eintrag steht VOR dem Rechnen auf der Platte. Bricht der Lauf ab, bleibt er sichtbar."""
        fertig = self.lauf({"SPY": kurse()})
        offen = self.lauf({"SPY": kurse()}, ergebnis=False)
        laeufe = lz.lese(self.datei)
        self.assertEqual(list(laeufe), [fertig, offen])
        self.assertIsNotNone(laeufe[fertig]["ende"])
        self.assertIsNone(laeufe[offen]["ende"])
        text = lz.uebersicht(laeufe)
        self.assertLess(text.index(offen), text.index(fertig))              # der letzte Lauf steht oben
        self.assertIn("ohne Ergebnis (abgebrochen?)", text)
        self.assertIn("0 freigegeben", text)

    def test_studien_laeufe_zeigen_und_pruefen(self):
        """Studien (Kennung S...) stehen in einer eigenen Datei und lassen sich mit --studien zeigen und pruefen."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(lz, "ORDNER", Path(tmp)):
            buch = lz.neu(Path(tmp) / lz.DATEI_STUDIEN, vorsatz="S", studie="Studie: Test",
                          regeln={"Studie: Test": {"daten": lz.einfrieren({"SPY": kurse()}, Path(tmp) / lz.ARCHIV)}})
            buch.schreibe(lz.ENDE, urteil={"text": "widerlegt"})
            self.assertIn("Studie: Test", lz.main(["--studien"]))
            self.assertIn("fertig", lz.main(["--studien"]))
            self.assertIn("unveraendert da", lz.main(["--studien", "--pruefen", buch.lauf_id]))
            self.assertIn("gibt es nicht", lz.main(["--pruefen", buch.lauf_id]))

    def test_tabellen_zaehlt_jede_fassung_einmal(self):
        a = lz.einfrieren({"GLD": kurse(seed=1), "SPY": kurse(seed=2)}, self.archiv)
        b = lz.einfrieren({"GLD": kurse(seed=1), "SPY": kurse(seed=9)}, self.archiv)
        start = {"regeln": {"A": {"daten": a}, "B": {"daten": b}}}
        self.assertEqual(sorted(n for n, _ in lz.tabellen(start)), ["GLD", "SPY", "SPY"])

    def test_pruefen_nennt_was_fehlt_oder_veraendert_ist(self):
        kennung = self.lauf({"GLD": kurse(seed=1), "SPY": kurse(seed=2), "modell": 3})
        start = lz.lese(self.datei)[kennung]["start"]
        maengel = lz.pruefen(start, self.archiv)
        self.assertEqual(len(maengel), 1)                                   # nur das, was nie abgelegt wurde
        self.assertIn("modell: wurde bei diesem Lauf nicht abgelegt (keine Tabelle (int))", maengel[0])
        (self.archiv / start["regeln"]["Regel A"]["daten"]["SPY"]["datei"]).unlink()
        maengel = lz.pruefen(start, self.archiv)
        self.assertEqual(len(maengel), 2)
        self.assertTrue(any(m.startswith("SPY: ") and "fehlt im Ordner" in m for m in maengel))

    def test_befehlszeile_zeigt_laeufe_und_prueft_das_archiv(self):
        with mock.patch.object(lz, "ORDNER", self.d), contextlib.redirect_stdout(io.StringIO()):
            self.assertIn("noch keiner", lz.main([]))
            kennung = self.lauf({"SPY": kurse()})
            self.assertIn(kennung, lz.main([]))
            self.assertIn("alle 1 eingefrorenen Tabellen sind unveraendert da", lz.main(["--pruefen", kennung]))
            self.assertIn("Den Laufzettel P000000-000000-0000 gibt es nicht",
                          lz.main(["--pruefen", "P000000-000000-0000"]))
            for datei in self.archiv.iterdir():
                datei.unlink()
            text = lz.main(["--pruefen", kennung])
            self.assertIn("1 von 1 Tabellen fehlen oder sind veraendert", text)
            self.assertIn("noch keiner", lz.main(["--demo"]))               # die Demo-Zettel sind eine andere Datei


if __name__ == "__main__":
    unittest.main()
