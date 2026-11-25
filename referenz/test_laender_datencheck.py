"""Tests fuer den Datencheck der Laenderdaten. Alles kuenstlich, in Ordnern auf Zeit, ohne Netz."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from referenz import laender_datencheck as ld


def _zip(dateien: dict) -> bytes:
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for name, text in dateien.items():
            z.writestr(name, text)
    return puffer.getvalue()


class TestVerzeichnis(unittest.TestCase):
    def test_nur_laender_und_regionen_einmal_und_in_reihenfolge(self):
        html = ('<a href="ftp/Europe_3_Factors_CSV.zip">a</a> <A HREF="ftp/12_Industry_Portfolios_CSV.zip">b</A>'
                '<a href="ftp/F-F_International_Countries.zip">c</a><a href="ftp/Europe_3_Factors_CSV.zip">d</a>'
                '<a href="Developed_ex_US_3_Factors_CSV.zip">e</a>')
        self.assertEqual(ld.links_aus_seite(html), ["Europe_3_Factors_CSV.zip", "F-F_International_Countries.zip",
                                                    "Developed_ex_US_3_Factors_CSV.zip"])


class TestBeschreiben(unittest.TestCase):
    def test_zaehlt_monate_luecken_spalten_und_fehlwerte(self):
        text = "Kopf\n   Mkt  Hoch\n197501  1.0  2.0\n197502  1.0 -99.99\n197504  1.0  2.0\n1975  5.0  6.0\nEnde"
        d = ld.datei_beschreiben("X.Dat", text.encode())
        self.assertEqual((d["monatszeilen"], d["erster"], d["letzter"]), (3, "197501", "197504"))
        self.assertEqual(d["fehlende_monate"], 1)                       # 197503 fehlt
        self.assertEqual(d["spalten"], {2: 3})
        self.assertEqual(d["fehlwerte"], 1)
        self.assertEqual(d["kopf"][0], "Kopf")

    def test_mehrere_tabellen_untereinander_fallen_auf(self):
        text = "197501 1\n197502 1\n\nZweite Tabelle\n197501 2\n197502 2\n"
        d = ld.datei_beschreiben("X.Dat", text.encode())
        self.assertEqual((d["monatszeilen"], d["wiederholte_monate"], d["fehlende_monate"]), (4, 2, 0))

    def test_jahreszeilen_und_unsinnige_monate_zaehlen_nicht(self):
        d = ld.datei_beschreiben("X.Dat", b"1975 1\n197513 1\n19750101 1\n")
        self.assertEqual(d["monatszeilen"], 0)

    def test_der_bericht_enthaelt_keine_werte_ausser_dem_kopf(self):
        zeilen = ["Kopf"] * ld.KOPFZEILEN + ["197501  12.3456"]
        e = {"verzeichnis": [], "verzeichnis_fehler": "", "archive": [
            {"name": "a.zip", "adresse": "", "fehler": "", "bytes": 1, "abgelegt": "x.zip.gz",
             "dateien": [ld.datei_beschreiben("X.Dat", "\n".join(zeilen).encode())]}]}
        self.assertNotIn("12.3456", ld.bericht_text(e))


class TestAblauf(unittest.TestCase):
    def test_demo_schreibt_bericht_und_nichts_ins_projekt(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(ld.main(["--demo", "--ausgabe", d]), 0)
            text = (Path(d) / "laender_datencheck_demo.md").read_text(encoding="utf-8")
        self.assertIn("KÜNSTLICHE DATEN", text)
        self.assertIn("Demoland.Dat", text)
        self.assertIn("197501", text)
        self.assertIn("Europe_3_Factors_CSV.zip", text)
        self.assertNotIn("12_Industry", text)

    def test_fehlende_datei_und_totes_verzeichnis_brechen_nicht_ab(self):
        def holer(adresse, kopf):
            if adresse.endswith("gibt_es.zip"):
                return _zip({"A.Dat": "197501 1\n"})
            import urllib.error
            raise urllib.error.HTTPError(adresse, 404, "nicht da", None, None)
        with tempfile.TemporaryDirectory() as d:
            e = ld.pruefen(["gibt_es.zip"], ordner=Path(d), holer=holer)
            self.assertTrue(e["verzeichnis_fehler"])
            fehler = {a["name"]: bool(a["fehler"]) for a in e["archive"]}
            self.assertEqual(fehler, {ld.KANDIDATEN[0]: True, "gibt_es.zip": False})
            self.assertTrue(Path(e["archive"][1]["abgelegt"]).exists())
            self.assertIn("Nicht geladen", ld.bericht_text(e))

    def test_kaputtes_zip_wird_gemeldet(self):
        with tempfile.TemporaryDirectory() as d:
            e = ld.pruefen([], ordner=Path(d), holer=lambda a, k: b"kein zip")
        self.assertTrue(e["archive"][0]["fehler"])


if __name__ == "__main__":
    unittest.main()
