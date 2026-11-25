import unittest

from unternehmen.lieferplan_studie import auswerten, bericht, lagerpaar


def stand(ende, meldung, wert):
    return dict(end=ende, filed=meldung, form="10-Q", accn=meldung, val=wert)


class TestLieferplan(unittest.TestCase):
    def test_spaetere_revision_und_stichtagsmeldung_ausgeschlossen(self):
        fakten = [stand("2017-12-31", "2018-02-01", 5), stand("2018-12-31", "2019-02-01", 7),
                  stand("2018-12-31", "2019-04-15", 1), stand("2018-12-31", "2020-05-01", 10)]
        aktuell, vorher = lagerpaar(fakten, "2019-04-15")
        self.assertEqual((aktuell["val"], vorher["val"]), (7, 5))
        zeilen = auswerten(fakten)
        self.assertTrue(zeilen[0]["warnung"] and zeilen[0]["verfehlt"])
        self.assertIsNone(zeilen[1]["warnung"])
        self.assertIn("Gepaarte Auswertung: 1 von 3", bericht(zeilen, "test"))

    def test_fehlendes_vergleichsquartal_ergibt_keine_aussage(self):
        self.assertIsNone(lagerpaar([stand("2018-12-31", "2019-02-01", 7)], "2019-04-15"))
