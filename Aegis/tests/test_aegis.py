import datetime as dt
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd

from Aegis import lab, lifecycle, validation
from Aegis.data import code_version, engine_version, execution_version, market_data, partition_file
from Aegis.execution import permit_order
from Aegis.extensions import analyze, machine_learning, probability_of_overfitting, regimes
from Aegis.protocol import Check, canonical, decision, digest, validate_protocol
from Aegis.registry import Registry, identity
from Aegis.statistics import Insufficient, bootstrap, net_effect, sharpe_adjusted, tail_risk


class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory(prefix="aegis-tests-")
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        cls.output = lab.demo(cls.root)
        cls.db = Registry(cls.root / "fixture.sqlite3")
        cls.protocol = json.loads((cls.root / "protocol.json").read_bytes())
        cls.request = "synthetic-chain"

    def test_entire_fixture_chain_and_demo_veto(self):
        self.assertEqual(self.output["development"]["decision"], "DEVELOPMENT_PASS")
        self.assertTrue(all(c["status"] == "PASS" for c in self.output["development"]["checks"]))
        self.assertEqual(self.output["holdout"]["decision"], "HISTORICAL_PASS")
        self.assertEqual(self.output["prospective"]["decision"], "PROSPECTIVE_PASS")
        self.assertEqual(self.output["monitoring"]["status"], "OK")
        with self.assertRaisesRegex(ValueError, "Forschungsdaten"):
            lifecycle.approve_demo(self.db, self.request, 12)

    def test_report_regenerates_identically(self):
        ref = self.output["development"]["protocol"]
        replay = validation.run(self.db, self.request, ref, self.root / "development", self.root / "sessions.csv", repeat=True)
        self.assertEqual(canonical(replay), canonical(self.output["development"]))

    def test_holdout_reads_and_consumes_only_once(self):
        with self.assertRaisesRegex(ValueError, "Auftragsbestätigung"):
            lifecycle.holdout(self.db, self.request, "different")
        with self.assertRaisesRegex(ValueError, "verbraucht"):
            lifecycle.holdout(self.db, self.request, self.request)
        with self.db.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit WHERE event='holdout_consumed'").fetchone()[0], 1)
        detail = self.output["holdout"]["checks"][0]["metrics"]
        self.assertEqual(set(detail), {"sessions", "effective_observations", "execution_reconciled"})

    def test_protocol_immutable_and_window_check(self):
        changed = deepcopy(self.protocol)
        changed["seed"] += 1
        with self.assertRaisesRegex(ValueError, "Unveränderliche Kennung"):
            self.db.register(changed)
        changed["windows"]["holdout"][0] = changed["windows"]["development"][0]
        with self.assertRaisesRegex(ValueError, "überlappen"):
            validate_protocol(changed)

    def test_manifest_validation_hash_duplicate_and_late(self):
        calendar = self.root / "sessions.csv"
        current = partition_file(self.root / "development", self.protocol["data"]["development_sha256"])
        with TemporaryDirectory(prefix="aegis-corrupt-") as temp:
            private = Path(temp) / "development.csv"
            raw = current.read_bytes()
            duplicate = raw + raw.splitlines(keepends=True)[1]
            late = raw.replace(b"T16:01:00+00:00", b"T00:01:00+00:00", 1)
            for body, message in ((duplicate, "doppelte"), (late, "nicht rechtzeitig")):
                private.write_bytes(body)
                modified = deepcopy(self.protocol)
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    market_data(modified, "development", private, calendar)
                modified["data"]["development_sha256"] = digest(body)
                with self.assertRaisesRegex(ValueError, message):
                    market_data(modified, "development", private, calendar)

    def test_conflicting_reservations_are_serialized(self):
        with TemporaryDirectory(prefix="aegis-reservation-") as folder:
            store = Registry(Path(folder) / "db.sqlite3")
            store.initialize()

            def submit(name):
                try:
                    store.consume(name, self.protocol, identity())
                    return True
                except ValueError:
                    return False

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertEqual(sum(pool.map(submit, ["request-a", "request-b"])), 1)
            p = deepcopy(self.protocol)
            p["scope"] = "research"
            store.put("legacy_access", "known", {"start": p["windows"]["holdout"][0], "end": "9999-12-31", "symbols": ["SPY"]})
            with self.assertRaisesRegex(ValueError, "historisch"):
                store.consume("prod-c", p, identity())

    def test_prospective_rejects_rewrites(self):
        p = self.output["prospective"]["first"]
        with self.assertRaisesRegex(ValueError, "unveränderlich"):
            lifecycle.settle(self.db, self.request, p, 0.9, 0.8, "a" * 64)


