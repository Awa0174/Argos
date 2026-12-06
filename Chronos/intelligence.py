"""Vintage-aware macro context and synchronized daily market measurements."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import math

import numpy as np

from .core import bar_asof


def _utc(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("A timezone-aware timestamp is required.")
    return value.astimezone(timezone.utc)


@dataclass(frozen=True)
class Vintage:
    series: str
    period: date
    value: float | None
    unit: str
    vintage_id: str
    vintage_date: date
    available_at: datetime
    recorded_at: datetime


def oracle_reader(db, units):
    """Adapt Oracle's authorized read path without collecting duplicate source data."""
    from Oracle.ingestion import vintage_value

    def read(series, period, cutoff, archive_cutoff):
        if series not in units:
            raise ValueError(f"No unit registered for Oracle series {series}.")
        row = vintage_value(db, series, period, cutoff, archive_cutoff)
        if row is None:
            return None
        return Vintage(series, period, _number(row["provider_value"]), units[series],
                       str(row["vintage_id"]), row["vintage_date"], _oracle_time(row["available_at"]),
                       _oracle_time(row["recorded_at"]))

    return read


def _number(value):
    return None if value is None else float(value)


def _oracle_time(value):
    # Oracle stores UTC in its DATETIME columns and returns naive values from MySQL.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else _utc(value)


def fixture_vintage_reader(rows):
    """Provide dual-cutoff observations for an offline oracle contract fixture."""
    grouped = {}
    for row in rows:
        _utc(row.available_at)
        _utc(row.recorded_at)
        grouped.setdefault((row.series, row.period), []).append(row)

    def read(series, period, cutoff, archive_cutoff):
        allowed = [row for row in grouped.get((series, period), [])
                   if row.available_at <= cutoff and row.recorded_at <= archive_cutoff]
        if not allowed:
            return None
        selected = max(allowed, key=lambda row: (row.vintage_date, row.recorded_at, row.vintage_id))
        if any(row.vintage_date == selected.vintage_date and (row.value, row.unit) !=
               (selected.value, selected.unit) for row in allowed):
            raise ValueError("Conflicting values for one eligible vintage date.")
        return selected

    return read


@dataclass(frozen=True)
class MacroRule:
    dimension: str
    series: str
    current_period: date
    previous_period: date
    unit: str
    max_age_days: int
    neutral_band: float = 0.0
    change: str = "difference"

    def __post_init__(self):
        if self.previous_period >= self.current_period or self.max_age_days < 1:
            raise ValueError("Macro rules require ordered periods and a positive age limit.")
        if not math.isfinite(self.neutral_band) or self.neutral_band < 0:
            raise ValueError("Macro neutral band must be finite and nonnegative.")
        if self.change not in {"difference", "relative"}:
            raise ValueError("Macro change must be difference or relative.")


def macro_state(reader, rules, cutoff, archive_cutoff, *, mode):
    """Classify economic directions using released values and a pinned archive view."""
    cutoff, archive_cutoff = _utc(cutoff), _utc(archive_cutoff)
    if mode == "prospective_replay":
        archive_cutoff = min(cutoff, archive_cutoff)
    elif mode != "historical_reconstruction":
        raise ValueError("Unknown observation mode.")
    output = {}
    for rule in rules:
        if rule.dimension in output:
            raise ValueError("Each macro dimension requires one rule.")
        if rule.current_period > cutoff.date():
            raise ValueError("Reference periods must not follow the decision date.")
        current = reader(rule.series, rule.current_period, cutoff, archive_cutoff)
        previous = reader(rule.series, rule.previous_period, cutoff, archive_cutoff)
        result = {"state": "UNKNOWN", "series": rule.series,
                  "period": rule.current_period.isoformat(), "unit": rule.unit,
                  "change_method": rule.change, "neutral_band": rule.neutral_band}
        output[rule.dimension] = result
        if current is None or previous is None:
            result["reason"] = "MISSING_VINTAGE"
            continue
        for vintage, period in ((current, rule.current_period), (previous, rule.previous_period)):
            if (vintage.series != rule.series or vintage.period != period
                    or _utc(vintage.available_at) > cutoff or _utc(vintage.recorded_at) > archive_cutoff):
                raise ValueError("Vintage response conflicts with the requested series, period or cutoffs.")
        result["source_vintages"] = [
            {"id": vintage.vintage_id, "vintage_date": vintage.vintage_date.isoformat(),
             "available_at": _utc(vintage.available_at).isoformat(),
             "recorded_at": _utc(vintage.recorded_at).isoformat()}
            for vintage in (current, previous)
        ]
        if cutoff.date() - current.period > timedelta(days=rule.max_age_days):
            result["reason"] = "STALE"
        elif any(vintage.unit != rule.unit or vintage.value is None or not math.isfinite(vintage.value)
                 for vintage in (current, previous)):
            result["reason"] = "INVALID_VALUE_OR_UNIT"
        elif rule.change == "relative" and previous.value <= 0:
            result["reason"] = "INVALID_RELATIVE_BASE"
        else:
            change = current.value - previous.value
            if rule.change == "relative":
                change /= previous.value
            if not math.isfinite(change):
                result["reason"] = "INVALID_CHANGE"
                continue
            state = "RISING" if change > rule.neutral_band else "FALLING" if change < -rule.neutral_band else "FLAT"
            result.update(state=state, change=change, reason="OBSERVED_CHANGE")
    return {"information_cutoff": cutoff.isoformat(), "archive_cutoff": archive_cutoff.isoformat(),
            "mode": mode, "dimensions": output}


