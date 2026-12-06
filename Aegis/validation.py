"""Aegis-Orchestrator für den registrierten Argos-Tagespfad."""

import json
import math
import platform
from dataclasses import asdict, replace
from importlib.metadata import version

import numpy as np
import pandas as pd

import trendkorb
import validierung as argos

from . import __version__
from .data import code_version, engine_version, execution_version, market_data, partition_file
from .protocol import DAILY_TESTS, Check, decision, fingerprint, key, seed_for
from .statistics import Insufficient, bootstrap, holm, net_effect, sharpe_adjusted, tail_risk
from .verification import compare_execution, sma_signals


METHODS = {"sma": (argos.sma_strategie, argos.halten_strategie),
           "trendkorb": (trendkorb.strategie, trendkorb.korb_halten)}


def future_mutation(strategy, data, params, seed):
    original = strategy(data, params)
    rng = np.random.default_rng(seed)
    cuts = argos.stichproben_tage(len(original) - 1, 16, seed)
    for location in cuts:
        cut = original.index[location]
        changed = {symbol: frame.copy() for symbol, frame in data.items()}
        for frame in changed.values():
            suffix = frame.index > cut
            shifts = rng.lognormal(0, 0.6, suffix.sum())
            frame.loc[suffix, :] = frame.loc[suffix, :].mul(shifts, axis=0)
        mutated = strategy(changed, params).loc[:cut]
        prefix = original.loc[:cut]
        if (not prefix.index.equals(mutated.index) or not prefix.columns.equals(mutated.columns)
                or not np.allclose(prefix.to_numpy(), mutated.to_numpy(), atol=1e-10, rtol=0, equal_nan=True)):
            return {"cuts": len(cuts), "first_counterexample": cut.date().isoformat()}
    return {"cuts": len(cuts), "first_counterexample": None}


