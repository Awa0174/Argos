"""Deterministic market scenarios and separate ground-truth evaluation."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from math import exp, isfinite, log
from typing import Mapping

import numpy as np
from scipy.stats import binomtest

from .core import Bar, Dataset, ReplayConfig, Session, replay


SCENARIOS = {
    "CH-LAB-01": "stationary",
    "CH-LAB-02": "mean_shift",
    "CH-LAB-03": "volatility_shift",
    "CH-LAB-04": "gradual_shift",
    "CH-LAB-05": "frequent_switches",
    "CH-LAB-06": "rare_crisis",
    "CH-LAB-07": "correlation_shift",
    "CH-LAB-08": "outlier",
    "CH-LAB-09": "missing_data",
    "CH-LAB-10": "timestamp_faults",
    "CH-LAB-11": "unseen_state",
    "CH-LAB-12": "transition_shift",
}
LAB_VERSION = "chronos-lab-v1"


@dataclass(frozen=True)
class TruthRow:
    session_id: str
    state: str
    mean: float
    volatility: float
    correlation: float
    stay_probability: float | None = None
    quality_event: str | None = None


@dataclass(frozen=True)
class SyntheticMarket:
    dataset: Dataset
    truth: tuple[TruthRow, ...]
    scenario: str
    seed: int
    change_points: tuple[str, ...]
    companion: Dataset | None = None
    generator_version: str = LAB_VERSION


def _sessions(count: int) -> tuple[Session, ...]:
    days = []
    current = date(2000, 1, 3)
    while len(days) < count:
        if current.weekday() < 5:
            opens = datetime.combine(current, time(14, 30), timezone.utc)
            closes = datetime.combine(current, time(21), timezone.utc)
            days.append(Session(current.isoformat(), opens, closes))
        current += timedelta(days=1)
    return tuple(days)


def _markov(count, rng, stay):
    state = np.zeros(count, dtype=int)
    for pos, shock in enumerate(rng.random(count - 1), start=1):
        state[pos] = state[pos - 1] if shock < stay[pos] else 1 - state[pos - 1]
    return state


def _build_dataset(symbol, source, calendar, returns, overnight, missing=(), late=None):
    bars = []
    previous_close = 100.0
    for index, (session, change, gap) in enumerate(zip(calendar, returns, overnight, strict=True)):
        close = previous_close * exp(change)
        if index not in missing:
            availability = calendar[index + 1].opens_at + timedelta(minutes=5) if index == late else session.closes_at
            bars.append(Bar(session.session_id, previous_close * exp(gap), close, availability))
        previous_close = close
    return Dataset(symbol, calendar, tuple(bars), source_id=source, calendar_version="synthetic-weekdays-v1")


def generate(scenario: str = "CH-LAB-03", seed: int = 20261201, sessions: int = 1512) -> SyntheticMarket:
    """Produce research fixtures. The model input does not contain truth labels."""
    scenario = scenario.upper()
    if scenario not in SCENARIOS:
        raise ValueError(f"Unbekanntes Laborszenario: {scenario}")
    if type(seed) is not int or seed < 0 or type(sessions) is not int or not 64 <= sessions <= 100_000:
        raise ValueError("Seed muss nichtnegativ sein. Das Labor unterstützt 64 bis 100.000 Sitzungen.")
    shocks_rng, state_rng, open_rng, companion_rng = map(np.random.default_rng, np.random.SeedSequence(seed).spawn(4))
    calendar = _sessions(sessions)
    mid = sessions // 2
    mu = np.zeros(sessions)
    sigma = np.full(sessions, 0.01)
    correlation = np.full(sessions, 0.10)
    state = np.full(sessions, "NORMAL", dtype="U20")
    quality = {}
    points = []
    stay = None
    companion = None

    if scenario == "CH-LAB-02":
        mu[mid:] = -0.0025
        state[mid:] = "LOW_MEAN"
        points = [mid]
    elif scenario == "CH-LAB-03":
        sigma[mid:] = 0.02
        state[mid:] = "HIGH_VOLATILITY"
        points = [mid]
    elif scenario == "CH-LAB-04":
        ramp = min(60, sessions - mid)
        sigma[mid:mid + ramp] = np.linspace(0.01, 0.02, ramp)
        sigma[mid + ramp:] = 0.02
        state[mid:mid + ramp] = "TRANSITION"
        state[mid + ramp:] = "HIGH_VOLATILITY"
        points = [mid]
    elif scenario in {"CH-LAB-05", "CH-LAB-12"}:
        stay = np.full(sessions, 0.85 if scenario == "CH-LAB-05" else 0.97)
        if scenario == "CH-LAB-12":
            stay[mid:] = 0.85
        binary = _markov(sessions, state_rng, stay)
        sigma[binary == 1] = 0.02
        state[binary == 1] = "HIGH_VOLATILITY"
        points = [mid] if scenario == "CH-LAB-12" else (np.flatnonzero(np.diff(binary)) + 1).tolist()
    elif scenario == "CH-LAB-06":
        start = int(state_rng.integers(sessions * 43 // 100, sessions * 63 // 100 + 1))
        end = start + 15
        mu[start:end] = -0.0075
        sigma[start:end] = 0.04
        state[start:end] = "CRISIS"
        points = [start, end]
    elif scenario == "CH-LAB-07":
        correlation[mid:] = 0.80
        state[mid:] = "HIGH_CORRELATION"
        points = [mid]
    elif scenario == "CH-LAB-08":
        quality[mid] = "OUTLIER"
    elif scenario == "CH-LAB-09":
        quality.update({pos: "MISSING" for pos in range(mid, mid + 3)})
    elif scenario == "CH-LAB-10":
        quality[mid] = "LATE_PUBLICATION"
    elif scenario == "CH-LAB-11":
        sigma[mid:] = 0.05
        state[mid:] = "NOVEL"
        points = [mid]

    shocks = shocks_rng.standard_normal(sessions)
    if scenario == "CH-LAB-08":
        shocks[mid] = 8 if state_rng.random() < 0.5 else -8
    returns = mu + sigma * shocks
    source = f"{LAB_VERSION}/{scenario}/{seed}"
    market = _build_dataset(
        "SYNTH", source, calendar, returns, open_rng.normal(0, 0.003, sessions),
        missing={index for index, event in quality.items() if event == "MISSING"},
        late=mid if scenario == "CH-LAB-10" else None,
    )
    if scenario == "CH-LAB-07":
        other = correlation * shocks + np.sqrt(1 - correlation**2) * companion_rng.standard_normal(sessions)
        companion = _build_dataset("SYNTH_B", source, calendar, 0.01 * other, open_rng.normal(0, 0.003, sessions))
    truth = tuple(
        TruthRow(session.session_id, state[pos].item(), float(mu[pos]), float(sigma[pos]), float(correlation[pos]),
                 None if stay is None else float(stay[pos]), quality.get(pos))
        for pos, session in enumerate(calendar)
    )
    return SyntheticMarket(market, truth, scenario, seed, tuple(calendar[pos].session_id for pos in points), companion)


def _probability_scores(truth: tuple[TruthRow, ...], probabilities: Mapping[str, float] | None) -> dict:
    if probabilities is None:
        return {"status": "not_evaluated", "reason": "no_probabilistic_model"}
    brier, log_loss, reliability = [], [], [[] for _ in range(5)]
    if set(probabilities) - {row.session_id for row in truth}:
        raise ValueError("Wahrscheinlichkeiten müssen sich auf Sitzungen im Szenario beziehen.")
    for row in truth:
        if row.session_id not in probabilities:
            continue
        probability = float(probabilities[row.session_id])
        if not isfinite(probability) or not 0 <= probability <= 1:
            raise ValueError("Wahrscheinlichkeiten müssen endlich sein und zwischen null und eins liegen.")
        target = float(row.volatility > 0.01)
        brier.append((probability - target) ** 2)
        actual = probability if target else 1 - probability
        if actual:
            log_loss.append(-log(actual))
        reliability[min(int(probability * len(reliability)), len(reliability) - 1)].append((probability, target))
    covered = len(brier)
    return {
        "status": "evaluated" if covered else "inconclusive",
        "target": "true_daily_sigma_above_0.01",
        "observations": covered,
        "coverage": covered / len(truth),
        "brier": float(np.mean(brier)) if covered else None,
        "log_loss": float(np.mean(log_loss)) if covered and len(log_loss) == covered else None,
        "zero_assigned_to_truth": covered - len(log_loss),
        "reliability": [{"lower_bound": index / len(reliability), "upper_bound": (index + 1) / len(reliability),
                         "observations": len(values), "mean_probability": float(np.mean(values, axis=0)[0]) if values else None,
                         "observed_frequency": float(np.mean(values, axis=0)[1]) if values else None}
                        for index, values in enumerate(reliability)],
    }


def _timestamp_checks(dataset: Dataset) -> dict[str, bool]:
    def rejected(**changes):
        try:
            replace(dataset, **changes)
        except ValueError:
            return True
        return False

    original = dataset.bars[0]
    return {
        "unordered_sessions_rejected": rejected(sessions=(dataset.sessions[1], dataset.sessions[0], *dataset.sessions[2:])),
        "duplicate_session_rejected": rejected(sessions=(dataset.sessions[0], *dataset.sessions)),
        "duplicate_bar_version_rejected": rejected(bars=(original, *dataset.bars)),
        "premature_bar_rejected": rejected(bars=(replace(original, available_at=dataset.sessions[0].opens_at), *dataset.bars[1:])),
    }


def evaluate(market: SyntheticMarket, *, alarm_run: int = 3, detection_window: int = 40,
             probabilities: Mapping[str, float] | None = None) -> dict:
    """Measure the frozen RV detector against the scenario's known changes."""
    if type(alarm_run) is not int or alarm_run < 1 or type(detection_window) is not int or detection_window < 1:
        raise ValueError("Alarmdauer und Trefferfenster müssen positive ganze Zahlen sein.")
    size = len(market.truth)
    refit = size
    training = size // 3
    warmup = min(20, size // 8)
    volatility_window = min(20, warmup)
    result = replay(market.dataset, ReplayConfig(
        warmup_sessions=warmup, train_sessions=training, refit_every=refit,
        volatility_window=volatility_window, min_train_samples=max(4, training // 2),
    ))
    locations = {row.session_id: index for index, row in enumerate(market.truth)}
    states = {point.session_id: point.volatility_state for point in result.states}
    alarms = []
    streak = 0
    for row in market.truth:
        streak = streak + 1 if states.get(row.session_id) == "HIGH_VOLATILITY" else 0
        if streak == alarm_run:
            alarms.append(row.session_id)
    matchable = set(alarms)
    events = []
    events_before_inference = 0
    first_evaluation = warmup + training
    for event in market.change_points:
        pos = locations[event]
        if pos < first_evaluation:
            events_before_inference += 1
            continue
        match = next((alarm for alarm in alarms if alarm in matchable
                      and 0 <= locations[alarm] - pos < detection_window), None)
        if match is not None:
            matchable.remove(match)
        events.append({"session_id": event, "alarm": match, "delay": None if match is None else locations[match] - pos,
                       "right_censored": match is None and size - pos < detection_window})
    delays = [event["delay"] for event in events if event["delay"] is not None]
    eligible = sum(state in {"LOW_VOLATILITY", "MEDIUM_VOLATILITY", "HIGH_VOLATILITY"} for state in states.values())
    quality = [row for row in market.truth if row.quality_event]
    report = {
        "scenario": market.scenario, "scenario_name": SCENARIOS[market.scenario], "seed": market.seed,
        "generator_version": market.generator_version, "sessions": size, "mode": "fixture",
        "method": "frozen_rv_persistent_high", "volatility_window": volatility_window,
        "eligible_sessions": eligible, "alarms": alarms, "events": events,
        "events_before_inference": events_before_inference,
        "false_alarms": len(matchable),
        "false_alarms_per_1000": 1000 * len(matchable) / eligible if eligible else None,
        "detected": len(delays), "missed": sum(event["alarm"] is None and not event["right_censored"] for event in events),
        "median_detection_delay": float(np.median(delays)) if delays else None,
        "state_coverage": eligible / size,
        "state_changes": sum(states.get(left.session_id) != states.get(right.session_id)
                             for left, right in zip(market.truth, market.truth[1:])),
        "quality_events": [{"session_id": row.session_id, "reason": row.quality_event, "state": states.get(row.session_id)}
                           for row in quality],
        "calibration": _probability_scores(market.truth, probabilities),
        "limitations": ["synthetic_only", "reference_detector_targets_high_volatility"],
    }
    if market.scenario == "CH-LAB-10":
        report["timestamp_checks"] = _timestamp_checks(market.dataset)
    return report


def evaluate_suite(scenario: str, seeds, *, sessions: int = 1512, alarm_run: int = 3,
                   detection_window: int = 40) -> dict:
    """Aggregate independent, explicitly designated synthetic evaluation seeds."""
    seeds = tuple(seeds)
    if not seeds or len(set(seeds)) != len(seeds):
        raise ValueError("Die Laborauswertung benötigt unterschiedliche, explizite Seeds.")
    reports = [evaluate(generate(scenario, seed, sessions), alarm_run=alarm_run, detection_window=detection_window)
               for seed in seeds]
    eligible = sum(report["eligible_sessions"] for report in reports)
    false_alarms = sum(report["false_alarms"] for report in reports)
    paths_with_alarm = sum(report["false_alarms"] > 0 for report in reports)
    interval = binomtest(paths_with_alarm, len(reports)).proportion_ci(method="wilson")
    delays = [event["delay"] for report in reports for event in report["events"] if event["delay"] is not None]
    misses = sum(report["missed"] for report in reports)
    return {
        "scenario": reports[0]["scenario"], "generator_version": LAB_VERSION, "mode": "fixture", "seeds": list(seeds),
        "replications": len(reports), "eligible_sessions": eligible, "false_alarms": false_alarms,
        "false_alarms_per_1000": 1000 * false_alarms / eligible if eligible else None,
        "replications_with_false_alarm_fraction": paths_with_alarm / len(reports),
        "replications_with_false_alarm_interval": [interval.low, interval.high],
        "detected": len(delays), "missed": misses, "detection_rate": len(delays) / (len(delays) + misses) if delays or misses else None,
        "delay_quantiles": np.quantile(delays, [0.25, 0.50, 0.75]).tolist() if delays else None,
        "state_coverage": eligible / (sessions * len(reports)),
        "limitations": ["synthetic_only", "reference_detector_targets_high_volatility"],
    }
