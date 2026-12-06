"""Reproducible, local event studies for Oracle."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from datetime import date, datetime
from math import ceil, e, isfinite, sqrt
from random import Random
from statistics import NormalDist, mean, stdev


CHECKS = (
    "point_in_time", "minimum_sample", "event_study", "placebo", "overlap_control",
    "backtest", "walk_forward", "double_cost", "benchmark", "random_timing",
    "multiple_testing", "deflated_sharpe",
)
PRIMARY_TESTS = ("event_study", "placebo", "random_timing")
_NORMAL = NormalDist()


class StudyInputError(ValueError):
    """A missing or invalid prerequisite for a study."""


def _day(value):
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise StudyInputError("Handelstage benötigen das Format YYYY-MM-DD.")
    return day


def _utc(value):
    time = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")
    if time.isoformat(timespec="microseconds") + "Z" != value:
        raise StudyInputError("Zeitpunkte benötigen UTC und sechs Nachkommastellen.")
    return time


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
        raise StudyInputError("Numerische Studiendaten müssen endlich sein.")
    return float(value)


@dataclass(frozen=True)
class Window:
    event_id: str
    cluster: str
    start: int
    end: int
    known_at: datetime


@dataclass(frozen=True)
class Study:
    sessions: list
    events: list
    target: list
    benchmark: list
    close_times: list
    oos_start: int
    side: int
    horizon: int
    cost: float
    minimum_effect: float
    alpha: float
    required: int
    plan: dict
    mode: str

    def spread(self, start, end):
        target_return = self.target[end] / self.target[start] - 1
        benchmark_return = self.benchmark[end] / self.benchmark[start] - 1
        return _number(self.side * (target_return - benchmark_return))


def _study(hypothesis, dataset, mode):
    prediction = hypothesis["prediction"]
    simulation = hypothesis["simulation"]
    validation = hypothesis["validation"]
    selection = hypothesis["event_selection"]

    if mode not in {"fixture", "development", "prospective"}:
        raise StudyInputError("Der Prüfmodus ist nicht vorgesehen.")
    if hypothesis.get("live_trading") is not False:
        raise StudyInputError("Der Auftrag muss als Forschungsversuch registriert sein.")
    if (simulation["entry_rule"] not in {"next_eligible_close", "next_session_close", "next_close"}
            or simulation["exit_rule"] not in {"horizon_close", "after_horizon", "horizon_sessions"}):
        raise StudyInputError("Der Validator unterstützt den nächsten sicheren Schlusskurs und den Ausstieg nach dem registrierten Horizont.")
    if prediction["metric"] not in {"benchmark_excess_return", "excess_return", "net_excess_return"}:
        raise StudyInputError("Die primäre Kennzahl muss der Renditeunterschied zum Vergleichsmarkt sein.")
    if selection["expectation_basis"] != "no_expectation":
        raise StudyInputError("Zeitgerechte Erwartungsdaten benötigen einen eigenen validierten Auswahlplan.")
    if prediction["direction"] not in {"positive", "negative"}:
        raise StudyInputError("Für die Simulation ist eine vorab festgelegte Richtung nötig.")

    units = {"bps": 10_000, "fraction": 1, "percent": 100}
    minimum_effect = _number(prediction["minimum_net_effect"]) / units[prediction["effect_unit"]]
    alpha = _number(validation["alpha"])
    power = _number(validation["target_power"])
    cost_bps = _number(dataset["cost_bps"])
    horizon = prediction["horizon_sessions"]
    required = validation["minimum_independent_events"]
    if (not 0 < minimum_effect or not 0 < alpha < 0.5 or not 0.5 < power < 1
            or not 0 <= cost_bps < 10_000
            or type(horizon) is not int or horizon < 1
            or type(required) is not int or required < 1):
        raise StudyInputError("Unzulässige Kombination aus Horizont, Effekt, Kosten, Mindeststichprobe oder Testniveau.")

    proposed = validation["development_window"]
    start, end = _day(proposed["start"]), _day(proposed["end_exclusive"])
    holdout = _day(validation["holdout_start"])
    if not start < end <= holdout:
        raise StudyInputError("Das registrierte Entwicklungsfenster reicht in den gesperrten Holdout.")
    registered_at = None
    if mode == "prospective":
        registered_at = _utc(hypothesis["registered_at"])
        start, end = _day(dataset["window"]["start"]), _day(dataset["window"]["end_exclusive"])
        if not (registered_at.date() < start < end):
            raise StudyInputError("Das prospektive Fenster muss nach der Registrierung beginnen.")

    # Read market values only after narrowing the allowable dates.
    calendar = [_day(session) for session in dataset["sessions"]]
    if calendar != sorted(set(calendar)):
        raise StudyInputError("Der Kalender benötigt eindeutige Handelstage in aufsteigender Reihenfolge.")
    sessions = [session for session in calendar if start <= session < end]
    if len(sessions) <= horizon:
        raise StudyInputError("Das genehmigte Studienfenster enthält zu wenige Handelstage.")
    positions = {session: index for index, session in enumerate(sessions)}
    if dataset["target"] == hypothesis["benchmark"]:
        raise StudyInputError("Ziel und Vergleichsreihe müssen verschiedene Reihen sein.")
    closes = dataset["closes"]
    target = [_number(closes[dataset["target"]][session.isoformat()]) for session in sessions]
    benchmark = [_number(closes[hypothesis["benchmark"]][session.isoformat()]) for session in sessions]
    if min(target + benchmark) <= 0:
        raise StudyInputError("Schlusskurse müssen positiv und vollständig sein.")

    as_of = None
    close_times = []
    if mode != "fixture":
        if dataset["calendar"] != simulation["calendar"]:
            raise StudyInputError("Der Kalender stimmt mit dem registrierten Kalender nicht überein.")
        as_of = _utc(dataset["as_of"])
        close_times = [_utc(dataset["session_close_at"][session.isoformat()]) for session in sessions]
        if close_times != sorted(set(close_times)) or close_times[-1] > as_of:
            raise StudyInputError("Die Schlusskurszeiten überschreiten den Datenstichtag oder sind ungeordnet.")

    plan = dataset.get("plan", {})
    if not isinstance(plan, dict):
        raise StudyInputError("Der Studienplan muss ein Objekt sein.")
    expected_sd = plan.get("expected_event_sd_bps")
    if expected_sd is not None:
        expected_sd = _number(expected_sd)
        if expected_sd <= 0:
            raise StudyInputError("Die vorab geschätzte Streuung muss positiv sein.")
        family_size = plan.get("family_size", len(PRIMARY_TESTS))
        if type(family_size) is not int or family_size < len(PRIMARY_TESTS):
            raise StudyInputError("Der Mehrfachtestsplan enthält zu wenige Vergleiche.")
        z_values = _NORMAL.inv_cdf(1 - alpha / family_size) + _NORMAL.inv_cdf(power)
        required = max(required, ceil((z_values * expected_sd / 10_000 / minimum_effect) ** 2))
    if mode == "development":
        oos_start = bisect_left(sessions, _day(dataset["out_of_sample_start"]))
    elif mode == "fixture":
        split = dataset.get("out_of_sample_start")
        oos_start = bisect_left(sessions, _day(split)) if split else len(sessions) // 3
    else:
        oos_start = 0
    if not 0 <= oos_start < len(sessions) - horizon or (mode != "prospective" and oos_start == 0):
        raise StudyInputError("Der außerstichprobliche Abschnitt liegt außerhalb des auswertbaren Fensters.")

    windows = []
    for event in dataset["events"]:
        if mode != "fixture" and not event.get("event_type"):
            raise StudyInputError("Alle Ereignisse benötigen einen nachvollziehbaren Typ.")
        if event.get("event_type", selection["event_type"] if mode == "fixture" else None) != selection["event_type"]:
            continue
        entry = _day(event["entry_session"])
        if not start <= entry < end:
            continue
        event_id = event["event_id"]
        if not isinstance(event_id, str) or not event_id:
            raise StudyInputError("Die Ereignis-ID fehlt.")
        known_at = _utc(event["available_at"])
        cluster = event.get("cluster_id", event_id if mode == "fixture" else None)
        if mode != "fixture" and (event.get("status") != "verified" or not cluster):
            raise StudyInputError("Historische und prospektive Ereignisse benötigen geprüfte Herkunft und eine Cluster-ID.")
        if mode == "prospective":
            local_times = [_utc(event[field]) for field in (
                "first_seen_at", "processed_at", "recorded_at", "evidence_available_at",
            )]
            if known_at < registered_at or local_times[0] < registered_at:
                raise StudyInputError("Für prospektive Versuche sind neu erfasste Ereignisse nach Registrierung nötig.")
            known_at = max(known_at, *local_times)
        first = bisect_right(calendar, known_at.date())
        if first >= len(calendar) or calendar[first] != entry or entry not in positions:
            raise StudyInputError(f"Der Einstieg für {event_id} entspricht nicht der ersten Sitzung nach dem Wissensstand.")
        index = positions[entry]
        if as_of is not None and not known_at < close_times[index] <= as_of:
            raise StudyInputError(f"Die Ausführungszeit für {event_id} verletzt den Zeitfilter.")
        windows.append(Window(event_id, cluster, index, index + horizon, known_at))

    return Study(
        sessions, windows, target, benchmark, close_times, oos_start,
        1 if prediction["direction"] == "positive" else -1, horizon, cost_bps / 10_000,
        minimum_effect, alpha, required, plan, mode,
    )


def _deduplicate(study):
    selected = []
    clusters = set()
    event_ids = set()
    excluded = {"outside_window": 0, "crosses_out_of_sample_boundary": 0, "overlap": 0, "duplicate": 0}
    occupied_until = -1
    for window in sorted(study.events, key=lambda row: (row.start, row.known_at, row.event_id)):
        if window.event_id in event_ids or window.cluster in clusters:
            excluded["duplicate"] += 1
            continue
        event_ids.add(window.event_id)
        clusters.add(window.cluster)
        if window.end >= len(study.sessions):
            excluded["outside_window"] += 1
            continue
        if window.start < study.oos_start <= window.end:
            excluded["crosses_out_of_sample_boundary"] += 1
            continue
        if window.start <= occupied_until:
            excluded["overlap"] += 1
            continue
        selected.append(window)
        occupied_until = window.end
    return selected, excluded


def _sign_test(values, rng, draws):
    """One-sided paired randomization under joint sign symmetry."""
    observed = sum(values)
    if observed <= 0:
        return 1.0
    greater = sum(
        sum(value if rng.getrandbits(1) else -value for value in values) >= observed - 1e-14
        for _ in range(draws)
    )
    return (greater + 1) / (draws + 1)


def _interval(values, rng, draws, alpha):
    resampled = sorted(mean(rng.choices(values, k=len(values))) for _ in range(draws))
    tail = int(alpha / 2 * draws)
    return [resampled[tail], resampled[-tail - 1]]


def _placebos(study, events, occupied):
    pairs = []
    placebo_occupied = set()
    for event in events:
        # A previous window must end before both the conservative knowledge day and the entry.
        end = event.start - 1
        if study.close_times:
            end = min(end, bisect_left(study.close_times, event.known_at) - 1)
        else:
            end = min(end, bisect_left(study.sessions, event.known_at.date()) - 1)
        start = end - study.horizon
        controls = set(range(start, end + 1))
        if start < study.oos_start or controls & (occupied | placebo_occupied):
            continue
        placebo_occupied.update(controls)
        observed = study.spread(event.start, event.end)
        pairs.append(observed - study.spread(start, end))
    return pairs


def _timing_p(study, events, occupied, observed, rng, draws):
    pool = [
        start for start in range(study.oos_start, len(study.sessions) - study.horizon)
        if not occupied.intersection(range(start, start + study.horizon + 1))
    ]
    if len(pool) < len(events):
        return None
    baseline = {start: study.spread(start, start + study.horizon) - study.cost for start in pool}
    count = 0
    for _ in range(draws):
        rng.shuffle(pool)
        draw = []
        used = set()
        for start in pool:
            interval = range(start, start + study.horizon + 1)
            if used.intersection(interval):
                continue
            used.update(interval)
            draw.append(baseline[start])
            if len(draw) == len(events):
                break
        if len(draw) != len(events):
            return None
        count += mean(draw) >= observed - 1e-14
    return (count + 1) / (draws + 1)


def _holm(values):
    adjusted = {}
    highest = 0.0
    for index, (key, p_value) in enumerate(sorted(values.items(), key=lambda row: row[1])):
        highest = max(highest, min(1.0, p_value * (len(values) - index)))
        adjusted[key] = highest
    return adjusted


def _sharpe_statistics(study, events):
    # Unit long/short target exposure, flat between positions, round-trip cost
    # applied in the first holding period. No execution orders are generated.
    returns = [0.0] * (len(study.sessions) - study.oos_start - 1)
    for event in events:
        entry = study.target[event.start]
        for position in range(event.start + 1, event.end + 1):
            daily = _number(study.side * (study.target[position] - study.target[position - 1]) / entry)
            returns[position - study.oos_start - 1] = daily - (study.cost if position == event.start + 1 else 0)
    if len(returns) < 20:
        return None
    sample_deviation = stdev(returns)
    if sample_deviation == 0:
        return None
    average = mean(returns)
    sigma = sample_deviation * sqrt((len(returns) - 1) / len(returns))
    scaled = [(value - average) / sigma for value in returns]
    sharpe = average / sample_deviation
    return sharpe, mean(value ** 3 for value in scaled), mean(value ** 4 for value in scaled), len(returns)


def _deflated_sharpe(stats, plan):
    # Bailey and López de Prado, The Deflated Sharpe Ratio, equation (1).
    # https://www.davidhbailey.com/dhbpapers/deflated-sharpe.pdf
    if stats is None or plan.get("complete_trial_ledger") is not True:
        return None
    sharpes = [_number(value) for value in plan.get("trial_sharpes", [])]
    effective = plan.get("effective_trials")
    if type(effective) is not int or not 1 <= effective <= len(sharpes):
        raise StudyInputError("Das Versuchsregister muss die Zahl unabhängiger Versuche und alle Sharpe-Werte belegen.")
    reference = 0.0
    if effective > 1:
        scale = stdev(sharpes)
        gamma = 0.5772156649015329
        reference = scale * (
            (1 - gamma) * _NORMAL.inv_cdf(1 - 1 / effective)
            + gamma * _NORMAL.inv_cdf(1 - 1 / (effective * e))
        )
    sharpe, skew, kurtosis, count = stats
    variance = 1 - skew * sharpe + (kurtosis - 1) * sharpe ** 2 / 4
    if variance <= 0:
        return None
    return _NORMAL.cdf((sharpe - reference) * sqrt((count - 1) / variance))


def _passes(condition):
    return "passed" if condition else "failed"


def _result(checks, outcome, reasons, metrics):
    return {"outcome": outcome, "checks": checks, "reasons": reasons, "metrics": metrics}


def validate(hypothesis: dict, dataset: dict, *, seed: int = 0, mode: str = "fixture") -> dict:
    """Evaluate a predefined close-to-close study from dated market observations."""
    checks = dict.fromkeys(CHECKS, "not_run")
    metrics = {}
    try:
        study = _study(hypothesis, dataset, mode)
        draws = study.plan.get("resamples", 999)
        if type(draws) is not int or not 199 <= draws <= 9_999:
            raise StudyInputError("Die Zahl der Ziehungen muss zwischen 199 und 9.999 liegen.")
        checks["point_in_time"] = "passed"
        selected, excluded = _deduplicate(study)
        checks["overlap_control"] = "passed"
        events = [event for event in selected if event.start >= study.oos_start]
        metrics.update(
            sample=len(events), required_sample=max(3, study.required), excluded=excluded,
            out_of_sample_start=study.sessions[study.oos_start].isoformat(),
            round_trip_cost_bps=study.cost * 10_000,
            selection="Direktionaler Schlusskursabstand zum Benchmark, früheste unabhängige Ereignisse.",
        )
        if len(events) < metrics["required_sample"]:
            checks["minimum_sample"] = "failed"
            return _result(checks, "inconclusive", ["Zu wenige unabhängige Ereignisse im Prüfzeitraum."], metrics)
        if mode == "fixture" or study.plan.get("expected_event_sd_bps") is not None:
            checks["minimum_sample"] = "passed"

        rng = Random(seed)
        net = [study.spread(event.start, event.end) - study.cost for event in events]
        observed = mean(net)
        net_ci = _interval(net, rng, draws, study.alpha)
        stats = _sharpe_statistics(study, events)
        checks["backtest"] = "passed"
        metrics.update(
            net_effect_bps=observed * 10_000, confidence_interval_bps=[value * 10_000 for value in net_ci],
            minimum_net_effect_bps=study.minimum_effect * 10_000, double_cost_net_effect_bps=(observed - study.cost) * 10_000,
            target_daily_sharpe=stats[0] if stats else None, seed=seed, resamples=draws,
            evaluated_event_ids=[event.event_id for event in events],
        )
        checks["benchmark"] = _passes(observed >= study.minimum_effect)
        checks["double_cost"] = _passes(observed - study.cost >= study.minimum_effect)

        fold_size = (len(study.sessions) - study.oos_start) // 3
        fold_dates = [study.oos_start + fold * fold_size for fold in range(3)] + [len(study.sessions)]
        folds = [[value for event, value in zip(events, net) if lower <= event.start and event.end < upper]
                 for lower, upper in zip(fold_dates, fold_dates[1:])]
        metrics["walk_forward_folds"] = [
            {"start": study.sessions[start].isoformat(), "sample": len(group),
             "net_effect_bps": mean(group) * 10_000 if group else None}
            for start, group in zip(fold_dates, folds)
        ]
        if all(len(group) >= 2 for group in folds):
            checks["walk_forward"] = _passes(all(mean(group) >= study.minimum_effect for group in folds))

        occupied = {index for event in study.events for index in range(event.start, min(event.end + 1, len(study.sessions)))}
        p_values = {"event_study": _sign_test(net, rng, draws)}
        placebo = _placebos(study, events, occupied)
        metrics["placebo_sample"] = len(placebo)
        if len(placebo) >= max(3, study.required):
            p_values["placebo"] = _sign_test(placebo, rng, draws)
        timing = _timing_p(study, events, occupied, observed, rng, draws)
        if timing is not None:
            p_values["random_timing"] = timing
        metrics["p_values"] = p_values
        for key, value in p_values.items():
            checks[key] = _passes(value <= study.alpha)

        prior_values = study.plan.get("family_p_values", [])
        family_size = study.plan.get("family_size", len(PRIMARY_TESTS) if mode == "fixture" else None)
        if (len(p_values) == len(PRIMARY_TESTS) and family_size == len(PRIMARY_TESTS) + len(prior_values)
                and (mode == "fixture" or study.plan.get("complete_trial_ledger") is True)):
            other_p = {f"other_{index}": _number(value) for index, value in enumerate(prior_values)}
            if any(not 0 <= value <= 1 for value in other_p.values()):
                raise StudyInputError("Das Versuchsregister enthält ungültige Wahrscheinlichkeiten.")
            adjusted = _holm(p_values | other_p)
            metrics["adjusted_p_values"] = {key: adjusted[key] for key in PRIMARY_TESTS}
            checks["multiple_testing"] = _passes(all(adjusted[key] <= study.alpha for key in PRIMARY_TESTS))

        dsr = _deflated_sharpe(stats, study.plan)
        metrics["deflated_sharpe_probability"] = dsr
        if dsr is not None:
            checks["deflated_sharpe"] = _passes(dsr >= 1 - study.alpha)
    except (KeyError, TypeError, ValueError, OverflowError) as error:
        if checks["point_in_time"] == "not_run":
            checks["point_in_time"] = "failed"
        return _result(checks, "blocked", [f"Studiendaten oder Vorregistrierung sind unvollständig: {error}"], metrics)

    if all(status == "passed" for status in checks.values()):
        return _result(checks, "supported", ["Alle festgelegten Prüfungen sind für diesen Lauf bestanden."], metrics)
    failed = [key for key, status in checks.items() if status == "failed"]
    if failed:
        return _result(checks, "not_supported", ["Nicht bestanden: " + ", ".join(failed)], metrics)
    missing = [key for key, status in checks.items() if status == "not_run"]
    return _result(checks, "inconclusive", ["Voraussetzungen für weitere Prüfungen fehlen: " + ", ".join(missing)], metrics)


def compare_information_models(rows: list, *, baseline: str, variants: list[str], seed: int = 0,
                               alpha: float = 0.05, block_size: int = 5, draws: int = 999) -> dict:
    """Compare timestamped forecasts on identical chronological cases.

    Each row contains an outcome, its first availability, and model forecasts
    made together. The paired moving-block bootstrap preserves nearby errors.
    """
    if (not variants or len(set(variants)) != len(variants) or baseline in variants
            or type(block_size) is not int or block_size < 1 or len(rows) < 3 * block_size
            or type(draws) is not int or not 199 <= draws <= 9_999 or not 0 < alpha < 0.5):
        raise StudyInputError("Für den Modellvergleich fehlen genügend Fälle oder Vergleichsparameter.")
    improvements = {variant: [] for variant in variants}
    prior = None
    for row in rows:
        outcome = _number(row["outcome"])
        known = _utc(row["outcome_available_at"])
        predictions = row["forecasts"]
        prediction_time = _utc(predictions[baseline]["predicted_at"])
        if (prior is not None and prediction_time <= prior) or prediction_time >= known:
            raise StudyInputError("Prognosen benötigen eindeutige Zeitpunkte vor Bekanntwerden der Zielgröße.")
        prior = prediction_time
        errors = {}
        for model in [baseline, *variants]:
            forecast = predictions[model]
            if (_utc(forecast["predicted_at"]) != prediction_time
                    or not _utc(forecast["training_outcomes_available_through"]) < prediction_time
                    or not _utc(forecast["features_available_through"]) <= prediction_time):
                raise StudyInputError(f"Unzulässiger Informationsstand für Modell {model}.")
            errors[model] = (outcome - _number(forecast["prediction"])) ** 2
        for variant in variants:
            improvements[variant].append(errors[baseline] - errors[variant])

    rng = Random(seed)
    statistics = {}
    for variant, values in improvements.items():
        length = len(values)
        result = []
        for _ in range(draws):
            starts = rng.choices(range(length - block_size + 1), k=ceil(length / block_size))
            samples = [value for start in starts for value in values[start:start + block_size]]
            result.append(mean(samples[:length]))
        result.sort()
        tail = int(alpha / (2 * len(variants)) * draws)
        interval = [result[tail], result[-tail - 1]]
        statistics[variant] = {"mse_improvement": mean(values), "confidence_interval": interval,
                               "positive_improvement": interval[0] > 0}
    return {"baseline": baseline, "sample": len(rows), "block_size": block_size, "variants": statistics}
