"""CHR-001 walk-forward comparison on supplied, qualified daily datasets."""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import asdict, dataclass
from datetime import timedelta
from math import fsum, isfinite, sqrt
from random import Random
from sys import maxsize

import numpy as np
import pandas as pd
from scipy import stats

import validierung as argos
from Aegis.protocol import seed_for
from Aegis.statistics import Insufficient, bootstrap, drawdown, net_effect

from .core import Dataset, ReplayConfig, bar_asof, replay, wire


STUDY_ID = "CHR-001"
PERIODS_PER_YEAR = 252
SMA_WINDOW = 200
HIGH_WEIGHT = 0.5


def study_costs() -> argos.KostenModell:
    return argos.KostenModell(gebuehr_prozent=0.0005, gebuehr_fix=1.0, spread=0.0004, slippage=0.0005,
                            finanzierung_pa=0.06, leihgebuehr_pa=0.01, konto=10000, swap_pa=0.0)


@dataclass(frozen=True)
class StudyConfig:
    warmup_sessions: int = 201
    train_sessions: int = 756
    fold_sessions: int = 252
    min_folds: int = 4
    hac_lags: int = 20
    bootstrap_draws: int = 2000
    bootstrap_block: int = 20
    placebo_draws: int = 300
    placebo_minimum: int = 200
    placebo_attempts: int = 10000
    seed: int = 20261201
    economic_hurdle_annual: float = 0.01
    alternative_annual: float = 0.02
    close_delay_seconds: int = 0
    inference_delay_seconds: int = 0

    def __post_init__(self):
        limits = {
            "warmup_sessions": (SMA_WINDOW, 100000), "train_sessions": (4, 100000),
            "fold_sessions": (4, 100000), "min_folds": (1, 1000), "hac_lags": (0, 1000),
            "bootstrap_draws": (1, 100000), "bootstrap_block": (1, 1000),
            "placebo_draws": (1, 10000), "placebo_minimum": (1, 10000),
            "placebo_attempts": (1, 100000), "seed": (0, 2**64 - 1),
            "close_delay_seconds": (0, 86400), "inference_delay_seconds": (0, 86400),
        }
        for field, (low, high) in limits.items():
            value = getattr(self, field)
            if type(value) is not int or not low <= value <= high:
                raise ValueError(f"Ungültiges CHR-001-Feld {field}: erwartet wird eine Ganzzahl in [{low}, {high}].")
        if self.placebo_minimum > self.placebo_draws or self.placebo_draws > self.placebo_attempts:
            raise ValueError("Placebo-Mindestmenge, Zielmenge und Versuchslimit müssen aufsteigend sein.")
        if not (isfinite(self.economic_hurdle_annual) and isfinite(self.alternative_annual)
                and 0 <= self.economic_hurdle_annual < self.alternative_annual):
            raise ValueError("Die wirtschaftliche Hürde muss kleiner als die Alternativwirkung sein.")


def _market_frame(dataset):
    # The first published bar is the measurement of the actual session. Later
    # versions are only inputs to decisions whose cutoffs reach those versions.
    first = {}
    for bar in dataset.bars:
        usable = bar.open is not None and bar.close is not None and bar.open > 0 and bar.close > 0
        first.setdefault(bar.session_id, (bar.open, bar.close) if usable else (np.nan, np.nan))
    identifiers = [session.session_id for session in dataset.sessions]
    return pd.DataFrame([first.get(session, (np.nan, np.nan)) for session in identifiers],
                        index=identifiers, columns=["Open", "Close"], dtype=float)


def _sma_target(dataset, sessions, index, cutoff):
    if index + 1 < SMA_WINDOW:
        return None
    prices = []
    for session in sessions[index + 1 - SMA_WINDOW:index + 1]:
        bar = bar_asof(dataset, session.session_id, cutoff)
        if bar is None or bar.close is None or bar.close <= 0:
            return None
        prices.append(bar.close)
    return float(prices[-1] > fsum(prices) / SMA_WINDOW)


