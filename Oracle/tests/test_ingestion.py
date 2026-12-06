import unittest
from datetime import UTC, date, datetime

from Oracle.common import validate_record
from Oracle.fixtures import DEMO_URL, demo_case, fed_fixture, fred_fixture
from Oracle.ingestion import Capture, Collector, SourceError, _series_observations, official_release, rss_items, text_content


class IngestionTests(unittest.TestCase):
    def test_rss_supports_utf8_bom_and_does_not_follow_unapproved_urls(self):
        body = fed_fixture()
        items = rss_items(b"\xef\xbb\xbf" + body)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["published"], datetime(2020, 1, 2, 18, tzinfo=UTC))
        self.assertEqual(official_release(DEMO_URL + "?tracking=yes#fragment"), DEMO_URL)
        for value in (DEMO_URL.replace("www.", "evil."), DEMO_URL.replace("https:", "http:"),
                      DEMO_URL.replace("www.", "someone@www.")):
            self.assertIsNone(official_release(value))

    def test_dtd_and_invalid_vintage_are_rejected(self):
        with self.assertRaises(SourceError):
            rss_items(b'<!DOCTYPE rss [<!ENTITY x "x">]><rss>&x;</rss>')
        with self.assertRaises(SourceError):
            _series_observations(fred_fixture().replace(b"4.5", b"NaN"))

    def test_actual_vintage_day_is_kept_separate_from_safe_availability(self):
        vintages, count = _series_observations(fred_fixture())
        self.assertEqual(count, 2)
        self.assertEqual(vintages[0]["vintage_date"], date(2020, 2, 1))
        self.assertEqual(vintages[0]["available_at"], datetime(2020, 2, 3, tzinfo=UTC))
        self.assertIsNone(vintages[1]["provider_end_date"])
        self.assertEqual(vintages[1]["value"], "4.5")

    def test_html_article_extraction_discards_unrelated_markup(self):
        markup = '<p>outside</p><div id="article"><p>Target <b>range</b></p><script>noise</script></div><p>again outside</p>'
        self.assertEqual(text_content(markup, article_only=True), "Target range")

    def test_fred_pages_use_redacted_public_urls(self):
        public_urls = []
        key = "a" * 32

        def capture(url, *, public_url):
            self.assertIn("api_key=" + key, url)
            self.assertNotIn(key, public_url)
            public_urls.append(public_url)
            return Capture(public_url, b"stub", datetime.now(UTC))

        collector = Collector(None, transport=capture)
        collector.save_fred = lambda series, page: {"status": "ok", "series": series, "received": 1, "total": 2}
        result = collector.collect_fred("PAYEMS", key, date(2020, 1, 1))
        self.assertEqual(result["received"], 2)
        self.assertIn("offset=0", public_urls[0])
        self.assertIn("offset=1", public_urls[1])

    def test_offline_hypothesis_matches_frozen_contract(self):
        hypothesis, _, _ = demo_case()
        validate_record(hypothesis, "hypothesis")
        with self.assertRaises(ValueError):
            validate_record({**hypothesis, "live_trading": True}, "hypothesis")
