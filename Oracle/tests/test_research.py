import copy
import unittest
from datetime import date, timedelta

from Oracle.research import CHECKS, StudyInputError, compare_information_models, validate


def fixture():
    first = date(2026, 1, 1)
    weekdays = [first + timedelta(days=offset) for offset in range(260)
                if (first + timedelta(days=offset)).weekday() < 5]
    sessions = [day.isoformat() for day in weekdays]
    starts = list(range(33, len(sessions) - 4, 12))
    target = {}
    price = 100.0
    for index, session in enumerate(sessions):
        if index - 1 in starts:
            price *= 1.012 + (index % 5) * 0.0007
        target[session] = price
    events = [{
        "event_id": f"event-{index}",
        "event_type": "rate_hold",
        "available_at": f"{sessions[index - 1]}T16:00:00.000000Z",
        "entry_session": sessions[index],
    } for index in starts]
    hypothesis = {
        "live_trading": False,
        "registered_at": "2025-12-01T10:00:00.000000Z",
        "prediction": {
            "metric": "benchmark_excess_return", "direction": "positive",
            "horizon_sessions": 2, "minimum_net_effect": 10, "effect_unit": "bps",
        },
        "simulation": {"entry_rule": "next_eligible_close", "exit_rule": "horizon_close", "calendar": "test"},
        "event_selection": {"event_type": "rate_hold", "expectation_basis": "no_expectation"},
        "validation": {
            "development_window": {"start": sessions[0], "end_exclusive": (weekdays[-1] + timedelta(days=1)).isoformat()},
            "holdout_start": (weekdays[-1] + timedelta(days=1)).isoformat(),
            "alpha": 0.05, "target_power": 0.8, "minimum_independent_events": 5,
        },
        "benchmark": "market",
    }
    dataset = {
        "sessions": sessions, "closes": {"target": target, "market": dict.fromkeys(sessions, 100.0)},
        "target": "target", "events": events, "cost_bps": 5, "out_of_sample_start": sessions[25],
        "plan": {
            "resamples": 199, "family_size": 3, "expected_event_sd_bps": 2,
            "complete_trial_ledger": True, "trial_sharpes": [0.0], "effective_trials": 1,
        },
    }
    return hypothesis, dataset


def enable_real_provenance(dataset):
    dataset.update(
        calendar="test", as_of="2026-12-31T23:59:59.000000Z",
        session_close_at={day: f"{day}T20:00:00.000000Z" for day in dataset["sessions"]},
    )
    for event in dataset["events"]:
        event.update(status="verified", cluster_id=event["event_id"])