class NumericalTests(unittest.TestCase):
    def test_future_mutation_distinguishes_causal_and_future_features(self):
        index = pd.bdate_range("2020-01-01", periods=80)
        market = {"A": pd.DataFrame({"Close": np.linspace(95, 120, len(index))}, index=index)}

        def feature(data, params):
            prices = data["A"]["Close"]
            return (prices.shift(params["lag"]) / 100).to_frame("A")

        self.assertIsNone(validation.future_mutation(feature, market, {"lag": 1}, 10)["first_counterexample"])
        self.assertIsNotNone(validation.future_mutation(feature, market, {"lag": -1}, 10)["first_counterexample"])

    def test_full_sample_normalization_is_detected(self):
        index = pd.bdate_range("2022-01-01", periods=50)
        market = {"A": pd.DataFrame({"Close": np.arange(50) + 99.0}, index=index)}

        def leak(data, _params):
            values = data["A"]["Close"]
            return ((values - values.mean()) / values.std()).to_frame("A")

        self.assertIsNotNone(validation.future_mutation(leak, market, {}, 0)["first_counterexample"])

    def test_tail_risk_counts_first_drawdown_and_joint_resampling(self):
        self.assertAlmostEqual(tail_risk([-0.10, 0])["max_drawdown"], -0.10)
        data = np.column_stack([np.arange(12.0), -np.arange(12.0)])
        for sample in bootstrap(data, 10, 3, 5, stationary=True):
            np.testing.assert_array_equal(sample[:, 0], -sample[:, 1])

    def test_classic_dsr_reference_and_degenerate_data(self):
        series = np.random.default_rng(42).standard_t(7, 756) * 0.01 + 0.001
        values = [-1.4, -0.8, -0.3, 0.1, 0.25, 0.6, 0.75, 0.9, 1.1, 1.5]
        self.assertAlmostEqual(sharpe_adjusted(series, values, 0, 10)["classical_dsr"], 0.08087896841432846, places=10)
        with self.assertRaises(Insufficient):
            net_effect([0.0] * 25, 0, 3, 0.05)

    def test_gate_requires_exact_mandatory_evidence(self):
        expected = [("01", "data"), ("02", "cost")]
        self.assertEqual(decision([Check("01", "data", "PASS", ""), Check("02", "cost", "INCONCLUSIVE", "")],
                                  expected, "ACCEPTED"), "INCONCLUSIVE")
        self.assertEqual(decision([Check("01", "data", "PASS", "")], expected, "ACCEPTED"), "PENDING")


