"""Reproduce the later research phases on explicitly synthetic data."""

from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd
import validierung as argos

from .advanced import TimedPanel, fit_statistical, structural_diagnostics
from .core import HIGH_VOLATILITY, LOW_VOLATILITY, MEDIUM_VOLATILITY, ReplayConfig, replay
from .intelligence import MacroRule, Vintage, cross_asset_state, fixture_vintage_reader, horizon_context, macro_state
from .laboratory import generate
from .monitoring import (MonitorWindow, OverlayPlan, ProspectiveObservation, ProspectivePlan, StatePoint,
                         drift_report, evaluate_forecasts, fit_transitions, meta_research_comparison,
                         prospective_review)


def _panels(snapshots):
    rows = [item for item in snapshots if item.log_return is not None]
    returns = np.asarray([item.log_return for item in rows])
    index = pd.DatetimeIndex([item.observation_at for item in rows[1:]])
    available = pd.DatetimeIndex([item.information_cutoff for item in rows[1:]])
    table = pd.DataFrame({"lagged_return": returns[:-1], "return": returns[1:]}, index=index)
    split = len(table) // 2
    return TimedPanel(table.iloc[:split], available[:split]), TimedPanel(table.iloc[split:], available[split:])


def _macro_fixture():
    utc = timezone.utc
    earlier = datetime(2026, 9, 15, 13, tzinfo=utc)
    release = datetime(2026, 10, 15, 13, tzinfo=utc)
    previous = date(2026, 8, 1)
    current = date(2026, 9, 1)
    records = [
        Vintage("SYNTH_PRICE", previous, 100, "index", "fixture-0", earlier.date(), earlier, earlier),
        Vintage("SYNTH_PRICE", current, 101, "index", "fixture-1", release.date(), release, release),
        Vintage("SYNTH_PRICE", current, 98, "index", "fixture-2", date(2026, 11, 1),
                release + timedelta(days=20), release + timedelta(days=20)),
    ]
    rules = [MacroRule("inflation", "SYNTH_PRICE", current, previous, "index", 90, change="relative")]
    return macro_state(fixture_vintage_reader(records), rules, release + timedelta(days=1),
                       release + timedelta(days=40), mode="historical_reconstruction")


def _transition_fixture(states):
    taxonomy = (LOW_VOLATILITY, MEDIUM_VOLATILITY, HIGH_VOLATILITY)
    points = [StatePoint(i, row.volatility_state, row.inferred_at.isoformat()) for i, row in enumerate(states)]
    split = 240
    model = fit_transitions(points[:split], taxonomy, points[split - 1].available_at)
    forecasts = [prediction for point in points[split:-1]
                 for prediction in model.forecast(point.session, point.available_at, point)]
    score = evaluate_forecasts(forecasts, points[split:], taxonomy, points[-1].available_at)
    overlay = OverlayPlan("fixture-plan-adaptive", model.model_id, model.fit_cutoff, taxonomy.index(HIGH_VOLATILITY))
    return model, score, forecasts, overlay


def _adaptive_fixture(data, states, forecasts, overlay):
    """Compare frozen overlay rules in the existing Argos simulator on one fixture."""
    from .research import study_costs

    positions = {x.session_id: x for x in data.bars}
    market = pd.DataFrame(
        [(positions[s.session_id].open, positions[s.session_id].close) for s in data.sessions],
        index=pd.DatetimeIndex([s.session_id for s in data.sessions]), columns=["Open", "Close"],
    )
    one_step = {f.origin_session: f for f in forecasts if f.target_session == f.origin_session + 1}
    dataset = {data.instrument_id: market}
    a = argos.sma_strategie(dataset, {"sma": 200})
    first = min(one_step)
    a.iloc[:first] = 0.0
    b, c, d = (a.copy() for _ in range(3))
    for i, state in enumerate(states[:-1]):
        if i < first or state.tradable_from != data.sessions[i + 1].opens_at:
            continue
        target = float(a.iat[i, 0])
        if state.volatility_state == HIGH_VOLATILITY:
            b.iat[i, 0] = target * 0.5
        if (prediction := one_step.get(i)) is None:
            continue
        if prediction.transition[overlay.state_index] >= 0.6:
            c.iat[i, 0] = target * 0.5
        d.iat[i, 0] = overlay.weights(target, prediction.transition, decision_at=state.inferred_at,
                                      available_at=prediction.issued_at, model_id=prediction.model_id)
    comparisons = {}
    for name, targets in (("A_baseline", a), ("B_simple", b), ("C_statistical", c), ("D_adaptive", d)):
        simulation = argos.simuliere(dataset, targets, study_costs(), ausfuehrung="open")
        returns = simulation.renditen.iloc[first + 1:]
        comparisons[name] = {"observations": len(returns), "net_return": float((1 + returns).prod() - 1),
                             "mean_exposure": float(simulation.gewichte.iloc[first + 1:, 0].mean()),
                             "total_cost": float(simulation.kosten.iloc[first + 1:].sum())}
    return {"model_id": overlay.model_id, "plan": asdict(overlay), "arms": comparisons,
            "scope": "synthetic_descriptive_comparison"}


