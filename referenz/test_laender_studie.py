"""Tests fuer referenz/laender_studie.py. Nur kuenstliche Daten, nichts im Projektordner wird angefasst."""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from echtdaten import archiv  # noqa: E402
from referenz import branchen_studie as bs  # noqa: E402
from referenz import laender_studie as ls  # noqa: E402
from referenz.test_branchen_studie import french_text, als_zip  # noqa: E402

TITEL = "     Value-Weight Dollar Returns      All 4 Data Items Not Reqd"


def land_text(werte: pd.Series, titel: str = TITEL, spalte: str = "Mkt") -> str:
    """Eine Laenderdatei in der Form von French: vier Tabellen untereinander, nur die erste zaehlt."""
    def tabelle(ueberschrift, reihe):
        z = ["", ueberschrift, "                -- BE/ME --   --- E/P ---", f"          {spalte}   High    Low   High    Low"]
        z += [f"{m.year}{m.month:02d} {w:6.2f}  11.11  22.22 -99.99 -99.99" for m, w in reihe.items()]
        return z
    zeilen = tabelle(titel, werte)
    zeilen += tabelle("     Value-Weight Local  Returns      All 4 Data Items Not Reqd", werte * 0 + 77.0)   # nie lesen
    return "\n".join(zeilen) + "\n"


def laender_zip(tab: pd.DataFrame, ohne: str | None = None) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for datei, land in ls.LAENDER.items():
            if datei != ohne:
                z.writestr(datei, land_text(tab[land]))
        z.writestr("Ireland.Dat", land_text(tab.iloc[:, 0] * 0 + 55.0))             # nicht festgelegt, nie lesen
    return puffer.getvalue()


class TestLesen(unittest.TestCase):
    def setUp(self):
        self.reihe = pd.Series(np.arange(1.0, 13.0), index=pd.period_range("2015-07", "2016-06", freq="M"))

    def test_erste_tabelle_spalte_mkt_und_holdout_weg(self):
        s = ls.lese_land(land_text(self.reihe), "X")
        self.assertEqual((str(s.index[0]), str(s.index[-1]), len(s)), ("2015-07", "2015-12", 6))
        self.assertEqual(list(s), [1.0, 2.0, 3.0, 4.0, 5.0, 6.0])              # nie 11.11 oder 77.0

    def test_falsche_tabelle_bricht_ab(self):
        for text in (land_text(self.reihe, titel="     Value-Weight Local  Returns      All 4 Data Items Not Reqd"),
                     land_text(self.reihe, titel="     Value-Weight Dollar Returns      All 4 Data Items Required"),
                     land_text(self.reihe, spalte="High"), "nur Text\nohne Monate\n"):
            with self.assertRaises(ls.StudienAbbruch):
                ls.lese_land(text, "X")

    def test_zip_nur_die_festgelegten_laender(self):
        daten = ls.daten_kuenstlich()["laender"]
        tab = ls.lese_laender(laender_zip(daten))
        self.assertEqual(list(tab.columns), list(ls.LAENDER.values()))
        self.assertEqual(str(tab.index[-1]), "2015-12")
        pd.testing.assert_frame_equal(tab, daten.loc[:"2015-12"], check_freq=False)
        with self.assertRaises(ls.StudienAbbruch):
            ls.lese_laender(laender_zip(daten, ohne="Japan.Dat"))


class TestPruefen(unittest.TestCase):
    def setUp(self):
        self.roh = {n: ls.vor_dem_holdout(t) for n, t in ls.daten_kuenstlich().items()}

    def test_gute_daten(self):
        r, rf = ls.pruefen(self.roh)
        self.assertEqual((r.shape, len(rf)), ((492, 14), 492))
        self.assertEqual((str(r.index[0]), str(r.index[-1])), ("1975-01", "2015-12"))
        self.assertAlmostEqual(float(rf.iloc[0]), 0.0035)

    def test_abbrueche(self):
        b = self.roh["laender"]
        marke, luecke = b.copy(), b.copy()
        marke.iloc[7, 3], luecke.iloc[7, 3] = -99.99, np.nan
        faelle = {"monat fehlt": b.drop(b.index[100]), "doppelt": pd.concat([b, b.iloc[[5]]]),
                  "fehlmarke": marke, "luecke": luecke,
                  "spalten": b.iloc[:, ::-1], "zu kurz": b.loc[:"2014-12"]}
        for name, tab in faelle.items():
            with self.subTest(name), self.assertRaises(ls.StudienAbbruch):
                ls.pruefen({"laender": tab, "faktoren": self.roh["faktoren"]})
        with self.assertRaises(ls.StudienAbbruch):
            ls.pruefen({"laender": b, "faktoren": self.roh["faktoren"].drop(columns="RF")})