class ExtensionsTests(unittest.TestCase):
    def test_oracle_event_profile_reuses_registered_fixture(self):
        from Oracle.tests.test_research import fixture

        hypothesis, dataset = fixture()
        report = analyze("event", {"hypothesis": hypothesis, "dataset": dataset, "mode": "fixture"}, 18)
        self.assertEqual(report["evidence"]["outcome"], "supported")

    def test_intraday_bid_ask_replay_prices_a_session(self):
        from intraday.studie import kontrollpunkte

        day = pd.Timestamp("2022-10-04")
        previous = day - pd.Timedelta(days=1)
        periods = kontrollpunkte(day, previous)
        points = [(periods["schluss_vortag"] - pd.Timedelta(seconds=1), 100),
                  (periods["signal"] - pd.Timedelta(seconds=1), 101),
                  (periods["einstieg"] + pd.Timedelta(seconds=1), 103),
                  (periods["ausstieg"] + pd.Timedelta(seconds=1), 104)]
        quotes = [{"at": t.isoformat(), "bid": bid, "ask": bid + 0.1} for t, bid in points]
        result = analyze("intraday", {"development": ["2022-10-03", "2022-10-07"],
                                      "report_window": ["2022-10-04", "2022-10-05"], "exclude": [],
                                      "quotes": quotes, "cost_bps": 1}, 0)
        self.assertEqual(result["evidence"]["priced"], 1)

    def test_cross_asset_risk_and_causal_regime_labels(self):
        market = np.random.default_rng(2).normal(0.001, 0.013, (120, 3))
        config = {"weights": [0.5, 0.5, 0.15], "returns": market.tolist(), "financing_annual": 0.04,
                  "maintenance_margin": 0.2, "draws": 50, "block": 5}
        result = analyze("portfolio", config, 11)
        self.assertEqual(result["scope"], "research_diagnostic")
        self.assertIn("opening_gap", result["evidence"]["scenarios"])
        state = {"market_returns": market[:, 0].tolist(), "strategy_returns": market[:, 1].tolist(),
                 "lookback": 10, "trend_band": 0.01}
        first = regimes(state)["causal_trend_labels"]
        state["market_returns"][70:] = [0.2] * 50
        self.assertEqual(first[:71], regimes(state)["causal_trend_labels"][:71])

    def test_pbo_over_multiple_chronological_splits(self):
        values = np.random.default_rng(2).normal(0, 0.01, (80, 3))
        result = probability_of_overfitting(values, 4)
        self.assertEqual(result["splits"], 6)
        self.assertTrue(0 <= result["pbo"] <= 1)

    def test_purged_nested_ml_fit_and_invalid_provenance(self):
        rng = np.random.default_rng(2)
        origin = dt.datetime(2009, 1, 5, tzinfo=dt.UTC)
        rows = []
        for i in range(150):
            x = rng.normal(size=2)
            time = origin + dt.timedelta(days=i)
            rows.append({"decision_at": time.isoformat(), "available_at": time.isoformat(),
                         "label_end": (time + dt.timedelta(days=2)).isoformat(),
                         "features": x.tolist(), "label": int(x[0] + rng.normal(0, 0.45) > 0)})
        data = {"rows": rows, "embargo_days": 2, "training": 70, "testing": 20, "c_values": [0.05, 2],
                "hac_lags": 3, "alpha": 0.05}
        result = machine_learning(data)
        self.assertLess(result["model_log_loss"], result["base_rate_log_loss"])
        self.assertTrue(all(f["train_after_purge"] < 70 for f in result["folds"]))
        rows[0]["available_at"] = rows[1]["available_at"]
        with self.assertRaisesRegex(ValueError, "kausalen"):
            machine_learning(data)