class EventStudyTests(unittest.TestCase):
    def test_strong_fixture_passes_all_checks_and_replays_identically(self):
        hypothesis, dataset = fixture()
        result = validate(hypothesis, dataset, seed=18)
        self.assertEqual(result["outcome"], "supported", result)
        self.assertEqual(result["checks"], dict.fromkeys(CHECKS, "passed"))
        self.assertGreater(result["metrics"]["net_effect_bps"], 100)
        self.assertEqual(result, validate(hypothesis, copy.deepcopy(dataset), seed=18))

    def test_wrong_direction_and_double_cost_separate_from_execution(self):
        hypothesis, dataset = fixture()
        hypothesis["prediction"]["direction"] = "negative"
        result = validate(hypothesis, dataset)
        self.assertEqual(result["outcome"], "not_supported")
        self.assertEqual(result["checks"]["benchmark"], "failed")
        self.assertEqual(result["checks"]["backtest"], "passed")

        hypothesis["prediction"]["direction"] = "positive"
        dataset["cost_bps"] = 65
        result = validate(hypothesis, dataset)
        self.assertEqual(result["checks"]["benchmark"], "passed")
        self.assertEqual(result["checks"]["double_cost"], "failed")

    def test_incomplete_ledger_cannot_support_a_hypothesis(self):
        hypothesis, dataset = fixture()
        enable_real_provenance(dataset)
        del dataset["plan"]["complete_trial_ledger"]
        result = validate(hypothesis, dataset, mode="development")
        self.assertEqual(result["outcome"], "inconclusive", result)
        self.assertEqual(result["checks"]["multiple_testing"], "not_run")
        self.assertEqual(result["checks"]["deflated_sharpe"], "not_run")

    def test_timing_and_holdout_violations_block_study(self):
        hypothesis, dataset = fixture()
        event = dataset["events"][0]
        event["available_at"] = event["entry_session"] + "T18:00:00.000000Z"
        result = validate(hypothesis, dataset)
        self.assertEqual(result["outcome"], "blocked")
        self.assertEqual(result["checks"]["point_in_time"], "failed")

        hypothesis, dataset = fixture()
        hypothesis["validation"]["holdout_start"] = dataset["sessions"][-3]
        self.assertEqual(validate(hypothesis, dataset)["outcome"], "blocked")

    def test_prices_beyond_approved_window_are_unused(self):
        hypothesis, dataset = fixture()
        before = validate(hypothesis, dataset)
        later = "2026-12-19"
        dataset["sessions"].append(later)
        dataset["closes"]["target"][later] = "would fail price parsing"
        self.assertEqual(validate(hypothesis, dataset), before)

    def test_duplicate_cluster_and_overlap_do_not_count_as_new_events(self):
        hypothesis, dataset = fixture()
        before = validate(hypothesis, dataset)
        existing = dataset["events"][0]
        index = dataset["sessions"].index(existing["entry_session"])
        duplicate = {**existing, "event_id": "copy", "cluster_id": existing["event_id"]}
        overlap = {
            **existing, "event_id": "overlap", "available_at": existing["entry_session"] + "T16:00:00.000000Z",
            "entry_session": dataset["sessions"][index + 1],
        }
        dataset["events"] += [duplicate, overlap]
        result = validate(hypothesis, dataset)
        self.assertEqual(result["metrics"]["sample"], before["metrics"]["sample"])
        self.assertEqual(result["metrics"]["excluded"]["duplicate"], 1)
        self.assertEqual(result["metrics"]["excluded"]["overlap"], 1)

    def test_insufficient_evidence_stays_inconclusive(self):
        hypothesis, dataset = fixture()
        dataset["events"] = dataset["events"][:2]
        result = validate(hypothesis, dataset)
        self.assertEqual(result["outcome"], "inconclusive")
        self.assertEqual(result["checks"]["minimum_sample"], "failed")
        self.assertEqual(result["checks"]["event_study"], "not_run")

    def test_prospective_replay_respects_latest_locally_available_evidence(self):
        hypothesis, dataset = fixture()
        enable_real_provenance(dataset)
        dataset["window"] = hypothesis["validation"]["development_window"]
        for event in dataset["events"]:
            prior = event["available_at"]
            event.update(first_seen_at=prior, processed_at=prior, recorded_at=prior, evidence_available_at=prior)
        result = validate(hypothesis, dataset, mode="prospective")
        self.assertEqual(result["outcome"], "supported", result)

        event = dataset["events"][0]
        event["evidence_available_at"] = event["entry_session"] + "T20:00:00.000000Z"
        result = validate(hypothesis, dataset, mode="prospective")
        self.assertEqual(result["outcome"], "blocked")
        self.assertEqual(result["checks"]["point_in_time"], "failed")


class InformationModelsTests(unittest.TestCase):
    def test_paired_model_comparison_and_lookahead_rejection(self):
        rows = []
        for offset in range(1, 21):
            forecast = {
                "predicted_at": f"2026-05-{offset:02}T00:00:00.000000Z",
                "training_outcomes_available_through": "2026-04-30T00:00:00.000000Z",
                "features_available_through": "2026-04-30T00:00:00.000000Z",
            }
            rows.append({
                "outcome": 2, "outcome_available_at": f"2026-05-{offset:02}T23:00:00.000000Z",
                "forecasts": {"A": {**forecast, "prediction": 0}, "B": {**forecast, "prediction": 1}},
            })
        result = compare_information_models(rows, baseline="A", variants=["B"], draws=199, seed=3)
        self.assertEqual(result["variants"]["B"]["mse_improvement"], 3)
        self.assertTrue(result["variants"]["B"]["positive_improvement"])
        rows[0]["forecasts"]["B"]["features_available_through"] = rows[0]["outcome_available_at"]
        with self.assertRaises(StudyInputError):
            compare_information_models(rows, baseline="A", variants=["B"])


if __name__ == "__main__":
    unittest.main()