def _eligible_sessions(dataset, cutoff):
    return {session.session_id: session for session in dataset.sessions if _utc(session.closes_at) <= cutoff}


def _close_prices(dataset, session_ids, cutoff):
    selected = [bar_asof(dataset, session, cutoff) for session in session_ids]
    if any(bar is None or bar.close is None for bar in selected):
        return None
    prices = np.asarray([bar.close for bar in selected], dtype=float)
    if not np.isfinite(prices).all() or (prices <= 0).any():
        return None
    return prices


def cross_asset_state(datasets, cutoff, *, window=20, periods_per_year=252):
    """Use only the last common eligible calendar sessions across the supplied instruments."""
    cutoff = _utc(cutoff)
    datasets = tuple(datasets)
    instruments = tuple(dataset.instrument_id for dataset in datasets)
    if len(instruments) < 2 or len(set(instruments)) != len(instruments) or window < 3 or periods_per_year < 1:
        raise ValueError("Use unique instruments, a minimum three-return window and a positive convention.")
    calendars = [_eligible_sessions(dataset, cutoff) for dataset in datasets]
    shared = set.intersection(*(set(calendar) for calendar in calendars))
    sessions = sorted(shared, key=lambda s: max(calendar[s].closes_at for calendar in calendars))[-window - 1:]
    output = {"information_cutoff": cutoff.isoformat(), "instruments": instruments, "sessions": sessions,
              "state": "UNKNOWN", "data_modes": {item.instrument_id: item.data_mode for item in datasets}}
    if len(sessions) != window + 1:
        return dict(output, reason="INSUFFICIENT_SHARED_SESSIONS")
    prices = [_close_prices(dataset, sessions, cutoff) for dataset in datasets]
    if any(values is None for values in prices):
        return dict(output, reason="MISSING_ELIGIBLE_PRICE")
    returns = np.diff(np.log(np.stack(prices)), axis=1)
    deviations = returns.std(axis=1, ddof=1)
    if (deviations <= np.finfo(float).eps).any():
        return dict(output, reason="CONSTANT_RETURN_SERIES")
    correlation = np.clip(np.corrcoef(returns), -1, 1)
    pair_values = correlation[np.triu_indices(len(instruments), k=1)]
    return dict(output, state="KNOWN", reason="SHARED_ELIGIBLE_SESSIONS",
                correlations=correlation.tolist(), mean_correlation=float(pair_values.mean()),
                mean_absolute_correlation=float(np.abs(pair_values).mean()),
                annualized_volatility=(deviations * np.sqrt(periods_per_year)).tolist(),
                synchronized_direction_rate=float(np.mean(np.all(returns > 0, axis=0)
                                                           | np.all(returns < 0, axis=0))))


def horizon_context(dataset, cutoff, *, windows=(5, 20, 120), periods_per_year=252):
    """Represent several horizons independently using a single as-of market snapshot."""
    cutoff = _utc(cutoff)
    windows = tuple(windows)
    if not windows or any(window < 2 for window in windows) or len(set(windows)) != len(windows):
        raise ValueError("At least one distinct horizon of two sessions or more is required.")
    if periods_per_year < 1:
        raise ValueError("Annualization convention must be positive.")
    sessions = list(_eligible_sessions(dataset, cutoff))
    horizons = {}
    for window in windows:
        prices = _close_prices(dataset, sessions[-window - 1:], cutoff) if len(sessions) > window else None
        if prices is None:
            horizons[str(window)] = {"state": "UNKNOWN", "reason": "INSUFFICIENT_ELIGIBLE_WINDOW"}
            continue
        log_prices = np.log(prices)
        returns = np.diff(log_prices)
        momentum = float(log_prices[-1] - log_prices[0])
        direction = "UP" if momentum > 0 else "DOWN" if momentum < 0 else "SIDEWAYS"
        horizons[str(window)] = {"state": direction, "log_momentum": momentum,
                                 "annualized_volatility": float(returns.std(ddof=1) * np.sqrt(periods_per_year))}
    return {"instrument_id": dataset.instrument_id, "information_cutoff": cutoff.isoformat(), "horizons": horizons}
