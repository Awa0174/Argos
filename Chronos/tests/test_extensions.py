from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import json
import re
import unittest

import numpy as np
import pandas as pd

from Chronos.advanced import TimedPanel, fit_statistical, structural_diagnostics
from Chronos.api import query_projection
from Chronos.core import Bar
from Chronos.dashboard import render_dashboard
from Chronos.intelligence import MacroRule, Vintage, cross_asset_state, fixture_vintage_reader, macro_state
from Chronos.laboratory import generate
from Chronos.monitoring import (MonitorWindow, OverlayPlan, ProspectiveObservation, ProspectivePlan, StatePoint,
                                drift_report, evaluate_forecasts, fit_transitions, prospective_review)


class FrozenModelsTests(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(23)
        index = pd.date_range("2020-01-01", periods=180, freq="D", tz="UTC")
        returns = rng.normal(0, np.where(np.arange(180) // 25 % 2, 0.02, 0.004))
        lag = rng.normal(size=len(index))
        self.frame = pd.DataFrame({"factor": lag, "return": returns + 0.01 * lag}, index=index)
        self.availability = index + pd.Timedelta(minutes=2)

    def test_training_is_frozen_and_filter_is_prefix_invariant(self):
        train = TimedPanel(self.frame.iloc[:120], self.availability[:120])
        available = self.availability[120:]
        test = self.frame.iloc[120:].copy()
        for method in ("hmm", "markov_switching", "gmm", "kmeans"):
            with self.subTest(method=method):
                model = fit_statistical(train, self.availability[119], method=method, states=2, seed=2)
                out = model.infer(TimedPanel(test, available))
                changed = test.copy()
                changed.iloc[15:] *= 10
                mutation = model.infer(TimedPanel(changed, available))
                self.assertEqual(out[:15], mutation[:15])
                self.assertEqual(out[:15], model.infer(TimedPanel(test.iloc[:15], available[:15])))
                if method != "kmeans":
                    self.assertTrue(all(abs(sum(row["probabilities"]) - 1) < 1e-10 for row in out))
                else:
                    self.assertNotIn("probabilities", out[0])

    def test_fit_rejects_unavailable_rows_and_overlap(self):
        pane = TimedPanel(self.frame, self.availability)
        with self.assertRaises(ValueError):
            fit_statistical(pane, self.availability[-2])
        model = fit_statistical(pane, self.availability[-1], method="gmm")
        with self.assertRaises(ValueError):
            model.infer(pane)

    def test_online_alarm_prefix_ignores_future_values(self):
        frame = self.frame[["return"]]
        result = structural_diagnostics(TimedPanel(frame, self.availability), warmup=20)
        prefix = structural_diagnostics(TimedPanel(frame.iloc[:120], self.availability[:120]), warmup=20)
        self.assertEqual(prefix["online_alarms"], [
            row for row in result["online_alarms"] if row["observation_at"] <= frame.index[119].isoformat()
        ])
        self.assertTrue(result["offline_use_only"])


class MarketIntelligenceTests(unittest.TestCase):
    def test_macro_revision_and_delayed_ledger_ingestion(self):
        earlier, later = date(2026, 8, 1), date(2026, 9, 1)
        release = datetime(2026, 10, 4, tzinfo=timezone.utc)
        cutoff = release + timedelta(days=1)
        late_record = release + timedelta(days=10)
        correction = release + timedelta(days=20)
        rows = [
            Vintage("PX", earlier, 3, "pct", "a", earlier, release, release),
            Vintage("PX", later, 4, "pct", "b", later, release, late_record),
            Vintage("PX", later, 2, "pct", "c", correction.date(), correction, correction),
        ]
        reader = fixture_vintage_reader(rows)
        rules = [MacroRule("inflation", "PX", later, earlier, "pct", 100)]
        history = macro_state(reader, rules, cutoff, correction, mode="historical_reconstruction")
        live = macro_state(reader, rules, cutoff, correction, mode="prospective_replay")
        revised = macro_state(reader, rules, correction, correction, mode="historical_reconstruction")
        self.assertEqual(history["dimensions"]["inflation"]["state"], "RISING")
        self.assertEqual(live["dimensions"]["inflation"]["reason"], "MISSING_VINTAGE")
        self.assertEqual(revised["dimensions"]["inflation"]["state"], "FALLING")

    def test_cross_asset_ignores_price_corrections_after_cutoff(self):
        markets = generate("CH-LAB-07", 99, 180)
        left, right = markets.dataset, markets.companion
        cutoff = left.sessions[-1].closes_at + timedelta(hours=2)
        last = left.bars[-1]
        revision = Bar(last.session_id, last.open, last.close * 9, cutoff + timedelta(seconds=1), version=2)
        corrected = replace(left, bars=left.bars + (revision,))
        expected = cross_asset_state((left, right), cutoff)
        self.assertEqual(expected["state"], "KNOWN")
        self.assertEqual(expected, cross_asset_state((corrected, right), cutoff))
        self.assertNotEqual(expected["correlations"],
                            cross_asset_state((corrected, right), revision.available_at)["correlations"])


class MonitoringTests(unittest.TestCase):
    def timestamp(self, day):
        return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day)

    def test_transition_gaps_target_maturity_and_overlay(self):
        state = lambda index, label: StatePoint(index, label, self.timestamp(index).isoformat())
        train = [state(0, "A"), state(1, "B"), state(3, "A"), state(4, "A")]
        model = fit_transitions(train, ("A", "B"), self.timestamp(4))
        self.assertEqual(model.counts, ((1, 1), (0, 0)))
        forecasts = model.forecast(5, self.timestamp(5), state(5, "A"), horizons=(1, 2))
        summary = evaluate_forecasts(forecasts, [state(6, "B"), state(7, "B")], model.states, self.timestamp(6))
        self.assertEqual(summary["horizons"]["1"]["observations"], 1)
        self.assertEqual(summary["horizons"]["2"]["missing_targets"], 1)
        plan = OverlayPlan("run-1", model.model_id, model.fit_cutoff, 1)
        self.assertEqual(plan.weights(1.0, (0.25, 0.75), decision_at=self.timestamp(5),
                                      available_at=self.timestamp(5), model_id=model.model_id), 0.625)
        with self.assertRaises(ValueError):
            plan.weights(1.0, (0.25, 0.75), decision_at=self.timestamp(5),
                         available_at=self.timestamp(6), model_id=model.model_id)

    def test_drift_alert_and_prospective_prefix(self):
        left = MonitorWindow(self.timestamp(0).isoformat(), self.timestamp(5).isoformat(),
                             {"return": tuple(range(30))})
        right = MonitorWindow(self.timestamp(5).isoformat(), self.timestamp(10).isoformat(),
                              {"return": tuple(range(130, 160))})
        alerts = drift_report(left, right, {"feature:return": 0.2})
        self.assertTrue(alerts["review_requested"])
        self.assertEqual(alerts["model_status"], "UNCHANGED")
        plan = ProspectivePlan("fixture-plan", "example", self.timestamp(0).isoformat(),
                               self.timestamp(1).isoformat(), min_observations=5, hac_lags=1)
        observations = [ProspectiveObservation(self.timestamp(i).isoformat(), self.timestamp(i + 1).isoformat(),
                                                "example", i / 1000) for i in range(1, 9)]
        self.assertEqual(prospective_review(plan, observations, self.timestamp(4))["status"], "PENDING")
        result = prospective_review(plan, observations, self.timestamp(9))
        self.assertEqual(result["status"], "EVIDENCE_FOR_REVIEW")
        self.assertEqual(result, prospective_review(plan, observations[:5], self.timestamp(9)))

    def test_dashboard_embeds_data_without_executing_markup(self):
        value = "</script><script>window.injected=true</script>"
        page = render_dashboard({"partition": "fixture", "run_ref": {"id": value}, "validation": []})
        payload = re.search(r'<script id="chronos-data" type="application/json">(.*?)</script>', page)[1]
        self.assertEqual(json.loads(payload)["run_ref"]["id"], value)
        self.assertNotIn(value, page)

    def test_published_query_filters_future_inferences_and_pages(self):
        states = [{"session_id": self.timestamp(day).date().isoformat(),
                   "inferred_at": self.timestamp(day).isoformat(), "model_id": f"model-{day}"}
                  for day in range(1, 4)]
        run = {"partition": "fixture", "run_ref": {"id": "test"},
               "study_result": {"states": states, "models": [{"model_id": x["model_id"]} for x in states]}}
        cutoff = self.timestamp(2).isoformat()
        page = query_projection(run, "history", as_of=cutoff, limit=1)
        self.assertEqual(page["states"], [states[1]])
        second = query_projection(run, "history", as_of=cutoff, limit=1, before=page["before"])
        self.assertEqual(second["states"], [states[0]])
        self.assertEqual(query_projection(run, "models", as_of=cutoff)["models"],
                         [{"model_id": "model-1"}, {"model_id": "model-2"}])


if __name__ == "__main__":
    unittest.main()
