import json
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

from Oracle.__main__ import demo
from Oracle.common import Settings, sha256, utc_now
from Oracle.fixtures import DEMO_URL, demo_case, fed_fixture
from Oracle.ingestion import FED_RSS, Capture, Collector, rss_items, vintage_value
from Oracle.knowledge import event_analysis, graph_paths
from Oracle.operations import budget_status, close_charge, reserve, shadow_collect, shadow_entries, state, write_report
from Oracle.registry import Registry
from Oracle.server import dashboard_server
from Oracle.storage import Database, one


@unittest.skipUnless(os.getenv("ORACLE_TEST_MYSQL") == "1", "MySQL-Integrationstests sind opt-in")
class PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        config = Settings.from_env(demo=True)
        cls.database_name = "oracle_it_" + uuid4().hex
        cls.db = Database(replace(config, database=cls.database_name, directory=Path(temp.name)))
        cls.addClassCleanup(cls.drop_database)
        cls.initial = demo(cls.db)

    @classmethod
    def drop_database(cls):
        with cls.db.connect(select_database=False) as connection, connection.cursor() as cursor:
            cursor.execute(f"DROP DATABASE IF EXISTS `{cls.database_name}`")

    def test_complete_demo_replays_and_keeps_raw_bytes(self):
        self.assertEqual(self.initial["result"]["outcome"], "supported")
        self.assertTrue(all(value == "passed" for value in self.initial["result"]["checks"].values()))
        replay = demo(self.db)
        self.assertEqual(replay["result"], self.initial["result"])
        self.assertEqual(replay["fed"]["documents"], 0)
        self.assertEqual(replay["fred"]["status"], "unchanged")
        self.assertEqual(self.db.blobs.get(sha256(fed_fixture())), fed_fixture())
        with self.db.transaction() as cursor:
            self.assertEqual(one(cursor, "SELECT COUNT(*) AS n FROM experiments")["n"], 1)
            self.assertEqual(one(cursor, "SELECT COUNT(*) AS n FROM schema_migrations")["n"], 2)

    def test_first_release_revision_and_ledger_cutoffs(self):
        ledger = utc_now()
        first = datetime(2020, 2, 3, tzinfo=UTC)
        latest = datetime(2020, 3, 3, tzinfo=UTC)
        period = date(2020, 1, 1)
        self.assertEqual(vintage_value(self.db, "DEMO", period, first, ledger)["provider_value"], "4.2")
        self.assertEqual(vintage_value(self.db, "DEMO", period, latest, ledger)["provider_value"], "4.5")
        self.assertIsNone(vintage_value(self.db, "DEMO", period, latest, latest))

    def test_budget_is_atomic_and_settlement_idempotent(self):
        def attempt(charge):
            try:
                reserve(self.db, charge, "fixture", 3000)
                return charge
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as executor:
            accepted = [item for item in executor.map(attempt, ("budget-a", "budget-b")) if item]
        self.assertEqual(len(accepted), 1)
        self.assertEqual(budget_status(self.db)["committed_cents"], 3000)
        self.assertEqual(close_charge(self.db, accepted[0], 125)["committed_cents"], 125)
        self.assertEqual(close_charge(self.db, accepted[0], 125)["committed_cents"], 125)
        with self.assertRaises(ValueError):
            close_charge(self.db, accepted[0])

    def test_graph_roles_and_weekly_report(self):
        point = utc_now()
        verified = graph_paths(self.db, "demo_fed", point, point)
        expanded = graph_paths(self.db, "demo_fed", point, point, include_inferred=True)
        self.assertEqual(len(verified), 1)
        self.assertEqual(len(expanded), 2)
        event = "evt-" + sha256(DEMO_URL.encode())
        analysis = event_analysis(self.db, event, as_of=point, ledger=point)
        self.assertTrue(analysis["evidence_ids"])
        self.assertEqual(len(analysis["roles"]), 4)
        self.assertEqual(write_report(self.db, "weekly"), write_report(self.db, "weekly"))

    def test_hypothesis_is_frozen_and_duplicates_are_rejected(self):
        registry = Registry(self.db)
        hypothesis, dataset, _ = demo_case("evt-" + sha256(DEMO_URL.encode()))
        with self.assertRaises(ValueError):
            registry.register({**hypothesis, "hypothesis_id": "renamed-copy"})
        with self.assertRaises(ValueError):
            registry.register({**hypothesis, "question": "Eine veränderte Frage"})
        with self.assertRaises(ValueError):
            registry.run(hypothesis["hypothesis_id"], dataset, mode="prospective")

    def test_late_events_enter_shadow_with_one_immutable_version(self):
        service = Collector(self.db)
        link = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20200717a.htm"
        raw = fed_fixture(link=link)
        updated = fed_fixture(link=link, revised=True)
        self.assertEqual(service.save_fed(Capture(FED_RSS, raw, utc_now()), rss_items(raw), {})["events"], 1)
        self.assertEqual(shadow_collect(self.db), 1)
        self.assertEqual(service.save_fed(Capture(FED_RSS, updated, utc_now()), rss_items(updated), {})["events"], 1)
        self.assertEqual(shadow_collect(self.db), 0)
        entries = shadow_entries(self.db)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["event_version"], 1)
        self.assertEqual(next(row for row in state(self.db)["events"] if row["event_id"] == entries[0]["event_id"])["event_version"], 2)

    def test_http_dashboard_is_local_and_read_only(self):
        with dashboard_server(self.db, 0) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}"
                with urlopen(url + "/", timeout=4) as page:
                    self.assertIn(b"Oracle", page.read())
                    self.assertIn("frame-ancestors 'none'", page.headers["Content-Security-Policy"])
                with urlopen(url + "/api/state", timeout=4) as response:
                    payload = json.load(response)
                self.assertTrue(payload["demo"])
                self.assertTrue(payload["health"]["db"])
                self.assertTrue(payload["events"])
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(url + "/api/state", headers={"Host": "other.invalid"}), timeout=4)
                self.assertEqual(error.exception.code, 400)
                with self.assertRaises(HTTPError) as error:
                    urlopen(url + "/../README.md", timeout=4)
                self.assertEqual(error.exception.code, 404)
            finally:
                server.shutdown()
                worker.join()