def _decisions(dataset, market, states, first_decision, end, size_scale):
    sessions = dataset.sessions
    openings = [session.opens_at for session in sessions]
    decisions = {}
    for index in range(first_decision, end - 1):
        state = states[sessions[index].session_id]
        baseline = _sma_target(dataset, sessions, index, state.information_cutoff)
        if baseline is None:
            continue
        execution_index = max(index + 1, bisect_right(openings, state.inferred_at))
        if execution_index >= end:
            continue
        high = state.volatility_state == "HIGH_VOLATILITY" and state.tradable_from is not None
        if high:
            execution_index = max(execution_index, bisect_left(openings, state.tradable_from))
        if execution_index < end:
            previous = decisions.get(execution_index)
            if previous is None or state.inferred_at >= previous[0].inferred_at:
                decisions[execution_index] = (state, baseline, baseline * (HIGH_WEIGHT if high else 1))

    desired = pd.DataFrame(np.nan, index=market.index, columns=["A", "B", "SIZE", "HOLD"])
    desired.iloc[0] = 0.0
    desired.loc[market.index[first_decision + 1:], "HOLD"] = 1.0
    for row, (_, baseline, filtered) in decisions.items():
        desired.iloc[row, :3] = baseline, filtered, baseline * size_scale

    # The legacy simulator executes each previous-row target at the next open.
    # Convert open-indexed intents into that input convention exactly once.
    return decisions, desired.ffill().shift(-1).ffill()


def _size_scale(dataset, snapshots, model, config):
    if model is None or model.reason is not None:
        return 1.0
    active = high = 0
    stop = config.warmup_sessions + config.train_sessions
    for index in range(config.warmup_sessions, stop):
        session = dataset.sessions[index]
        snapshot = snapshots[session.session_id]
        if snapshot.volatility is None:
            continue
        target = _sma_target(dataset, dataset.sessions, index, snapshot.information_cutoff)
        if target != 1.0:
            continue
        active += 1
        high += snapshot.volatility > model.high_threshold
    return 1 - (1 - HIGH_WEIGHT) * high / active if active else 1.0


def _simulate(dataset_id, market, target, costs):
    return argos.simuliere({dataset_id: market}, target.to_frame(dataset_id), costs, ausfuehrung="open")


def _arm_metrics(simulation, score, benchmark):
    net = simulation.renditen[score]
    if net.empty:
        return {"observations": 0}
    cost = simulation.kosten[score]
    weights = simulation.gewichte.iloc[:, 0]
    turnover = weights.diff().fillna(weights.iloc[0]).abs()[score]
    deviation = net.std(ddof=1)
    return {
        "observations": len(net), "mean_daily_net": float(net.mean()),
        "net_return": float((1 + net).prod() - 1), "annualized_mean_net": float(net.mean() * PERIODS_PER_YEAR),
        "annualized_sharpe": float(sqrt(PERIODS_PER_YEAR) * net.mean() / deviation) if deviation > 0 else None,
        "max_drawdown": float(drawdown(net).min()), "mean_daily_cost": float(cost.mean()),
        "orders": int(simulation.orders_je_tag[score].sum()), "turnover": float(turnover.sum()),
        "mean_exposure": float(weights[score].mean()), "time_in_market": float((weights[score] > 0).mean()),
        "mean_daily_benchmark_delta": float((net - benchmark[score]).mean()),
    }


