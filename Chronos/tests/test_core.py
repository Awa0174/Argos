from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
from math import log, sqrt
from statistics import stdev
import unittest

from Chronos.core import (
    HIGH_VOLATILITY, LOW_VOLATILITY, MEDIUM_VOLATILITY, UNKNOWN,
    Bar, Dataset, DatasetManifest, ReplayConfig, Session, bar_asof, classify_volatility,
    feature_snapshot, replay, wire,
)


UTC = timezone.utc


def calendar(count):
    origin = datetime(2024, 1, 2, 14, 30, tzinfo=UTC)
    opens = [origin + timedelta(days=index) for index in range(count * 2)]
    trading = [instant for instant in opens if instant.weekday() < 5][:count]
    return tuple(Session(item.date().isoformat(), item, item + timedelta(hours=6, minutes=30)) for item in trading)


def market(count=30, closes=None):
    sessions = calendar(count)
    if closes is None:
        closes = [100 + index * 0.6 + (index % 5) ** 2 * 0.25 for index in range(count)]
    bars = tuple(Bar(session.session_id, close - 0.2, close, session.closes_at)
                 for session, close in zip(sessions, closes))
    return Dataset("FIXTURE", sessions, bars)


def small_config(**overrides):
    return replace(ReplayConfig(train_sessions=10, refit_every=6, min_train_samples=3,
                                volatility_window=3, momentum_window=3, trend_window=5,
                                efficiency_window=3), **overrides)


