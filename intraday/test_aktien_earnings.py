import unittest

from intraday.aktien_earnings import _fenster, _indexzeit, _inhalt, _timestamp
from intraday.aktien_earnings_abdeckung import kandidaten


class TestEarningsRegister(unittest.TestCase):
    def test_utc_und_edgar_lokalzeit_liefern_dieselbe_uhrzeit(self):
        html = b'<div class="infoHead">Accepted</div><div class="info">2023-04-18 06:47:41</div>'
        zeit = _timestamp("2023-04-18T10:47:41Z")
        self.assertEqual(_indexzeit(html), zeit)
        self.assertEqual(_fenster(zeit), "sec_vor_0925")
        self.assertEqual(_fenster(_timestamp("2023-04-18T13:25:00Z")), "sec_0925_bis_0930")

    def test_lieferzahlen_und_ergebnismeldungen_unterscheiden(self):
        self.assertEqual(_inhalt(b"Vehicle production and deliveries for the first quarter. Financial results later."),
                         "lieferzahlen_oder_produktion")
        self.assertEqual(_inhalt(b"Today we announced financial results for the first quarter."),
                         "quartalsergebnis_indiz")

    def test_sec_stempel_bleibt_getrennt_von_pressebeleg(self):
        zeile = dict(ticker="BAC", tag_ny="2023-04-18", cusip="a",
                     sec_annahme_ny="2023-04-18T06:47:41-04:00", sec_index="edgar", dokument="8-k",
                     index_geprueft="ja", berichtsdatum="2023-04-18", inhalt_indiz="quartalsergebnis_indiz")
        nur_sec, = kandidaten([zeile], [])
        self.assertEqual(nur_sec["pressestempel_ny"], "")
        mit_presse, = kandidaten([zeile], [{"ticker": "BAC", "zeit_ny": "2023-04-18T06:45:00-04:00",
                                           "quelle": "Pressemitteilung"}])
        self.assertEqual(mit_presse["sec_annahme_ny"], zeile["sec_annahme_ny"])
        self.assertEqual(mit_presse["pressestempel_ny"], "2023-04-18T06:45:00-04:00")
