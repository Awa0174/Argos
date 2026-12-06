"""Transition forecasts, bounded research overlays and prospective diagnostics."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
import math

import numpy as np

from Aegis.statistics import Insufficient, net_effect
from modelle.drift import psi


def _time(value):
    timestamp = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(timestamp, datetime) or timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("A timezone-aware timestamp is required.")
    return timestamp


def _digest(payload):
    return sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()


def _probabilities(values, size):
    array = np.asarray(values, dtype=float)
    if array.shape != (size,) or not np.isfinite(array).all() or (array < 0).any() or (array > 1).any():
        raise ValueError("Invalid probability vector.")
    if not np.isclose(array.sum(), 1, atol=1e-10, rtol=0):
        raise ValueError("Probability vector must sum to one.")
    return array / array.sum()


@dataclass(frozen=True)
class StatePoint:
    session: int
    state: str
    available_at: str


@dataclass(frozen=True)
class TransitionModel:
    states: tuple[str, ...]
    counts: tuple[tuple[int, ...], ...]
    frequencies: tuple[float, ...]
    transition: tuple[tuple[float, ...], ...]
    fit_cutoff: str
    last_training_session: int
    training_sha256: str
    smoothing: float

    @property
    def model_id(self):
        return "transition-v1-" + _digest(vars(self))

    def expected_durations(self):
        """Geometric mean duration for a time-constant Markov transition matrix."""
        return {state: 1 / (1 - self.transition[i][i]) if self.transition[i][i] < 1 else None
                for i, state in enumerate(self.states)}

    def forecast(self, session, issued_at, current, *, horizons=(1, 5, 20)):
        if session <= self.last_training_session or _time(issued_at) <= _time(self.fit_cutoff):
            raise ValueError("Forecast origin must follow the training partition.")
        horizons = tuple(horizons)
        if not horizons or any(type(h) is not int or h < 1 for h in horizons) or len(set(horizons)) != len(horizons):
            raise ValueError("Specify distinct positive integer session horizons.")
        if isinstance(current, StatePoint):
            if current.session != session or _time(current.available_at) > _time(issued_at):
                raise ValueError("Origin state has a conflicting session or unavailable observation.")
            if current.state not in self.states:
                return []
            base = np.eye(len(self.states))[self.states.index(current.state)]
        else:
            base = _probabilities(current, len(self.states))
        return [Forecast(session, session + h, _time(issued_at).isoformat(), self.model_id,
                         tuple((base @ np.linalg.matrix_power(self.transition, h)).tolist()),
                         tuple(base.tolist()), self.frequencies)
                for h in horizons]


def fit_transitions(training, states, fit_cutoff, *, smoothing=0.5):
    """Estimate training-only counts, unconditional frequencies and transitions."""
    training, states, fit_cutoff = tuple(training), tuple(states), _time(fit_cutoff)
    if len(states) < 2 or len(set(states)) != len(states) or set(states) & {"UNKNOWN", "UNCERTAIN"}:
        raise ValueError("A stable taxonomy with at least two known states is required.")
    if smoothing <= 0 or not math.isfinite(smoothing) or len(training) < 2:
        raise ValueError("Training requires at least two observations and positive finite smoothing.")
    if any(_time(row.available_at) > fit_cutoff for row in training):
        raise ValueError("Training includes a state unavailable at the fit cutoff.")
    if any(a.session >= b.session for a, b in zip(training, training[1:])):
        raise ValueError("Training sessions must be sorted and unique.")
    lookup = {state: i for i, state in enumerate(states)}
    if any(row.state not in lookup and row.state not in {"UNKNOWN", "UNCERTAIN"} for row in training):
        raise ValueError("Training contains a state outside the registered taxonomy.")
    frequencies = np.full(len(states), smoothing)
    counts = np.zeros((len(states), len(states)), dtype=int)
    for row in training:
        if row.state in lookup:
            frequencies[lookup[row.state]] += 1
    for left, right in zip(training, training[1:]):
        if right.session == left.session + 1 and left.state in lookup and right.state in lookup:
            counts[lookup[left.state], lookup[right.state]] += 1
    if not counts.any():
        raise ValueError("No consecutive observed transitions in the training partition.")
    adjusted = counts + smoothing
    adjusted /= adjusted.sum(axis=1, keepdims=True)
    return TransitionModel(states, tuple(map(tuple, counts.tolist())), tuple((frequencies / frequencies.sum()).tolist()),
                           tuple(map(tuple, adjusted.tolist())), fit_cutoff.isoformat(), training[-1].session,
                           _digest([vars(row) for row in training]), smoothing)


@dataclass(frozen=True)
class Forecast:
    origin_session: int
    target_session: int
    issued_at: str
    model_id: str
    transition: tuple[float, ...]
    persistence: tuple[float, ...]
    frequency: tuple[float, ...]


def evaluate_forecasts(forecasts, targets, states, evaluation_cutoff, *, probability_floor=1e-12):
    """Score only matured target observations, paired by origin, target and horizon."""
    states = tuple(states)
    if len(states) < 2 or len(set(states)) != len(states) or not 0 < probability_floor < 1 / len(states):
        raise ValueError("Invalid taxonomy or probability floor.")
    cutoff = _time(evaluation_cutoff)
    by_session = {}
    for row in targets:
        if row.session in by_session:
            raise ValueError("Use one pinned target value per session.")
        by_session[row.session] = row
    by_horizon = {}
    seen = set()
    for forecast in forecasts:
        key = (forecast.origin_session, forecast.target_session, forecast.model_id)
        horizon = forecast.target_session - forecast.origin_session
        issue_time = _time(forecast.issued_at)
        if key in seen or horizon <= 0:
            raise ValueError("Forecasts need distinct origins and positive horizons.")
        seen.add(key)
        if issue_time > cutoff:
            continue
        daily = by_horizon.setdefault(horizon, {"matched": [], "missing_targets": 0})
        actual = by_session.get(forecast.target_session)
        if actual is None or actual.state not in states or _time(actual.available_at) > cutoff:
            daily["missing_targets"] += 1
            continue
        if _time(actual.available_at) <= issue_time:
            raise ValueError("Target was already available at forecast issue time.")
        target_index = states.index(actual.state)
        scores = {}
        for variant in ("transition", "persistence", "frequency"):
            probability = _probabilities(getattr(forecast, variant), len(states))
            realized = np.eye(len(states))[target_index]
            floor = np.maximum(probability, probability_floor)
            floor /= floor.sum()
            scores[variant] = (float(np.square(probability - realized).sum()),
                               float(-np.log(floor[target_index])), probability.tolist(), target_index)
        daily["matched"].append(scores)
    return {"evaluation_cutoff": cutoff.isoformat(), "probability_floor": probability_floor,
            "horizons": {str(horizon): _score_summary(rows, states) for horizon, rows in sorted(by_horizon.items())}}


def _score_summary(rows, states):
    result = {"observations": len(rows["matched"]), "missing_targets": rows["missing_targets"], "metrics": {}}
    for name in ("transition", "persistence", "frequency"):
        sample = [item[name] for item in rows["matched"]]
        if not sample:
            continue
        probs = np.asarray([item[2] for item in sample])
        target = np.asarray([item[3] for item in sample])
        bins = np.minimum((probs * 5).astype(int), 4)
        reliability = {}
        for i, state in enumerate(states):
            reliability[state] = []
            for bucket in range(5):
                mask = bins[:, i] == bucket
                if mask.any():
                    reliability[state].append({"bin": bucket, "observations": int(mask.sum()),
                                               "predicted": float(probs[mask, i].mean()),
                                               "observed": float((target[mask] == i).mean())})
        result["metrics"][name] = {"brier": float(np.mean([row[0] for row in sample])),
                                   "log_loss": float(np.mean([row[1] for row in sample])),
                                   "reliability": reliability}
    if result["metrics"]:
        result["paired_brier_difference"] = {baseline: result["metrics"]["transition"]["brier"] -
                                            result["metrics"][baseline]["brier"]
                                            for baseline in ("persistence", "frequency")}
    return result


@dataclass(frozen=True)
class OverlayPlan:
    """Bounded simulation-only exposure reduction tied to a registered model version."""

    registration_ref: str
    model_id: str
    frozen_at: str
    state_index: int
    maximum_reduction: float = 0.5

    def weights(self, baseline, probability, *, decision_at, available_at, model_id):
        if (not self.registration_ref or not self.model_id or model_id != self.model_id
                or not math.isfinite(baseline) or not 0 <= baseline <= 1
                or not 0 <= self.maximum_reduction <= 1 or self.state_index < 0):
            raise ValueError("Overlay requires a registered model and bounded long/cash exposure.")
        if _time(self.frozen_at) >= _time(decision_at) or _time(available_at) > _time(decision_at):
            raise ValueError("Overlay plan and probabilities must be available at the decision.")
        probs = _probabilities(probability, len(probability))
        if self.state_index >= len(probs):
            raise ValueError("Overlay state is outside the registered probability vector.")
        return float(baseline * (1 - self.maximum_reduction * probs[self.state_index]))


@dataclass(frozen=True)
class MonitorWindow:
    start: str
    end: str
    features: dict
    transitions: tuple | None = None
    model_parameters: tuple | None = None
    brier_scores: tuple | None = None
    net_effects: tuple | None = None
    concept_effects: tuple | None = None


def drift_report(reference, current, thresholds, *, minimum=20):
    """Compare disjoint periods against pre-specified alert thresholds."""
    if not _time(reference.start) < _time(reference.end) <= _time(current.start) < _time(current.end):
        raise ValueError("Reference and monitoring windows must be chronologically disjoint.")
    if minimum < 3 or any(not math.isfinite(value) or value < 0 for value in thresholds.values()):
        raise ValueError("Invalid monitoring thresholds or minimum.")
    results = {}

    def add(metric, value, observations):
        boundary = thresholds.get(metric)
        status = "INSUFFICIENT" if value is None else "UNCONFIGURED" if boundary is None else (
            "REVIEW" if value >= boundary else "WITHIN_LIMIT")
        results[metric] = {"value": value, "threshold": boundary, "observations": observations, "status": status}

    for key in sorted(set(reference.features) | set(current.features)):
        left, right = _optional_array(reference.features.get(key)), _optional_array(current.features.get(key))
        n = min(len(left), len(right))
        value = float(psi(left, right, klassen=min(10, minimum))) if n >= minimum else None
        add(f"feature:{key}", value, n)
    for key, name, size in (("transitions", "transition", 1), ("model_parameters", "model", 1),
                            ("brier_scores", "calibration", minimum), ("net_effects", "performance", minimum),
                            ("concept_effects", "concept", minimum)):
        left, right = _optional_array(getattr(reference, key)), _optional_array(getattr(current, key))
        n = min(left.size, right.size)
        value = None
        if n >= size:
            if name in {"transition", "model"}:
                if left.shape != right.shape:
                    raise ValueError(f"{name} projections must have the same ordering and shape.")
                value = float(np.max(np.abs(left - right)))
            else:
                value = float(right.mean() - left.mean()) if name == "calibration" else float(left.mean() - right.mean())
        add(name, value, n)
    return {"reference": {"start": reference.start, "end": reference.end, "sha256": _digest(vars(reference))},
            "current": {"start": current.start, "end": current.end, "sha256": _digest(vars(current))},
            "metrics": results, "review_requested": any(row["status"] == "REVIEW" for row in results.values()),
            "model_status": "UNCHANGED"}


def _optional_array(values):
    array = np.asarray(() if values is None else values, dtype=float)
    if array.ndim == 0 or not np.isfinite(array).all():
        raise ValueError("Monitoring metrics must use finite samples.")
    return array


@dataclass(frozen=True)
class ProspectivePlan:
    registration_ref: str
    model_id: str
    frozen_at: str
    starts_at: str
    min_observations: int = 60
    effect_floor: float = 0.0
    hac_lags: int = 10


@dataclass(frozen=True)
class ProspectiveObservation:
    observation_at: str
    available_at: str
    model_id: str
    net_difference: float


def prospective_review(plan, observations, evaluation_cutoff):
    """Assess genuinely new, settled observations against the frozen design."""
    cutoff = _time(evaluation_cutoff)
    start = _time(plan.starts_at)
    if (not plan.registration_ref or not plan.model_id or not _time(plan.frozen_at) < start <= cutoff
            or not 0 <= plan.hac_lags < plan.min_observations or plan.min_observations < 4
            or not math.isfinite(plan.effect_floor)):
        raise ValueError("Prospective plan must be registered before its valid observation window.")
    observations = tuple(observations)
    times = [_time(row.observation_at) for row in observations]
    if not all(left < right for left, right in zip(times, times[1:])):
        raise ValueError("Prospective observations must be sorted and unique.")
    for row, time in zip(observations, times):
        if (row.model_id != plan.model_id or not start <= time <= _time(row.available_at)
                or not math.isfinite(row.net_difference)):
            raise ValueError("Observation conflicts with the registered prospective design.")
    matured = []
    for row in observations[:plan.min_observations]:
        if _time(row.available_at) > cutoff:
            break
        matured.append(row)
    result = {"plan_sha256": _digest(vars(plan)), "observations_sha256": _digest([vars(row) for row in matured]),
              "settled": len(matured), "required": plan.min_observations, "status": "PENDING",
              "evaluation_cutoff": cutoff.isoformat()}
    if len(matured) < plan.min_observations:
        return result
    try:
        stats = net_effect([row.net_difference for row in matured], plan.effect_floor, plan.hac_lags, 0.05)
    except Insufficient:
        return dict(result, status="INCONCLUSIVE", reason="INSUFFICIENT_EFFECT_VARIATION")
    return dict(result, status="EVIDENCE_FOR_REVIEW", statistics=stats)


def meta_research_comparison(rows, arms):
    """Summarize paired registered research runs under the same budgets."""
    arms = tuple(arms)
    grouped = {}
    if len(arms) < 2 or len(set(arms)) != len(arms):
        raise ValueError("Specify distinct research arms.")
    for row in rows:
        if not row.get("registration_ref") or row["arm"] not in arms:
            raise ValueError("Each observation requires a registered arm.")
        trial = grouped.setdefault(row["trial_id"], {})
        if row["arm"] in trial:
            raise ValueError("Duplicate arm in a paired trial.")
        trial[row["arm"]] = row
    matched = [trial for trial in grouped.values() if set(trial) == set(arms) and
               len({(row["data_budget"], row["dataset_ref"], row["window_ref"], row["cost_ref"],
                     row["research_minutes"]) for row in trial.values()}) == 1]
    return {"paired_trials": len(matched), "excluded_trials": len(grouped) - len(matched),
            "independently_validated": {arm: sum(trial[arm]["independently_validated"] is True for trial in matched)
                                        for arm in arms}}