def _effect(delta, config, score=None):
    score = pd.Series(True, index=delta.index) if score is None else score
    observed = delta[score]
    if observed.empty:
        return {"status": "inconclusive", "reason": "no_common_scored_sessions", "observations": 0,
                "mean_daily_delta": None, "annualized_delta": None}
    mean = float(observed.mean())
    hurdle = config.economic_hurdle_annual / PERIODS_PER_YEAR
    result = {"mean_daily_delta": mean, "annualized_delta": mean * PERIODS_PER_YEAR,
              "observations": len(observed), "scheduled_sessions": len(delta), "daily_hurdle": hurdle, "alpha": 0.05}
    if len(observed) < 4:
        return {**result, "status": "inconclusive", "reason": "fewer_than_four_scored_sessions"}
    influence = mean + (delta - mean).where(score, 0.0) / score.mean()
    try:
        effect = net_effect(influence, hurdle, config.hac_lags, alpha=0.05)
    except Insufficient as error:
        return {**result, "status": "inconclusive", "reason": str(error)}
    alternative = config.alternative_annual / PERIODS_PER_YEAR
    power = float(stats.norm.cdf((alternative - hurdle) / effect["se"] - stats.norm.isf(0.05)))
    result.update({"status": "estimated", "hac_lags": config.hac_lags, "hac_p_value": effect["p"],
                   "effective_observations": min(len(observed), effect["effective_observations"]), "hac_se": effect["se"],
                   "daily_interval": list(map(float, effect["confidence_interval"])),
                   "daily_one_sided_lower": effect["lower_one_sided"],
                   "nominal_power_at_alternative": power})
    if len(delta) >= config.bootstrap_block:
        paired = np.column_stack((delta.where(score, 0.0), score))
        estimates = [draw[:, 0].sum() / draw[:, 1].sum() for draw in bootstrap(
            paired, config.bootstrap_draws, config.bootstrap_block, seed_for(config.seed, "chronos.bootstrap"), stationary=True
        ) if draw[:, 1].any()]
        result["bootstrap_scored_resamples"] = len(estimates)
        result["bootstrap_daily_interval"] = np.quantile(estimates, [0.025, 0.975]).tolist() if estimates else None
    sensitivity = {}
    for lag in (10, 40):
        try:
            sensitivity[str(lag)] = list(map(float, net_effect(influence, hurdle, lag, alpha=0.05)["confidence_interval"]))
        except Insufficient:
            sensitivity[str(lag)] = None
    result["hac_sensitivity_intervals"] = sensitivity
    return result