def run_workbench(seed=20261201):
    """Run later components with known synthetic regimes, vintages and outcomes."""
    lab = generate("CH-LAB-05", seed, 480)
    data = lab.dataset
    rule_replay = replay(data, ReplayConfig(train_sessions=84, refit_every=63, min_train_samples=40))
    train, test = _panels(rule_replay.snapshots)
    statistical = {}
    for method in ("hmm", "markov_switching", "gmm", "kmeans"):
        model = fit_statistical(train, train.available_at[-1], method=method, seed=seed, max_iter=40)
        states = model.infer(test)
        statistical[method] = {"model_id": model.model_id, "training_sha256": model.training_sha256,
                               "fit_cutoff": model.fit_cutoff, "converged": model.converged,
                               "artifact": asdict(model),
                               "observations": len(states), "latest": states[-1],
                               "assignments": {name: sum(row["state"] == name for row in states)
                                               for name in sorted({row["state"] for row in states})}}
    returns = pd.concat([train.observations[["return"]], test.observations[["return"]]])
    breaks = structural_diagnostics(TimedPanel(returns, train.available_at.append(test.available_at)))

    cross = generate("CH-LAB-07", seed, 480)
    cutoff = cross.dataset.sessions[-1].closes_at + timedelta(hours=4)
    transition, forecast_scores, forecasts, overlay = _transition_fixture(rule_replay.states)
    start = test.observations.index[0].isoformat()
    rng = np.random.default_rng(seed)
    prospective_plan = ProspectivePlan("fixture-plan-forward", transition.model_id,
                                       train.available_at[-1].isoformat(), start, min_observations=30)
    observed = [ProspectiveObservation(t.isoformat(), available.isoformat(), transition.model_id, float(value))
                for t, available, value in zip(test.observations.index, test.available_at,
                                               rng.normal(0, 0.001, len(test.observations)))]
    reference = MonitorWindow(train.observations.index[0].isoformat(), start,
                              {"return": train.observations["return"].tolist()})
    current = MonitorWindow(start, test.available_at[-1].isoformat(),
                            {"return": test.observations["return"].tolist()})
    meta = meta_research_comparison([
        {"registration_ref": "fixture-meta", "arm": arm, "trial_id": "fixture-trial-1", "data_budget": 480,
         "dataset_ref": data.dataset_version, "window_ref": "fixture-calendar", "cost_ref": "fixture-cost",
         "research_minutes": 5, "independently_validated": False}
        for arm in ("baseline", "rule_based", "statistical")
    ], ("baseline", "rule_based", "statistical"))
    return {"data_mode": "fixture", "seed": seed, "statistical_models": statistical,
            "structural_changes": breaks, "macro": _macro_fixture(),
            "cross_asset": cross_asset_state((cross.dataset, cross.companion), cutoff),
            "multi_horizon": horizon_context(data, data.sessions[-1].closes_at + timedelta(hours=4)),
            "forecast": dict(forecast_scores, target_definition="future_rule_label_on_synthetic_prices"),
            "transition": {"model_id": transition.model_id, "states": transition.states,
                           "probabilities": transition.transition, "expected_durations": transition.expected_durations()},
            "adaptive_research": _adaptive_fixture(data, rule_replay.states, forecasts, overlay),
            "monitoring": drift_report(reference, current, {"feature:return": 0.2}),
            "prospective": prospective_review(prospective_plan, observed, test.available_at[-1].isoformat()),
            "meta_research": meta}
