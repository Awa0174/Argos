from dataclasses import replace
from datetime import datetime
import json
import unittest

from Chronos.laboratory import SCENARIOS, evaluate, evaluate_suite, generate
from Chronos.research import StudyConfig, run_study, study_costs


SMALL_STUDY = StudyConfig(train_sessions=40, fold_sessions=42, min_folds=1, bootstrap_draws=10,
                          placebo_draws=5, placebo_minimum=2, placebo_attempts=30)


class TestSyntheticLaboratory(unittest.TestCase):
    def test_scenarios_are_deterministic_and_keep_ground_truth_separate(self):
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                market = generate(scenario, seed=103, sessions=96)
                repeat = generate(scenario, seed=103, sessions=96)
                self.assertEqual(market, repeat)
                self.assertEqual(len(market.truth), 96)
                self.assertNotIn("truth", market.dataset.to_dict())
                self.assertEqual(market.dataset.data_mode, "fixture")
        correlation = generate("CH-LAB-07", sessions=96)
        self.assertIsNotNone(correlation.companion)
        self.assertEqual(correlation.truth[-1].correlation, 0.80)

    def test_volatility_shift_and_stationary_alarm_metrics(self):
        shifted = generate(sessions=300)
        report = evaluate(shifted)
        self.assertEqual(report["detected"], 1)
        self.assertLess(report["median_detection_delay"], 40)
        self.assertGreater(report["state_coverage"], 0.5)
        self.assertEqual(report["calibration"]["status"], "not_evaluated")
        null = evaluate(generate("CH-LAB-01", sessions=300))
        self.assertEqual(null["events"], [])
        self.assertEqual(null["false_alarms"], len(null["alarms"]))

    def test_missing_and_late_data_are_not_decision_inputs(self):
        missing = evaluate(generate("CH-LAB-09", sessions=300))
        self.assertEqual([row["state"] for row in missing["quality_events"]], ["UNKNOWN"] * 3)
        late = evaluate(generate("CH-LAB-10", sessions=300))
        self.assertEqual(late["quality_events"][0]["state"], "UNKNOWN")
        self.assertTrue(all(late["timestamp_checks"].values()))

    def test_seed_suite_and_probabilities_are_explicit(self):
        suite = evaluate_suite("CH-LAB-01", (8, 11), sessions=96)
        self.assertEqual(suite["replications"], 2)
        self.assertEqual(suite["detected"], 0)
        self.assertIsNotNone(suite["false_alarms_per_1000"])
        with self.assertRaises(ValueError):
            evaluate_suite("CH-LAB-01", (8, 8), sessions=96)
        shifted = generate(sessions=96)
        predicted = {row.session_id: float(row.volatility > 0.01) for row in shifted.truth}
        score = evaluate(shifted, probabilities=predicted)["calibration"]
        self.assertEqual((score["brier"], score["log_loss"]), (0.0, 0.0))


class TestCHR001(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = generate(sessions=400).dataset
        cls.result = run_study(cls.fixture, config=SMALL_STUDY)

    def test_all_arms_pair_on_one_out_of_sample_calendar(self):
        result = self.result
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["mode"], "fixture")
        self.assertEqual(result["dataset"]["dataset_version"], self.fixture.dataset_version)
        self.assertEqual(set(result["arms"]), {"A", "B", "SIZE", "HOLD", "E"})
        self.assertEqual(result["cost_model"]["spread"], study_costs().spread)
        self.assertEqual(set(result["stress"]), {"1.5", "2.0", "3.0"})
        rows = [row for row in result["rows"] if row["scored"]]
        delta = [row["arms"]["B"]["net"] - row["arms"]["A"]["net"] for row in rows]
        self.assertEqual(len(rows), result["primary"]["observations"])
        self.assertAlmostEqual(sum(delta) / len(delta), result["primary"]["mean_daily_delta"], places=15)
        self.assertIsNone(result["placebo"]["p_value"])
        self.assertTrue(json.dumps(result, allow_nan=False))

    def test_decision_time_and_model_resolution_are_auditable(self):
        states = {point["session_id"]: point for point in self.result["states"]}
        opens = {session.session_id: session.opens_at for session in self.fixture.sessions}
        models = {model["model_id"] for model in self.result["models"]}
        valid = [state for state in states.values() if state["model_id"] is not None]
        self.assertEqual({state["model_id"] for state in valid}, models)
        self.assertTrue(any(row["arms"]["B"]["exposure"] < row["arms"]["A"]["exposure"] for row in self.result["rows"]))
        for row in self.result["rows"]:
            if row["source_session"]:
                source = states[row["source_session"]]
                self.assertLess(datetime.fromisoformat(source["inferred_at"]), opens[row["session_id"]])
                if source["tradable_from"] is not None:
                    self.assertLessEqual(datetime.fromisoformat(source["tradable_from"]), opens[row["session_id"]])

    def test_matched_placebo_paths_are_recorded_without_inferential_claim(self):
        placebo = self.result["placebo"]
        self.assertEqual(placebo["status"], "descriptive")
        self.assertEqual(placebo["matched"], SMALL_STUDY.placebo_draws)
        self.assertEqual(len(placebo["mean_daily_deltas"]), placebo["matched"])
        self.assertGreater(placebo["randomized_folds"], 0)
        self.assertIsNone(placebo["p_value"])

    def test_mutating_future_prices_preserves_first_fold(self):
        cutoff = self.result["folds"][0]["last_session"]
        changed = replace(self.fixture, bars=tuple(
            replace(bar, open=bar.open * 1.07, close=bar.close * 1.07) if bar.session_id > cutoff else bar
            for bar in self.fixture.bars
        ))
        new = run_study(changed, config=SMALL_STUDY)
        self.assertEqual(self.result["folds"][0], new["folds"][0])
        first = SMALL_STUDY.fold_sessions
        self.assertEqual(self.result["rows"][:first], new["rows"][:first])
        self.assertEqual(self.result["models"][0], new["models"][0])

    def test_short_fixture_and_wrong_instrument_fail_closed(self):
        short = run_study(generate(sessions=96).dataset)
        self.assertEqual(short["status"], "inconclusive")
        self.assertEqual(short["rows"], [])
        with self.assertRaises(ValueError):
            run_study(self.fixture, "SPY", SMALL_STUDY)