class CoreTest(unittest.TestCase):
    def test_feature_formulas_warmup_and_quality(self):
        dataset = market(8, [100, 103, 101, 105, 110, 108, 108, 108])
        config = small_config()
        session = dataset.sessions[4]
        point = feature_snapshot(dataset, session.session_id, session.closes_at, config)
        log_returns = [log(101 / 103), log(105 / 101), log(110 / 105)]
        self.assertAlmostEqual(point.volatility, sqrt(252) * stdev(log_returns))
        self.assertAlmostEqual(point.log_return, log(110 / 105))
        self.assertAlmostEqual(point.momentum, log(110 / 103))
        self.assertAlmostEqual(point.sma_distance, 110 / ((100 + 103 + 101 + 105 + 110) / 5) - 1)
        self.assertAlmostEqual(point.trend_efficiency, (110 - 103) / (2 + 4 + 5))
        self.assertIsNone(point.volatility_reason)
        self.assertEqual(point.available_at, session.closes_at)

        replay_ = replay(dataset, config)
        self.assertEqual(replay_.snapshots[0].volatility_reason, "WARMUP")
        self.assertEqual(replay_.states[4].trend_state, "UP")
        self.assertEqual(replay_.states[4].volatility_state, UNKNOWN)

        invalid = replace(dataset.bars[4], close=0)
        invalid_data = replace(dataset, bars=(*dataset.bars[:4], invalid, *dataset.bars[5:]))
        self.assertEqual(replay(invalid_data, config).snapshots[4].volatility_reason, "INVALID_PRICE")

    def test_future_revision_preserves_earlier_outputs_and_late_bar_recovers(self):
        dataset = market()
        sessions = dataset.sessions
        config = small_config()
        late = replace(dataset.bars[12], available_at=sessions[13].closes_at)
        waiting = replace(dataset, bars=(*dataset.bars[:12], late, *dataset.bars[13:]))
        before = replay(waiting, config)
        self.assertEqual(before.states[12].volatility_state, UNKNOWN)
        self.assertEqual(before.states[12].reason, "MISSING")
        self.assertIsNone(before.states[12].tradable_from)
        self.assertIsNone(before.snapshots[13].volatility_reason)
        self.assertIsNone(bar_asof(waiting, late.session_id, late.available_at - timedelta(microseconds=1)))
        self.assertEqual(bar_asof(waiting, late.session_id, late.available_at), late)

        correction = replace(dataset.bars[13], close=80, available_at=sessions[15].closes_at, version=2)
        revised = replace(waiting, bars=(*waiting.bars, correction))
        after = replay(revised, config)
        self.assertEqual(before.states[:15], after.states[:15])
        self.assertEqual(before.snapshots[:15], after.snapshots[:15])
        self.assertEqual(before.models[0], after.models[0])
        self.assertNotEqual(before.snapshots[15].volatility, after.snapshots[15].volatility)
        self.assertNotEqual(before.models[1].model_id, after.models[1].model_id)
        self.assertNotEqual(before.dataset_version, after.dataset_version)

    def test_gap_requires_warm_window_and_future_mutation_is_causal(self):
        dataset = market()
        config = small_config()
        missing_bar = dataset.bars[12]
        gap = replace(dataset, bars=(*dataset.bars[:12], *dataset.bars[13:]))
        result = replay(gap, config)
        self.assertEqual(result.snapshots[12].volatility_reason, "MISSING")
        self.assertEqual(result.snapshots[13].volatility_reason, "GAP")
        self.assertEqual(result.snapshots[15].volatility_reason, "GAP")
        self.assertIsNone(result.snapshots[16].volatility_reason)
        self.assertNotIn(missing_bar.session_id, {item.session_id for item in gap.bars})

        truncate = replace(gap, bars=gap.bars[:19])
        altered = replace(gap, bars=(*gap.bars[:19], *(replace(bar, close=400 + index)
                                                       for index, bar in enumerate(gap.bars[19:]))))
        for variant in (truncate, altered):
            run = replay(variant, config)
            self.assertEqual(run.snapshots[:20], result.snapshots[:20])
            self.assertEqual(run.states[:20], result.states[:20])
            self.assertEqual(run.models[:2], result.models[:2])

    def test_models_use_prior_cutoffs_freeze_and_respect_latency(self):
        dataset = market()
        sessions = dataset.sessions
        config = small_config(warmup_sessions=3, close_delay=timedelta(minutes=1), expanding=True)
        outcome = replay(dataset, config)
        self.assertEqual(outcome.models[0].train_count, 10)
        self.assertEqual(outcome.models[1].train_count, 16)
        self.assertEqual(outcome.models[0].training_end, sessions[12].closes_at)
        self.assertEqual(outcome.models[0].fit_cutoff, sessions[12].closes_at + config.close_delay)
        self.assertEqual(outcome.models[0].effective_at, outcome.states[13].information_cutoff)
        self.assertIsNone(outcome.states[12].model_id)
        for point in outcome.states[13:19]:
            self.assertEqual(point.model_id, outcome.models[0].model_id)
            self.assertLessEqual(point.training_end, point.fit_cutoff)
            self.assertLess(point.fit_cutoff, point.information_cutoff)
            self.assertLessEqual(point.information_cutoff, point.inferred_at)
            self.assertLess(point.inferred_at, point.tradable_from)
        self.assertEqual(outcome.states[13].tradable_from, sessions[14].opens_at)
        after_first_open = sessions[14].opens_at - outcome.states[13].information_cutoff
        delayed = replay(dataset, replace(config, inference_delay=after_first_open))
        self.assertEqual(delayed.states[13].inferred_at, sessions[14].opens_at)
        self.assertEqual(delayed.states[13].tradable_from, sessions[15].opens_at)

    def test_quantile_ties_and_degenerate_fit(self):
        for volatility, expected in ((0.09, LOW_VOLATILITY), (0.1, MEDIUM_VOLATILITY),
                                     (0.2, MEDIUM_VOLATILITY), (0.21, HIGH_VOLATILITY)):
            self.assertEqual(classify_volatility(volatility, 0.1, 0.2), expected)
        self.assertEqual(classify_volatility(0.1, 0.1, 0.1), UNKNOWN)
        self.assertEqual(classify_volatility(-0.2, 0.1, 0.2), UNKNOWN)

        result = replay(market(16, [100] * 16), small_config())
        self.assertEqual(result.models[0].reason, "DEGENERATE_THRESHOLDS")
        self.assertEqual(result.states[10].trend_state, "SIDEWAYS")
        self.assertEqual(result.states[10].volatility, 0.0)
        self.assertEqual(result.states[10].volatility_state, UNKNOWN)
        self.assertIsNone(result.states[10].tradable_from)

    def test_validation_and_roundtrip(self):
        dataset = market(6)
        session = dataset.sessions[1]
        with self.assertRaisesRegex(ValueError, "UTC"):
            Bar(session.session_id, 100, 100, session.closes_at.replace(tzinfo=None))
        with self.assertRaisesRegex(ValueError, "before its session closed"):
            replace(dataset, bars=(Bar(session.session_id, 100, 100, session.opens_at),))
        with self.assertRaisesRegex(ValueError, "unique and ordered"):
            replace(dataset, bars=(*dataset.bars, dataset.bars[1]))
        with self.assertRaisesRegex(ValueError, "precedes"):
            feature_snapshot(dataset, session.session_id, session.opens_at, small_config())

        draft = replace(dataset, source_id="archive-a")
        manifest = DatasetManifest("archive-a", "development", "a" * 64, "verified source timestamps",
                                   "research-data custodian", draft.normalized_fingerprint)
        approved = replace(draft, data_mode="pit_development", manifest=manifest)
        from_json = Dataset.from_dict(json.loads(json.dumps(approved.to_dict())))
        self.assertEqual(approved, from_json)
        self.assertEqual(approved.dataset_version, from_json.dataset_version)
        self.assertEqual(wire(replay(approved, small_config())), wire(replay(from_json, small_config())))

        with self.assertRaisesRegex(ValueError, "development partition"):
            replace(manifest, partition="holdout")
        with self.assertRaisesRegex(ValueError, "does not match"):
            replace(approved, bars=approved.bars[:-1])
        with self.assertRaisesRegex(ValueError, "attestation"):
            replace(approved, manifest=None)

        config = small_config(close_delay=timedelta(seconds=150, microseconds=1))
        self.assertEqual(ReplayConfig.from_dict(wire(config)), config)


if __name__ == "__main__":
    unittest.main()