def _signature(sim):
    weights = sim.gewichte.to_numpy()
    active = weights > 1e-9
    transitions = np.diff(np.vstack([np.zeros((1, active.shape[1]), bool), active]), axis=0)
    # Absolute Klassen liefern für jede Pfadrotation dieselbe Einteilung.
    return (sim.trades, tuple(np.floor(active.mean(axis=0) / 0.05 + 1e-12).astype(int)),
            tuple((active.sum(axis=0) // 5).tolist()), tuple(transitions.sum(axis=0).tolist()))


def random_timing(data, trace, costs, draws, minimum, seed):
    baseline = argos.simuliere(data, trace, costs)
    signature = _signature(baseline)
    observed = argos.sharpe(baseline.renditen.iloc[1:])
    rng = np.random.default_rng(seed)
    values = trace.to_numpy()
    # Rotate desired holdings for the measured sessions. The prepending signal row
    # is only a warmup, and the final close cannot create another fill.
    signals = values[:-1]
    tried, ties_or_better, accepted = 0, 0, 0
    unique = {signals.tobytes()}
    for shift in rng.permutation(np.arange(1, len(signals))):
        tried += 1
        rotated = np.roll(signals, shift, axis=0)
        serial = rotated.tobytes()
        if serial in unique:
            continue
        unique.add(serial)
        simulated = argos.simuliere(data, pd.DataFrame(np.vstack([rotated, rotated[-1]]), index=trace.index,
                                                      columns=trace.columns), costs)
        if _signature(simulated) != signature:
            continue
        accepted += 1
        ties_or_better += argos.sharpe(simulated.renditen.iloc[1:]) >= observed
        if accepted >= draws:
            break
    return {"attempts": tried, "distinct_paths": len(unique), "matched": accepted, "minimum": minimum,
            "ties_or_better": int(ties_or_better), "observed_sharpe": observed,
            "p": float((1 + ties_or_better) / (1 + accepted)) if accepted >= minimum else None,
            "orders": baseline.trades}


def _check(gate, name, condition, reason, **metrics):
    status = "INCONCLUSIVE" if condition is None else "PASS" if condition else "FAIL"
    return Check(gate, name, status, reason, metrics)


def execution_stress(market, trace, costs, seed):
    previous = trace.shift(1).fillna(0.0)
    delayed_entry = trace.where(trace <= previous, previous)
    delayed_exit = trace.where(trace >= previous, previous)
    rng = np.random.default_rng(seed)
    missing = trace.mask(pd.Series(rng.random(len(trace)) < 0.05, index=trace.index)).ffill().fillna(0.0)
    requested = trace.shift(1).fillna(0.0)
    order_direction = np.sign(requested - requested.shift(1).fillna(0.0))
    gaps = {symbol: frame.copy() for symbol, frame in market.items()}
    for symbol in trace.columns:
        gaps[symbol].loc[trace.index, "Open"] *= 1 + 0.005 * order_direction[symbol]
    scenarios = {
        "delayed_entry": (market, delayed_entry, costs),
        "delayed_exit": (market, delayed_exit, costs),
        "missed_fills": (market, missing, costs),
        "spread_shock": (market, trace, replace(costs, spread=costs.spread * 3)),
        "financing_stress": (market, trace, replace(costs, finanzierung_pa=costs.finanzierung_pa * 3,
                                                      leihgebuehr_pa=costs.leihgebuehr_pa * 3,
                                                      swap_pa=costs.swap_pa * (3 if costs.swap_pa > 0 else 0))),
        "adverse_opening_gaps": (gaps, trace, costs),
    }
    results = {}
    for name, (data, weights, cost) in scenarios.items():
        try:
            simulation = argos.simuliere(data, weights, cost)
            results[name] = {"orders": simulation.trades, "mean_daily_net": float(simulation.renditen.iloc[1:].mean()),
                             "sharpe": argos.sharpe(simulation.renditen.iloc[1:])}
        except ValueError as error:
            results[name] = {"status": "INVALID", "reason": str(error)}
    return results


def _evidence(data, protocol, checks, calibration):
    methods = protocol["strategy"]
    strategy, comparator = METHODS[methods["method"]]
    temporal, stats, robust = [protocol[k] for k in ("temporal", "statistics", "robustness")]
    seed = protocol["seed"]
    params = methods["parameters"]
    costs = argos.KostenModell(**protocol["costs"])
    market, index = data.data, data.sessions
    warmup = max(p["sma"] for p in params)
    required = warmup + temporal["training_sessions"] + temporal["test_sessions"] * temporal["min_folds"]
    if len(index) < required:
        raise Insufficient(f"Benötigt werden mindestens {required} Entwicklungssitzungen")
    weights, independent, count, mutations = {}, {}, 0, 0
    for param in params:
        parameter_key = json.dumps(param, sort_keys=True)
        replay = argos.pruefe_lookahead(strategy, market, param, stichproben=200, seed=seed_for(seed, "replay"))
        mutation = future_mutation(strategy, market, param, seed_for(seed, "mutation"))
        count += replay.verglichen
        mutations += mutation["cuts"]
        if replay or mutation["first_counterexample"]:
            checks.append(Check("01", "leakage", "INVALID", "Frühere Signale reagieren auf spätere Daten",
                                {"parameter": param, "replay": replay[:3], "mutation": mutation}))
            return None
        weights[parameter_key] = strategy(market, param)
        signals = sma_signals(market, param["sma"])
        if methods["method"] == "trendkorb":
            month_start = signals.index.to_series().dt.to_period("M").ne(signals.index.to_series().dt.to_period("M").shift())
            month_start.iloc[0] = False
            signals = signals.where(month_start).ffill().fillna(0.0)
        independent[parameter_key] = not np.allclose(weights[parameter_key], signals, atol=1e-12, rtol=0)
    checks.append(Check("01", "leakage", "PASS", "Replay und Rohdatenmutation stabil",
                        {"replayed_decisions": count, "mutated_cutoffs": mutations}))

    def signal(param):
        return weights[json.dumps(param, sort_keys=True)]

    def evaluate(param):
        return argos.simuliere(market, signal(param), costs).renditen

    wf = argos.walk_forward(evaluate, params, index, math.nextafter(temporal["training_sessions"] / 252, math.inf),
                            math.nextafter(temporal["test_sessions"] / 252, math.inf), warmup, temporal["anchored"])
    trace = argos.gewichte_der_testjahre(wf, signal, index)
    test_index = trace.index[1:]
    simulated = argos.simuliere(market, trace, costs)
    net = simulated.renditen.loc[test_index]
    if calibration and calibration["sessions"] > len(net):
        raise Insufficient("OOS-Stichprobe ist kleiner als die registrierte Laborkalibrierung")
    reference_weights = comparator(market).loc[trace.index]
    benchmark = argos.simuliere(market, reference_weights, costs).renditen.loc[test_index]
    sharpe = argos.sharpe(net)
    benchmark_sharpe = argos.sharpe(benchmark)
    checks.append(_check("02", "benchmark", sharpe > benchmark_sharpe, "Sharpe-Vergleich auf gemeinsamen Sitzungen",
                         strategy=sharpe, benchmark=benchmark_sharpe, mean_net_difference=float((net - benchmark).mean())))
    stress = {}
    for factor in (1, 1.5, 2, 3):
        stressed = argos.simuliere(market, trace, costs.mal(factor))
        returns = stressed.renditen.loc[test_index]
        stress[str(factor)] = {"mean_daily_net": float(returns.mean()), "sharpe": argos.sharpe(returns),
                               "sum_recorded_daily_costs": float(stressed.kosten.loc[test_index].sum())}
    checks.append(_check("02", "costs", stress["1"]["sharpe"] > 0 and stress["2"]["sharpe"] > 0,
                         "Angesetzte Basiskosten und doppelter Kostensatz", scenarios=stress,
                         diagnostic_scopes=execution_stress(market, trace, costs, seed_for(seed, "execution"))))

    try:
        effect = net_effect(net - benchmark, stats["min_effect"], stats["hac_lags"], stats["alpha"])
        enough = (effect["effective_observations"] >= stats["min_effective"]
                  and effect["power_at_effect_vs_zero"] >= stats["power"])
        status = True if enough and effect["p"] < stats["alpha"] else (
            False if enough and effect["confidence_interval"][1] <= stats["min_effect"] else None)
        checks.append(_check("03", "net_effect", status, "HAC-Inferenz für den benchmarkbereinigten Nettomehreffekt", **effect))
    except Insufficient as error:
        effect = None
        checks.append(Check("03", "net_effect", "INCONCLUSIVE", str(error)))

    alternative_returns = {}
    for param_key, weight in weights.items():
        alternative = argos.simuliere(market, weight.loc[trace.index], costs).renditen.loc[test_index]
        alternative_returns[param_key] = alternative
    pvalues = {"primary": effect["p"] if effect is not None else 1.0}
    for param_key, values in alternative_returns.items():
        try:
            pvalues[param_key] = net_effect(values - benchmark, stats["min_effect"], stats["hac_lags"], stats["alpha"])["p"]
        except Insufficient:
            pvalues[param_key] = 1.0
    corrected = holm(pvalues)
    complete = protocol["hypothesis"]["trial_history"] == "complete"
    checks.append(_check("03", "multiple_testing", True if complete and corrected["primary"] < stats["alpha"] else None,
                         "Holm über den registrierten primären Vergleich und die Parameterfamilie",
                         raw_p=pvalues, holm_p=corrected, declared_trial_history_complete=complete))
    try:
        trial_sharpes = [argos.sharpe(values) for values in alternative_returns.values()]
        dsr = sharpe_adjusted(net, trial_sharpes, stats["legacy_dsr_floor"], stats["hac_lags"])
        dsr_pass = (dsr["legacy_p"] < stats["alpha"] and dsr["classical_dsr"] > 1 - stats["alpha"]
                    and dsr["dependence_adjusted_p"] < stats["alpha"])
        checks.append(_check("03", "deflated_sharpe", dsr_pass if complete else None,
                             "Klassische DSR, Argos-Hürde und HAC-Evidenz", **dsr))
    except Insufficient as error:
        checks.append(Check("03", "deflated_sharpe", "INCONCLUSIVE", str(error)))

    training = float(wf.tabelle["Sharpe_Training"].mean())
    consistently = training >= temporal["training_sharpe"] and sharpe >= temporal["transfer"] * training
    folds = [{"parameters": json.loads(param_key), "start": start.date().isoformat(), "last": end.date().isoformat()}
             for param_key, start, end in wf.fenster]
    checks.append(_check("04", "walk_forward", consistently, "Verkettete Zielgewichte mit realem Positionswechsel",
                         folds=folds, mean_training_sharpe=training, oos_sharpe=sharpe, observations=len(net)))
    placebo = random_timing(market, trace, costs, robust["placebo_draws"], robust["min_placebos"], seed_for(seed, "placebo"))
    checks.append(_check("04", "random_timing", None if placebo["p"] is None else placebo["p"] < stats["alpha"],
                         "Vergleichbare Rotationen mit übereinstimmenden Ausführungsklassen", **placebo))
    selected = folds[-1]["parameters"]
    neighbors = {k: float((values - benchmark).mean()) for k, values in alternative_returns.items()
                 if abs(json.loads(k)["sma"] - selected["sma"]) <= max(1, 0.25 * selected["sma"])}
    fraction = sum(value > stats["min_effect"] for value in neighbors.values()) / len(neighbors)
    checks.append(_check("04", "parameters", fraction >= robust["min_parameter_fraction"] if len(neighbors) > 1 else None,
                         "Registrierte lokale Parameternachbarschaft auf Entwicklungsdaten", effects=neighbors,
                         fraction=fraction, selected=selected))
    tail = tail_risk(net)
    try:
        stress_dd = [tail_risk(sample)["max_drawdown"] for sample in bootstrap(
            net, robust["bootstrap_draws"], robust["block"], seed_for(seed, "tail"))]
        tail["bootstrap_drawdown_q05"] = float(np.quantile(stress_dd, 0.05))
        risk_pass = min(tail["max_drawdown"], tail["bootstrap_drawdown_q05"]) >= -robust["max_drawdown"]
    except Insufficient:
        risk_pass = None
    checks.append(_check("04", "tail_risk", risk_pass, "Historischer und gebootstrappter Drawdown ab Startkapital", **tail))
    errors = compare_execution(market, trace, costs, simulated)
    statuses = not any(independent.values()) and max(errors.values()) <= 1e-8
    checks.append(Check("05", "reference", "PASS" if statuses else "INVALID",
                        "Unabhängige Signal- und Ausführungsrechnung", {"absolute_differences": errors,
                                                                          "signal_difference_by_parameter": independent}))
    return selected


def _calibration(protocol, reference):
    settings = protocol["statistics"]
    if protocol["scope"] != "research" or protocol["purpose"] != "confirmatory":
        return None
    if reference is None:
        raise Insufficient("Registrierte Null- und Power-Kalibrierung fehlt")
    report = reference["body"]
    if (report["engine_sha256"] != engine_version() or report["alpha"] != settings["alpha"]
            or report["injected_daily_effect"] != settings["min_effect"] or report["hac_lags"] != settings["hac_lags"]
            or report["variants"] != len(protocol["strategy"]["parameters"]) + 1):
        raise Insufficient("Laborkalibrierung gehört zu einer anderen Methode, Effektgröße oder Testfamilie")
    if not all(s["familywise_false_positive"]["wilson_95"][1] <= settings["family_alpha"]
               and s["power"]["wilson_95"][0] >= settings["power"] for s in report["scenarios"]):
        raise Insufficient("Kalibrierung erreicht registriertes Fehlerbudget oder Power-Ziel nicht")
    return report


def development(protocol, request, registration, development_dir, calendar, calibration_reference=None):
    checks = []
    selected = None
    current_check = ("00", "registration")
    try:
        if protocol["strategy"]["code_sha256"] != code_version(protocol["strategy"]["method"]):
            raise ValueError("Argos-Regelcode weicht von der Vorregistrierung ab")
        if protocol["strategy"]["method"] == "trendkorb" and set(protocol["strategy"]["symbols"]) != set(trendkorb.MAERKTE):
            raise ValueError("Beim Argos-Trendkorb ist das tatsächliche vollständige Universum erforderlich")
        calibration = _calibration(protocol, calibration_reference)
        checks.append(Check(*current_check, "PASS", "Protokoll, Hypothese und Argos-Version sind gebunden",
                            {"calibration_sha256": calibration_reference["sha256"] if calibration else None}))
        current_check = ("01", "data_integrity")
        path = partition_file(development_dir, protocol["data"]["development_sha256"])
        market = market_data(protocol, "development", path, calendar)
        checks.append(Check(*current_check, "PASS", "Geprüfte OHLC-Kurse und festgeschriebener Kalender",
                            {"sessions": len(market.sessions), "symbols": list(market.data), "data_sha256": market.sha256}))
        current_check = ("04", "walk_forward")
        selected = _evidence(market, protocol, checks, calibration)
    except (OSError, ValueError, KeyError, ArithmeticError, TypeError) as error:
        covered = {(c.gate, c.name) for c in checks}
        current_check = current_check if current_check not in covered else next(
            (test for test in DAILY_TESTS if test not in covered), current_check)
        checks.append(Check(*current_check, "INCONCLUSIVE" if isinstance(error, Insufficient) else "INVALID", str(error)))
    status = decision(checks, DAILY_TESTS, "DEVELOPMENT_PASS")
    lookup = {(check.gate, check.name): check for check in checks}
    return {"contract_version": 1, "request": request, "protocol": registration["protocol"],
            "protocol_sha256": registration["sha256"], "strategy": protocol["strategy"]["id"],
            "scope": protocol["scope"], "purpose": protocol["purpose"], "decision": status,
            "selected_parameters": selected, "engine": __version__, "engine_sha256": engine_version(),
            "execution_sha256": execution_version(), "platform": {"python": platform.python_version(),
                **{name: version(name) for name in ("numpy", "pandas", "scipy")}},
            "checks": [asdict(lookup.get((gate, name), Check(gate, name, "PENDING", "Vorbedingung noch offen")))
                       for gate, name in DAILY_TESTS], "input_identity": fingerprint([protocol["data"], protocol["strategy"]])}


def run(registry, request, protocol_ref, development_dir, calendar, *, repeat=False):
    request = key(request)
    record = registry.require("protocol", protocol_ref)
    registration = {"protocol": protocol_ref, "sha256": record["sha256"]}
    registry.put("request", request, registration)
    previous = registry.get("development", request)
    if previous and not repeat:
        return previous["body"]
    calibration_id = record["body"]["statistics"]["calibration_id"]
    calibration = registry.get("laboratory", calibration_id) if calibration_id else None
    result = development(record["body"], request, registration, development_dir, calendar, calibration)
    registry.put("development", request, result)
    return result