class OrderPathTests(unittest.TestCase):
    def test_order_permit_matches_real_execution_fields_and_revocation(self):
        with TemporaryDirectory(prefix="aegis-orders-") as folder:
            db = Registry(Path(folder) / "db.sqlite3")
            db.initialize()
            p = db.put("protocol", "demo@1", {"market": {"timezone": "UTC", "open": "09:30"}})
            development = db.put("development", "sample", {"protocol": "demo@1", "protocol_sha256": p["sha256"],
                                                           "decision": "DEVELOPMENT_PASS"})
            historical = db.put("holdout", "sample", {"decision": "HISTORICAL_PASS"})
            stage = db.put("prospective", "sample", {"scope": "research", "decision": "PROSPECTIVE_PASS",
                                                     "historical_sha256": historical["sha256"]})
            date = dt.datetime(2026, 12, 1, 9, 35, tzinfo=dt.UTC)
            permit = {"account_login": 10, "account_type": "demo", "decision": "DEMO_APPROVED", "rule": "SMA 200 (SPY)",
                      "parameters": {"sma": 200}, "symbols": ["US500"], "max_order_volume": 0.1, "max_open_symbols": 1,
                      "execution_sha256": execution_version(), "engine_sha256": engine_version(),
                      "strategy_sha256": code_version("sma"), "issued_at": "2026-11-30T00:00:00Z", "expires_at": "2026-12-05T00:00:00Z",
                      "prospective_sha256": stage["sha256"], "development_sha256": development["sha256"],
                      "historical_sha256": historical["sha256"], "protocol_sha256": p["sha256"]}
            db.put("approval", "sample", permit)
            db.put("monitor", "sample@2026-11-30", {"status": "OK"})
            with db.connect(write=True) as conn:
                conn.execute("INSERT INTO observations VALUES (?,?,?,?)", ("sample", "2026-11-30", b"{}", b"{}"))
                capture = {"weight": 1, "signal_session": "2026-11-30", "captured_at": "2026-11-30T18:00:00Z",
                           "open_at": "2026-12-01T09:30:00Z"}
                conn.execute("INSERT INTO observations VALUES (?,?,?,NULL)", ("sample", "2026-12-01", canonical(capture)))
            account = SimpleNamespace(trade_mode=0, login=10)
            broker = SimpleNamespace(ACCOUNT_TRADE_MODE_DEMO=0, account_info=lambda: account)
            signal = {"regel": "SMA 200 (SPY)", "geprueft": True, "params": {"sma": 200}, "datum": "2026-11-30"}
            order = {"symbol": "US500", "volume": 0.05}
            with permit_order(broker, signal, order, 0, at=date, registry=db) as (request, _):
                self.assertEqual(request, "sample")
            for vote, trade, count, at in (({**signal, "params": {"sma": 150}}, order, 0, date),
                                           (signal, {**order, "volume": 0.2}, 0, date),
                                           (signal, order, 1, date), (signal, order, 0, date + dt.timedelta(minutes=15)),
                                           (signal, order, 0, date + dt.timedelta(days=7)),
                                           ({**signal, "uebung": True}, order, 0, date)):
                with permit_order(broker, vote, trade, count, at=at, registry=db) as (request, reason):
                    self.assertIsNone(request)
                    self.assertIn("Aegis", reason)
            account.trade_mode = 1
            with permit_order(broker, signal, order, 0, at=date, registry=db) as (request, _):
                self.assertIsNone(request)
            account.trade_mode = 0
            db.put("suspension", "sample", {"reason": "Fixture-Alarm"})
            with permit_order(broker, signal, order, 0, at=date, registry=db) as (request, _):
                self.assertIsNone(request)

    def test_argos_opening_fails_closed_when_register_is_unavailable(self):
        import auftragsbuch as orders
        import paper_trading_mt5 as paper

        class Broker:
            TRADE_ACTION_DEAL = 1

            def order_send(self, request):
                raise AssertionError("Der Broker darf hier keine Order erhalten")

        with TemporaryDirectory(prefix="aegis-broker-") as folder, patch.object(paper, "mt5", Broker()), patch.dict(
                os.environ, {"AEGIS_REGISTRY": str(Path(folder) / "missing.db")}), patch.object(
                paper, "AEGIS_MODUS", "sperren"):
            risk = SimpleNamespace(ist_notaus=lambda: False)
            result = paper.senden({"symbol": "US500", "action": 1, "volume": 0.05}, True, risk, aktion=orders.KAUF)
            self.assertEqual(result.klasse, orders.NICHT_GESENDET)
            self.assertIn("Aegis", result.grund)

    def test_argos_observe_mode_records_the_verdict_and_still_sends(self):
        """AEGIS_MODUS "beobachten" (Awas Wahl vom 02.12.2026): Aegis urteilt nur, der Kauf geht zum Broker."""
        import auftragsbuch as orders
        import paper_trading_mt5 as paper

        book = orders.Auftragsbuch(None)
        with TemporaryDirectory(prefix="aegis-broker-") as folder, patch.object(
                paper, "mt5", SimpleNamespace(TRADE_ACTION_DEAL=1)), patch.dict(
                os.environ, {"AEGIS_REGISTRY": str(Path(folder) / "missing.db")}), patch.object(
                paper, "AEGIS_MODUS", "beobachten"), patch.object(orders, "ausfuehren", return_value="sent") as send:
            risk = SimpleNamespace(ist_notaus=lambda: False)
            paper.AEGIS_OFFEN.clear()
            result = paper.senden({"symbol": "US500", "action": 1, "volume": 0.05}, True, risk, book,
                                  aktion=orders.KAUF)
            # Aegis is asked at the end of the run, after every order has reached the broker.
            self.assertEqual([e for e in book.eintraege if e["art"] == "AEGIS_URTEIL"], [])
            paper.aegis_nachtragen()
        verdict = next(e for e in book.eintraege if e["art"] == "AEGIS_URTEIL")
        self.assertEqual((verdict["urteil"], verdict["modus"]), ("SPERRE", "beobachten"))
        self.assertIn("Aegis", verdict["text"])
        self.assertEqual((result, send.call_count), ("sent", 1))


class SourceFingerprintTests(unittest.TestCase):
    def test_code_fingerprints_ignore_windows_line_endings(self):
        from Aegis import data

        names = ["validierung.py", "regeln.py", "trendkorb.py", "paper_trading_mt5.py", "auftragsbuch.py", "risiko.py"]
        seen = []
        for newline in (b"\n", b"\r\n"):
            with TemporaryDirectory(prefix="aegis-eol-") as directory:
                for name in names:
                    (Path(directory) / name).write_bytes(newline.join([b"# " + name.encode(), b"x = 1", b""]))
                with patch.object(data, "ROOT", Path(directory)):
                    seen.append((code_version("sma"), code_version("trendkorb"), execution_version()))
        self.assertEqual(seen[0], seen[1])
        self.assertNotEqual(seen[0][0], seen[0][1])