class TestRegel(unittest.TestCase):
    def test_gleich_der_branchen_regel_bei_zwoelf_maerkten(self):
        """Die Auswahl hier ist fuer n Maerkte geschrieben. Bei zwoelf muss sie genau die Branchen-Regel sein."""
        r = bs.daten_kuenstlich(saat=3, vorteil=1.0)["branchen"].iloc[:240] / 100.0
        for modus in ("kombination", "halten", "momentum", "trend"):
            pd.testing.assert_frame_equal(ls.zielgewichte(r, modus), bs.zielgewichte(r, modus))

    def test_vierzehn_laender_vier_gewaehlt(self):
        r = ls.daten_kuenstlich()["laender"] / 100.0
        g = ls.zielgewichte(r, "momentum")
        self.assertEqual(str(g.dropna().index[0]), "1976-01")                   # erster Monat mit Entscheidung
        self.assertTrue(((g.dropna() > 0).sum(axis=1) == 4).all())
        self.assertTrue(np.allclose(g.dropna().sum(axis=1), 1.0))
        k = ls.zielgewichte(r, "kombination").dropna()
        self.assertTrue(set(np.unique(k.to_numpy())) <= {0.0, 0.25})
        self.assertTrue(np.allclose(ls.zielgewichte(r, "halten").dropna(), 1 / 14))

    def test_kein_blick_in_die_zukunft(self):
        r = ls.daten_kuenstlich()["laender"] / 100.0
        anders = r.copy()
        anders.iloc[300:] = anders.iloc[300:].to_numpy()[::-1]
        a, b = ls.zielgewichte(r), ls.zielgewichte(anders)
        pd.testing.assert_frame_equal(a.iloc[:301], b.iloc[:301])              # Zeile 300 kennt nur Monate bis 299

    def test_zeitabschnitte_wie_bei_den_branchen(self):
        r, rf = bs.pruefen({n: bs.vor_dem_holdout(t) for n, t in bs.daten_kuenstlich(saat=3, vorteil=1.0).items()})
        a = bs.simuliere(r, rf, bs.zielgewichte(r, "kombination"), 0.0012, bs.FENSTER_VON, bs.FENSTER_BIS)
        b = bs.simuliere(r, rf, bs.zielgewichte(r, "halten"), 0.0012, bs.FENSTER_VON, bs.FENSTER_BIS)
        self.assertEqual(ls.zeitabschnitte(a, b, bs.ABSCHNITTE), bs.zeitabschnitte(a, b))

    def test_drei_urteile(self):
        gut = {"1": True, "2": True, "3": True}
        self.assertEqual(ls.urteil(0.2, gut)["art"], "bestaetigt")
        self.assertTrue(ls.urteil(0.2, gut)["bestanden"])
        for name in gut:
            u = ls.urteil(0.2, {**gut, name: False})
            self.assertEqual((u["art"], u["bestanden"]), ("offen", False))
        for wert in (0.0, -0.1, float("nan")):
            self.assertEqual(ls.urteil(wert, {**gut, "1": False})["art"], "nicht_bestaetigt")

    def test_rechnen_schwelle_ist_fuenf_prozent(self):
        r, rf = ls.pruefen({n: ls.vor_dem_holdout(t) for n, t in ls.daten_kuenstlich(vorteil=1.2).items()})
        e = ls.rechnen(r, rf)
        self.assertEqual(e["fenster"], {"von": "1976-01", "bis": "2015-12", "monate": 480})
        h = e["haupt"]
        self.assertEqual(e["bedingungen"]["1_unterschied_belegt"], h["unterschied"] > 0 and h["p"] < 0.05)
        self.assertEqual([z["abschnitt"] for z in e["abschnitte"]["zeilen"]], [a[0] for a in ls.ABSCHNITTE])
        self.assertEqual(sum(z["monate"] for z in e["abschnitte"]["zeilen"]), 480)