def _bouts(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return list(zip(edges[::2], edges[1::2], strict=True))


def _candidate(rng, size, lengths, starts):
    placement = np.zeros(size, dtype=bool)
    for length in lengths:
        for start in rng.permutation(starts[length]):
            if not placement[max(0, start - 1):start + length + 1].any():
                placement[start:start + length] = True
                break
        else:
            return None
    return placement


def _relocate_bout(rng, reference, starts):
    periods = _bouts(reference)
    start, stop = periods[rng.integers(len(periods))]
    length = stop - start
    updated = reference.copy()
    updated[start:stop] = False
    for candidate in rng.permutation(starts[length]):
        if candidate != start and not updated[max(0, candidate - 1):candidate + length + 1].any():
            updated[candidate:candidate + length] = True
            return updated
    return None


def _executed(weights, fillable, previous=0.0):
    positions = np.maximum.accumulate(np.where(fillable, np.arange(len(weights)) + 1, 0))
    return np.r_[previous, weights][positions]


def _signature(weights, fold_ranges, scored, previous=0.0):
    change = np.abs(np.diff(weights, prepend=previous))
    result = []
    for low, high in fold_ranges:
        valid = scored[low:high]
        exposure = weights[low:high][valid]
        turnover = change[low:high][valid]
        result.append((float(exposure.mean()) if len(exposure) else 0.0, int((turnover > 1e-9).sum()),
                       float(turnover.sum())))
    return result


def _matches(candidate, reference):
    return all(abs(exposure - base) <= 0.01 and abs(orders - base_orders) <= 1
               and abs(turnover - base_turnover) <= 0.05 * base_turnover + 1e-9
               for (exposure, orders, turnover), (base, base_orders, base_turnover)
               in zip(candidate, reference, strict=True))


def _placebos(dataset, market, simulations, fold_ranges, score, cost, config):
    baseline = simulations["A"].gewichte.iloc[:, 0].to_numpy()
    filtered = simulations["B"].gewichte.iloc[:, 0].to_numpy()
    reduced = (baseline > 0) & (filtered < baseline)
    scored = score.to_numpy()
    fillable = market.notna().all(axis=1).to_numpy()
    reference = _signature(filtered, fold_ranges, scored)
    observed = float((simulations["B"].renditen - simulations["A"].renditen)[score].mean()) if score.any() else None
    options, match_details = [], []
    attempts = distinct = 0
    budget, remainder = divmod(config.placebo_attempts, len(fold_ranges))
    for index, (low, high) in enumerate(fold_ranges):
        rng = np.random.default_rng(seed_for(config.seed, f"chronos.placebo.fold.{index}"))
        valid = scored[low:high]
        eligible = (baseline[low:high] > 0) & valid
        original = reduced[low:high] & valid
        lengths = tuple(sorted((int(stop - start) for start, stop in _bouts(original)), reverse=True))
        bank = [original]
        seen = {np.packbits(original).tobytes()}
        tried = 0
        if lengths:
            starts = {length: np.flatnonzero(np.convolve(eligible, np.ones(length, dtype=int), mode="valid") == length)
                      for length in set(lengths)}
            previous = filtered[low - 1] if low else 0.0
            for tried in range(1, budget + int(index < remainder) + 1):
                # Combine joint redraws with local bout relocation. The latter
                # keeps the rare positions that match turnover at active edges.
                placement = (_candidate(rng, high - low, lengths, starts) if tried % 5 == 0
                             else _relocate_bout(rng, bank[rng.integers(len(bank))], starts))
                if placement is None:
                    continue
                key = np.packbits(placement).tobytes()
                if key in seen:
                    continue
                seen.add(key)
                weights = baseline[low:high] * np.where(placement, HIGH_WEIGHT, 1.0)
                actual = _executed(weights, fillable[low:high], previous)
                # Preserve the ending exposure to prevent a fold's alternative
                # from changing the next fold's starting turnover and cost.
                if actual[-1] != filtered[high - 1]:
                    continue
                if _matches(_signature(actual, [(0, len(actual))], valid, previous), [reference[index]]):
                    bank.append(placement)
                if len(bank) > config.placebo_draws:
                    break
        options.append(bank)
        attempts += tried
        distinct += len(seen) - 1
        exposure, orders, turnover = reference[index]
        match_details.append({"mean_exposure": exposure, "orders": orders, "turnover": turnover,
                              "reduction_bout_lengths": list(lengths), "matched_alternatives": len(bank) - 1})

    outcomes = []
    if observed is not None and any(len(bank) > 1 for bank in options):
        rng = Random(seed_for(config.seed, "chronos.placebo.combine"))
        combinations = 1
        for bank in options:
            combinations *= len(bank)
        if combinations <= maxsize:
            ranks = rng.sample(range(1, combinations), k=min(combinations - 1, config.placebo_draws))
        else:
            ranks = list(dict.fromkeys(rng.randrange(1, combinations) for _ in range(config.placebo_draws)))
        for rank in ranks:
            quotient = rank  # Rank zero is the observed path.
            weights = baseline.copy()
            for (low, high), bank in zip(fold_ranges, options, strict=True):
                quotient, option = divmod(quotient, len(bank))
                weights[low:high] *= np.where(bank[option], HIGH_WEIGHT, 1.0)
            actual = _executed(weights, fillable)
            if not _matches(_signature(actual, fold_ranges, scored), reference):
                continue
            opened = pd.Series(weights, index=market.index)
            placebo = _simulate(dataset.instrument_id, market, opened.shift(-1).ffill(), cost)
            executed = placebo.gewichte.iloc[:, 0].to_numpy()
            if not _matches(_signature(executed, fold_ranges, scored), reference):
                continue
            delta = float((placebo.renditen - simulations["A"].renditen)[score].mean())
            outcomes.append(delta)
    return {
        "status": "descriptive" if len(outcomes) >= config.placebo_minimum else "inconclusive",
        "matched": len(outcomes), "minimum": config.placebo_minimum, "attempts": attempts,
        "distinct_fold_draws": distinct, "mean_daily_deltas": outcomes,
        "daily_delta_quantiles": np.quantile(outcomes, [0.05, 0.50, 0.95]).tolist() if outcomes else None,
        "ties_or_better": sum(outcome >= observed for outcome in outcomes),
        "comparison": "conditioned_on_exposure_and_bout_lengths_descriptive", "p_value": None,
        "randomized_folds": sum(len(bank) > 1 for bank in options),
        "fold_match_reference": match_details,
    }


def _conditional(simulation, labels, score, benchmark):
    output = {}
    net = simulation.renditen
    weights = simulation.gewichte.iloc[:, 0]
    turnover = weights.diff().fillna(weights.iloc[0]).abs()
    for label in ("LOW_VOLATILITY", "MEDIUM_VOLATILITY", "HIGH_VOLATILITY", "UNKNOWN", "UNCERTAIN"):
        relevant = score & (labels == label)
        count = int(relevant.sum())
        if count == 0:
            output[label] = {"observations": 0, "regime_fraction": 0.0 if score.any() else None}
            continue
        values = net[relevant]
        excess = (net - benchmark)[relevant]
        if count > 20:
            try:
                # The influence series retains original session spacing.
                # Zero contribution on other dates avoids compressing gaps.
                timeline = relevant.loc[score.idxmax():]
                influence = (net - benchmark - excess.mean()).loc[timeline.index].where(timeline, 0.0) / timeline.mean()
                interval = net_effect(excess.mean() + influence, 0, 20, alpha=0.05)["confidence_interval"]
            except Insufficient:
                interval = None
        else:
            interval = None
        deviation = values.std(ddof=1)
        # Drawdown is computed within continuous episodes using each episode's
        # starting equity. A gap or another regime interrupts the episode.
        full = net.to_numpy()
        edges = np.flatnonzero(np.diff(np.r_[False, relevant.to_numpy(), False]))
        max_drawdown = min(float(drawdown(full[low:high]).min()) for low, high in zip(edges[::2], edges[1::2], strict=True))
        output[label] = {
            "observations": count, "regime_fraction": count / int(score.sum()),
            "mean_daily_net": float(values.mean()), "mean_daily_benchmark_delta": float(excess.mean()),
            "annualized_mean_net": float(values.mean() * PERIODS_PER_YEAR),
            "annualized_sharpe": float(sqrt(PERIODS_PER_YEAR) * values.mean() / deviation) if deviation > 0 else None,
            "benchmark_daily_interval": interval, "episode_max_drawdown": max_drawdown,
            "turnover": float(turnover[relevant].sum()), "mean_exposure": float(weights[relevant].mean()),
        }
    return output


def _rows(market, decision_map, simulations, first, end, score):
    fillable = market.notna().all(axis=1).to_numpy()
    amounts = {
        name: (sim.renditen.to_numpy(), sim.kosten.to_numpy(), sim.gewichte.iloc[:, 0].to_numpy())
        for name, sim in simulations.items()
    }
    changes = {name: np.abs(np.diff(arm[-1], prepend=0.0)) for name, arm in amounts.items()}
    current = pending = None
    rows = []
    for pos in range(first, end):
        if pos in decision_map:
            pending = decision_map[pos][0]
        if fillable[pos]:
            current = pending
        rows.append({
            "session_id": str(market.index[pos]), "scored": bool(score.iloc[pos]),
            "source_session": None if current is None else current.session_id,
            "volatility_state": "UNKNOWN" if current is None else current.volatility_state,
            "arms": {name: {"net": float(net[pos]), "cost": float(cost[pos]), "exposure": float(weights[pos]),
                            "turnover": float(changes[name][pos])} for name, (net, cost, weights) in amounts.items()},
        })
    return rows


def run_study(dataset: Dataset, instrument: str | None = None, config: StudyConfig | None = None) -> dict:
    """Evaluate the registered rule design without opening any local data sources."""
    if not isinstance(dataset, Dataset):
        raise TypeError("CHR-001 benötigt einen Chronos-Datensatz.")
    if instrument is not None and dataset.instrument_id != instrument:
        raise ValueError("Das Studieninstrument muss mit dem Datensatz übereinstimmen.")
    if dataset.data_mode == "pit_development" and dataset.instrument_id != "SPY":
        raise ValueError("Empirische CHR-001-Auswertung ist für SPY spezifiziert.")
    config = StudyConfig() if config is None else config
    if not isinstance(config, StudyConfig):
        raise TypeError("config muss eine StudyConfig sein.")

    limitations = ["exploratory_only", "no_independent_holdout", "timing_placebo_not_calibrated",
                   "illustrative_etf_execution_costs", "nominal_power_requires_calibration"]
    if dataset.data_mode == "fixture":
        limitations.append("synthetic_only")
    output = {
        "study_id": STUDY_ID, "mode": dataset.data_mode, "seed": config.seed, "protocol": asdict(config),
        "dataset": {"instrument_id": dataset.instrument_id, "dataset_version": dataset.dataset_version,
                    "normalized_fingerprint": dataset.normalized_fingerprint, "source_id": dataset.source_id,
                    "calendar_version": dataset.calendar_version, "price_basis": dataset.price_basis,
                    "manifest": wire(dataset.manifest)},
        "status": "inconclusive", "limitations": limitations,
        "folds": [], "rows": [], "states": [], "models": [], "arms": {}, "conditional": {}, "stress": {},
        "primary": _effect(pd.Series(dtype=float), config), "placebo": {"status": "not_evaluated", "matched": 0},
    }
    first_decision = config.warmup_sessions + config.train_sessions
    first = first_decision + 1
    complete_folds = max(0, len(dataset.sessions) - first) // config.fold_sessions
    if complete_folds == 0:
        output["reason"] = "no_complete_evaluation_fold"
        return output
    end = first + complete_folds * config.fold_sessions
    market = _market_frame(dataset).iloc[:end]
    if end < len(dataset.sessions):
        # Keep the run fingerprint tied to the entire supplied manifest. Use an
        # explicit calendar slice only for executions and the recorded OOS folds.
        output["unused_trailing_sessions"] = len(dataset.sessions) - end
    state_config = ReplayConfig(
        warmup_sessions=config.warmup_sessions, train_sessions=config.train_sessions, refit_every=config.fold_sessions,
        min_train_samples=config.train_sessions, expanding=True,
        close_delay=timedelta(seconds=config.close_delay_seconds),
        inference_delay=timedelta(seconds=config.inference_delay_seconds),
    )
    result = replay(dataset, state_config)
    states = {point.session_id: point for point in result.states}
    snapshots = {snapshot.session_id: snapshot for snapshot in result.snapshots}
    first_model = result.models[0] if result.models else None
    size_scale = _size_scale(dataset, snapshots, first_model, config)
    decisions, targets = _decisions(dataset, market, states, first_decision, end, size_scale)
    costs = study_costs()
    simulations = {name: _simulate(dataset.instrument_id, market, targets[name], costs) for name in targets}
    score = market.notna().all(axis=1)
    score.iloc[:first] = False
    if not score.iloc[first:].all():
        limitations.append("missing_execution_sessions_omitted_from_paired_estimate")
    rows = _rows(market, decisions, simulations, first, end, score)
    labels = pd.Series({row["session_id"]: row["volatility_state"] for row in rows}).reindex(market.index)
    a = simulations["A"].renditen
    b = simulations["B"].renditen
    benchmark = simulations["HOLD"].renditen
    fold_ranges = [(start, start + config.fold_sessions) for start in range(first, end, config.fold_sessions)]
    folds = []
    for fold_id, (start, stop) in enumerate(fold_ranges, start=1):
        state = states[dataset.sessions[start - 1].session_id]
        folds.append({
            "fold": fold_id, "first_session": str(market.index[start]), "last_session": str(market.index[stop - 1]),
            "training_end": wire(state.training_end), "fit_cutoff": wire(state.fit_cutoff), "model_id": state.model_id,
            "scored_sessions": int(score.iloc[start:stop].sum()),
        })
    placebo = _placebos(dataset, market, simulations, fold_ranges, score, costs, config)
    if placebo["randomized_folds"] < complete_folds:
        limitations.append("placebo_alternatives_unavailable_in_some_folds")
    output.update({
        "folds": folds, "rows": rows, "states": [{**wire(point), "mode": "filtered"} for point in result.states[:end - 1]],
        "models": [wire(model) for model in result.models[:complete_folds]],
        "arms": {name: _arm_metrics(sim, score, benchmark) for name, sim in simulations.items()},
        "conditional": {name: _conditional(simulations[name], labels, score, benchmark) for name in ("A", "B")},
        "primary": _effect((b - a).iloc[first:], config, score.iloc[first:]), "placebo": placebo,
        "size_scale": size_scale, "cost_model": asdict(costs),
    })
    output["arms"]["E"] = {key: placebo[key] for key in ("status", "matched", "daily_delta_quantiles")}
    if score.any():
        for factor in (1.5, 2.0, 3.0):
            stressed_cost = costs.mal(factor)
            left = _simulate(dataset.instrument_id, market, targets["A"], stressed_cost)
            right = _simulate(dataset.instrument_id, market, targets["B"], stressed_cost)
            output["stress"][str(factor)] = {"mean_daily_delta": float((right.renditen - left.renditen)[score].mean())}
    valid_model_folds = sum(model.reason is None for model in result.models[:complete_folds])
    output["valid_model_folds"] = valid_model_folds
    if valid_model_folds >= config.min_folds and output["primary"]["status"] == "estimated":
        output["status"] = "completed"
    else:
        output["reason"] = "insufficient_folds_or_effect_information"
    return output
