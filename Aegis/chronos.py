"""Independent technical checks for Chronos's registered exploratory study."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from statistics import stdev


CHECK_PROFILE = "chronos.volatility.validation.v1"


def _check(test, status, reason, **metrics):
    return {"test": test, "status": status, "reason": reason, "metrics": metrics}


def _instant(value):
    point = datetime.fromisoformat(value)
    if point.utcoffset() is None:
        raise ValueError("Instant requires a UTC offset")
    return point


def _timing(dataset, result):
    test = "decision_timing"
    states = result.get("states")
    if not states:
        return _check(test, "inconclusive", "Keine auswertbaren Inferenzzeitpunkte im Studienartefakt.")
    sessions = {row["session_id"]: row for row in dataset["sessions"]}
    opens = {_instant(row["opens_at"]) for row in sessions.values()}
    errors = 0
    observed = 0
    unique = set()
    for row in states:
        try:
            session = sessions[row["session_id"]]
            close = _instant(session["closes_at"])
            observation = _instant(row["observation_at"])
            cutoff = _instant(row["information_cutoff"])
            inferred = _instant(row["inferred_at"])
            tradable = row.get("tradable_from")
            model_end = row.get("training_end")
            fit = row.get("fit_cutoff")
            valid = row["session_id"] not in unique and row["mode"] == "filtered"
            unique.add(row["session_id"])
            valid &= observation == close and observation <= cutoff <= inferred
            if model_end is not None and fit is not None:
                valid &= _instant(model_end) <= _instant(fit) < cutoff
            elif model_end is not None:
                valid = False
            if tradable is not None:
                when = _instant(tradable)
                valid &= inferred < when and when in opens
                valid &= model_end is not None
            observed += 1
            errors += not valid
        except (KeyError, TypeError, ValueError, OverflowError):
            errors += 1
    return _check(test, "fail" if errors else "pass",
                  "Inferenz- oder Sitzungstiming verletzt." if errors else "Kausale Zeitgrenzen sind konsistent.",
                  observations=observed, invalid_observations=errors)


def _rv20(sessions, vintages, index, cutoff):
    if index < 20:
        return None
    prices = []
    for session_id in sessions[index - 20:index + 1]:
        candidates = [value for released, value in vintages.get(session_id, ()) if released <= cutoff]
        price = candidates[-1] if candidates else None
        if price is None or price <= 0:
            return None
        prices.append(math.log(price))
    return stdev([right - left for left, right in zip(prices, prices[1:])]) * math.sqrt(252)


def _linear_quantile(ordered, probability):
    index = (len(ordered) - 1) * probability
    left = int(index)
    return ordered[left] + (index - left) * (ordered[min(left + 1, len(ordered) - 1)] - ordered[left])


def _fold_errors(models, parameters, calendar, sessions, vintages):
    delay = timedelta(seconds=parameters["close_delay_seconds"])
    warmup = parameters["warmup_sessions"]
    minimum = parameters["train_sessions"]
    errors = 0
    for fold, model in enumerate(models):
        effective = warmup + minimum + fold * parameters["fold_sessions"]
        cutoff = _instant(calendar[effective - 1]["closes_at"]) + delay
        effective_at = _instant(calendar[effective]["closes_at"]) + delay
        samples = []
        latest = None
        for index in range(warmup, effective):
            estimate = _rv20(sessions, vintages, index, cutoff)
            if estimate is not None:
                latest = _instant(calendar[index]["closes_at"])
                samples.append(estimate)
        reported_end = _instant(model["training_end"]) if model["training_end"] else None
        valid = (model["train_count"] == len(samples) and reported_end == latest
                 and _instant(model["fit_cutoff"]) == cutoff and _instant(model["effective_at"]) == effective_at)
        reported = (model["low_threshold"], model["high_threshold"])
        if len(samples) >= minimum:
            samples.sort()
            expected = [_linear_quantile(samples, p) for p in (0.25, 0.75)]
            valid &= all(value is not None and math.isclose(value, target, rel_tol=1e-10, abs_tol=1e-12)
                         for value, target in zip(reported, expected, strict=True))
        else:
            valid &= reported == (None, None)
        errors += not valid
    return errors


def _volatility(dataset, result, parameters):
    test = "volatility_rule_recalculation"
    states = result.get("states")
    models = result.get("models")
    if not states or not models:
        return _check(test, "inconclusive", "Kein auswertbarer Volatilitätsfit im Studienartefakt.")
    calendar = dataset["sessions"]
    sessions = [row["session_id"] for row in calendar]
    sessions_index = {session_id: index for index, session_id in enumerate(sessions)}
    by_id = {model["model_id"]: model for model in models}
    vintages = {}
    for bar in dataset["bars"]:
        vintages.setdefault(bar["session_id"], []).append((_instant(bar["available_at"]), bar["close"]))
    try:
        invalid_fits = _fold_errors(models, parameters, calendar, sessions, vintages)
    except (IndexError, KeyError, TypeError, ValueError, OverflowError):
        return _check(test, "invalid", "Die Modellmanifeste enthalten keine auswertbaren Trainingsgrenzen.")
    errors = 0
    observations = 0
    for state in states:
        try:
            model = by_id.get(state.get("model_id"))
            index = sessions_index[state["session_id"]]
            cutoff = _instant(state["information_cutoff"])
            expected = _rv20(sessions, vintages, index, cutoff)
            observed = state.get("volatility")
            match = observed is None if expected is None else (
                observed is not None and math.isclose(expected, _finite(observed), rel_tol=1e-10, abs_tol=1e-12)
            )
            match &= state.get("model_id") is None or model is not None
            target = "UNKNOWN"
            if model is not None:
                match &= (_instant(model["effective_at"]) <= _instant(state["inferred_at"])
                          and state["fit_cutoff"] == model["fit_cutoff"]
                          and state["training_end"] == model["training_end"])
                low, high = model["low_threshold"], model["high_threshold"]
                if expected is not None and low is not None and high is not None and low < high:
                    target = "MEDIUM_VOLATILITY"
                    if observed < low:
                        target = "LOW_VOLATILITY"
                    elif observed > high:
                        target = "HIGH_VOLATILITY"
            errors += not (match and state["volatility_state"] == target)
            observations += expected is not None and model is not None
        except (KeyError, TypeError, ValueError, OverflowError):
            errors += 1
    if not errors and not invalid_fits and not observations:
        return _check(test, "inconclusive", "Es liegen keine auswertbaren RV20-Zustände mit Modellversion vor.")
    failed = bool(errors or invalid_fits)
    return _check(test, "fail" if failed else "pass",
                  "RV20, Fitquantile, Fitreferenz oder Regelklassifikation weichen ab." if failed else
                  "RV20, Fitquantile und Klassen aus zeitgerechten Kursversionen gegengerechnet.",
                  observations=observations, invalid_observations=errors, invalid_fits=invalid_fits)


def _finite(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Finite numeric value required")
    return value


def _returns(dataset, result, costs):
    test = "paired_net_recalculation"
    rows = result.get("rows")
    if not rows:
        return _check(test, "inconclusive", "Keine gepaarten Nettoerträge zur unabhängigen Gegenrechnung.")
    try:
        identifiers = [row["session_id"] for row in rows]
        calendar = [row["session_id"] for row in dataset["sessions"]]
        start = calendar.index(identifiers[0])
        if identifiers != calendar[start:start + len(rows)]:
            return _check(test, "fail", "Vergleichssitzungen sind doppelt oder unsortiert.", observations=len(rows))
        first_prices = {}
        for bar in sorted(dataset["bars"], key=lambda bar: (_instant(bar["available_at"]), bar["version"])):
            first_prices.setdefault(bar["session_id"], (bar["open"], bar["close"]))
        valid_prices = {
            session: (opening, close) for session, (opening, close) in first_prices.items()
            if opening is not None and close is not None and opening > 0 and close > 0
        }
        previous_close = next((valid_prices[session][1] for session in reversed(calendar[:start])
                               if session in valid_prices), None)
        variable_cost = costs["gebuehr_prozent"] + costs["spread"] / 2 + costs["slippage"]
        fixed_cost = costs["gebuehr_fix"] / costs["konto"]
        if costs["swap_pa"] != 0:
            return _check(test, "invalid", "Prüfprofil erfordert das registrierte Long/Cash-Kostenmodell ohne Swap.")
        previous_exposures = [0.0, 0.0]
        deltas = []
        for row in rows:
            if row.get("source_session") is not None and row["source_session"] >= row["session_id"]:
                return _check(test, "fail", "Ein Schlussmerkmal wird am eigenen oder einem früheren Open ausgeführt.")
            prices = valid_prices.get(row["session_id"])
            if row["scored"] is not (prices is not None):
                return _check(test, "fail", "Wertung und Kursverfügbarkeit weichen voneinander ab.")
            if prices is None:
                continue
            opening, close = prices
            overnight = (opening / previous_close - 1) if previous_close is not None else 0
            intraday = close / opening - 1
            pair = [row["arms"][arm] for arm in ("A", "B")]
            computed, exposures = [], []
            for arm, previous in zip(pair, previous_exposures, strict=True):
                exposure = _finite(arm["exposure"])
                turnover = abs(exposure - previous)
                cost = turnover * variable_cost + (fixed_cost if turnover > 1e-9 else 0)
                net = (1 + previous * overnight) * (1 + exposure * intraday) - 1 - cost
                if not (0 <= exposure <= 1 and math.isclose(cost, _finite(arm["cost"]), abs_tol=1e-12)
                        and math.isclose(net, _finite(arm["net"]), abs_tol=1e-12)
                        and math.isclose(turnover, _finite(arm["turnover"]), abs_tol=1e-12)):
                    return _check(test, "fail", "Ein Sitzungswert lässt sich aus Kurs, Exposition und Kosten nicht ableiten.")
                computed.append(net)
                exposures.append(exposure)
            a, b = computed
            previous_close = close
            previous_exposures = exposures
            deltas.append(b - a)
        if not deltas:
            return _check(test, "inconclusive", "Keine freigegebenen Vergleichssitzungen.")
        reference = math.fsum(deltas) / len(deltas)
        primary = result["primary"]
        reported = _finite(primary["mean_daily_delta"])
        annualized = _finite(primary["annualized_delta"])
        match = (math.isclose(reference, reported, rel_tol=1e-10, abs_tol=1e-12)
                 and math.isclose(reference * 252, annualized, rel_tol=1e-10, abs_tol=1e-12)
                 and primary["observations"] == len(deltas))
        return _check(test, "pass" if match else "fail",
                      "Nettoeffekt und Sitzungswerte aus Kursen, Kosten und Exposition gegengerechnet." if match
                      else "Gepaarter Nettoendpunkt weicht von den Sitzungszeilen ab.",
                      observations=len(rows), reference=reference, reported=reported)
    except (KeyError, TypeError, ValueError, OverflowError, ZeroDivisionError):
        return _check(test, "invalid", "Ergebnisartefakt enthält keinen auswertbaren gepaarten Nettoendpunkt.")


def _scope(dataset, result, dataset_version):
    mode = dataset.get("data_mode")
    provenance = result.get("dataset")
    valid = (isinstance(provenance, dict) and provenance.get("dataset_version") == dataset_version
             and provenance.get("instrument_id") == dataset.get("instrument_id")
             and mode == result.get("mode") and result.get("study_id") == "CHR-001")
    return _check("data_scope", "pass" if valid else "fail",
                  "Datenstand und Modus des Reports stimmen mit dem registrierten Input überein." if valid
                  else "Instrument, Datenstand oder Forschungsmodus weichen von der Registrierung ab.")


def validate_study(dataset, parameters, result, *, dataset_version, costs):
    """Recalculate report claims from persisted artifacts without calling the research runner."""
    scope = _scope(dataset, result, dataset_version)
    seed = parameters.get("seed")
    design_match = (type(seed) is int and result.get("seed") == seed and result.get("protocol") == parameters
                    and (not result.get("rows") or result.get("cost_model") == costs))
    design_check = _check("registered_design", "pass" if design_match else "fail",
                          "Parameter, Seed und ausgewiesene Kosten stimmen mit dem Prüfplan überein."
                          if design_match else "Parameter, Seed oder Kosten weichen vom Prüfplan ab.", seed=seed)
    return [scope, design_check, _timing(dataset, result), _volatility(dataset, result, parameters),
            _returns(dataset, result, costs)]