class TestAblauf(unittest.TestCase):
    """Der ganze Weg mit kuenstlichen Dateien in einem eigenen Ordner."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ordner = Path(self.tmp.name)
        self.alt = {n: getattr(ls, n) for n in ("LAUFZETTEL", "LAUFZETTEL_DEMO", "ARCHIV", "ERGEBNISSE")}
        ls.LAUFZETTEL = self.ordner / "laufzettel_studien.jsonl"
        ls.LAUFZETTEL_DEMO = self.ordner / "laufzettel_studien_demo.jsonl"
        ls.ARCHIV = self.ordner / "kurse_archiv"
        ls.ERGEBNISSE = self.ordner / "aus"
        self.alt_archiv = archiv.ORDNER
        archiv.ORDNER = self.ordner / "rohdaten"
        self.namen = dict(bs.NAMEN)

    def tearDown(self):
        for n, w in self.alt.items():
            setattr(ls, n, w)
        archiv.ORDNER = self.alt_archiv
        self.tmp.cleanup()

    def _archiv(self, laender=True, zins=True):
        d = ls.daten_kuenstlich(saat=5)                                         # reicht bis 2025, also in den Holdout
        if laender:
            archiv.ablegen(ls.QUELLE, ls.ARCHIV_LAENDER, laender_zip(d["laender"]), "zip", adresse="test")
        if zins:
            archiv.ablegen(ls.QUELLE, ls.ARCHIV_ZINS,
                           als_zip(french_text(d["faktoren"], None, "Annual Factors: January-December"),
                                   "F-F_Research_Data_Factors.csv"), "zip", adresse="test")

    def _lauf(self, *argumente):
        return ls.main(list(argumente))

    def test_ohne_daten_kein_lauf(self):
        self.assertEqual(self._lauf(), 2)
        self._archiv(zins=False)
        self.assertEqual(self._lauf(), 2)
        self.assertFalse(ls.LAUFZETTEL.exists())

    def test_demo_fasst_den_echten_zettel_nicht_an(self):
        self.assertEqual(self._lauf("--demo"), 0)
        self.assertFalse(ls.LAUFZETTEL.exists())
        self.assertIn("KÜNSTLICHE DATEN", (self.ordner / "aus" / "laender_demo.md").read_text(encoding="utf-8"))
        self.assertEqual(bs.NAMEN, self.namen)                                  # Beschriftung wieder zurueckgestellt

    def test_lauf_sieht_den_holdout_nicht(self):
        self._archiv()
        self.assertEqual(self._lauf(), 0)
        lauf = ls.fruehere_laeufe(ls.LAUFZETTEL)[0]
        for stand in lauf["start"]["regeln"][ls.STUDIE]["daten"].values():
            self.assertLessEqual(stand["bis"], "2015-12-31")
        zahlen = json.loads(next((self.ordner / "aus").glob("laender_S*.json")).read_text(encoding="utf-8"))
        self.assertEqual(zahlen["fenster"], {"von": "1976-01", "bis": "2015-12", "monate": 480})
        self.assertIn("erste vollständige Lauf", zahlen["zaehlt"])
        self.assertIn(zahlen["urteil"]["art"], ls.URTEILE)
        self.assertEqual(lauf["ende"]["urteil"], zahlen["urteil"])

    def test_zweiter_lauf_entscheidet_nichts(self):
        self._archiv()
        self.assertEqual(self._lauf(), 0)
        self.assertEqual(self._lauf(), 0)
        berichte = sorted((self.ordner / "aus").glob("laender_S*.json"))
        self.assertEqual(len(berichte), 2)
        texte = [json.loads(b.read_text(encoding="utf-8"))["zaehlt"] for b in berichte]
        self.assertEqual(sum("entscheidend bleibt der erste Lauf" in t for t in texte), 1)

    def test_branchen_laeufe_zaehlen_hier_nicht_mit(self):
        self._archiv()
        self.assertEqual(self._lauf(), 0)
        self.assertEqual(bs.fruehere_laeufe(ls.LAUFZETTEL), [])                 # und umgekehrt
        self.assertEqual(len(ls.fruehere_laeufe(ls.LAUFZETTEL)), 1)

    def test_keine_tuer_zum_holdout(self):
        with self.assertRaises(SystemExit):
            self._lauf("--holdout")


if __name__ == "__main__":
    unittest.main()
