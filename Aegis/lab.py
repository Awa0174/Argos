"""Deterministische Falsifikations- und Kalibrierungsfälle für Aegis."""

import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from scipy.signal import lfilter

from . import lifecycle, validation
from .data import code_version, engine_version
from .protocol import canonical, digest, seed_for
from .registry import Registry, identity
from .statistics import holm, net_effect


def calibration(seed, replications, n, alpha, effect, lags, variants=5):
    rng = np.random.default_rng(seed)
    reports = []
    for phi, volatility in ((0.0, False), (0.5, False), (0.3, True)):
        false_positives, detected = 0, 0
        for _ in range(replications):
            noise = rng.normal(0, 0.01, (n + 100, variants + 1))
            innovations = 0.65 * noise[:, :1] + np.sqrt(1 - 0.65**2) * noise[:, 1:]
            if volatility:
                vol = np.exp(lfilter([1], [1, -0.85], rng.normal(0, 0.16, n + 100)))
                innovations *= vol[:, None]
            returns = lfilter([1], [1, -phi], innovations, axis=0)[100:]
            probabilities = {i: net_effect(series, 0, lags, alpha)["p"] for i, series in enumerate(returns.T)}
            false_positives += any(p < alpha for p in holm(probabilities).values())
            probabilities[0] = net_effect(returns[:, 0] + effect, 0, lags, alpha)["p"]
            detected += holm(probabilities)[0] < alpha

        def summarize(events):
            ci = stats.binomtest(events, replications).proportion_ci(method="wilson")
            return {"events": events, "replications": replications, "rate": events / replications,
                    "wilson_95": [float(ci.low), float(ci.high)]}

        reports.append({"phi": phi, "volatility_clusters": volatility,
                        "familywise_false_positive": summarize(false_positives), "power": summarize(detected),
                        "false_negative": summarize(replications - detected)})
    return {"contract_version": 1, "scope": "fixture", "seed": seed, "sessions": n, "alpha": alpha,
            "engine_sha256": engine_version(),
            "injected_daily_effect": effect, "hac_lags": lags, "variants": variants, "scenarios": reports}


def _fixtures(folder, seed, *, null=False):
    dev, protected = folder / "development", folder / "restricted"
    dev.mkdir(parents=True, exist_ok=True)
    protected.mkdir(parents=True, exist_ok=True)
    sessions = pd.bdate_range("2016-01-04", periods=1700)
    iso = sessions.strftime("%Y-%m-%d").tolist()
    calendar = folder / "sessions.csv"
    calendar.write_bytes(("session\n" + "\n".join(iso) + "\n").encode())
    rng = np.random.default_rng(seed)
    drift = np.empty(len(sessions))
    start, sign = 0, 1
    while start < len(drift):
        end = start + int(rng.integers(15, 42))
        drift[start:end] = sign * 0.008
        sign *= -1
        start = end
    change = (0 if null else drift) + rng.normal(0, 0.0028, len(sessions))
    close = 100 * np.exp(np.cumsum(change))
    open_ = close * np.exp(-0.74 * change)
    frame = pd.DataFrame({"session": iso, "symbol": "SPY", "Open": open_, "High": np.maximum(open_, close) * 1.002,
                          "Low": np.minimum(open_, close) * 0.998, "Close": close,
                          "available_at": [f"{day}T16:01:00+00:00" for day in iso]})
    data_hashes = {}
    for name, folder_, rows in (("development", dev, frame.iloc[:1120]), ("holdout", protected, frame.iloc[1120:1490])):
        data = rows.to_csv(index=False, lineterminator="\n").encode("utf-8")
        sha = digest(data)
        (folder_ / (sha + ".csv")).write_bytes(data)
        data_hashes[name + "_sha256"] = sha
    protocol = {
        "schema_version": 1, "id": "synthetic-trend", "version": 1, "purpose": "confirmatory", "scope": "fixture",
        "hypothesis": {"id": "synthetic-trend-effect", "family": "synthetic-sma", "trial_history": "complete",
                       "claim": "SMA erkennt den künstlich eingebauten persistenten Richtungswechsel",
                       "reject_if": "Der registrierte Nettoeffekt oder ein Pflichtnachweis fehlt"},
        "strategy": {"id": "fixture-sma", "method": "sma", "symbols": ["SPY"], "argos_rule": "SMA 200 (SPY)",
                     "code_sha256": code_version("sma"), "parameters": [{"sma": 5}, {"sma": 6}, {"sma": 7}]},
        "market": {"exchange": "SYNTH", "currency": "USD", "timezone": "UTC", "open": "09:30", "close": "16:00"},
        "windows": {"development": [iso[0], iso[1120]], "holdout": [iso[1120], iso[1490]]},
        "data": {**data_hashes, "calendar_sha256": digest(calendar.read_bytes()), "provenance": "Aegis-Fixture v1",
                 "price_basis": "synthetic-ohlc", "universe": "fixed-fixture", "corporate_actions": "none-by-design"},
        "costs": {"gebuehr_prozent": 0.0001, "gebuehr_fix": 0.5, "spread": 0.0003, "slippage": 0.0002,
                  "finanzierung_pa": 0.06, "leihgebuehr_pa": 0.01, "konto": 10000, "swap_pa": 0},
        "temporal": {"training_sessions": 252, "test_sessions": 200, "anchored": False, "min_folds": 3,
                     "training_sharpe": 0.25, "transfer": 0.5},
        "statistics": {"alpha": 0.05, "family_alpha": 0.05, "min_effect": 0.0016, "hac_lags": 12, "min_effective": 50,
                       "power": 0.8, "legacy_dsr_floor": 0, "calibration_id": None},
        "robustness": {"placebo_draws": 150, "min_placebos": 70, "min_parameter_fraction": 0.67,
                       "max_drawdown": 0.35, "bootstrap_draws": 150, "block": 20, "min_holdout": 252},
        "prospective": {"min_sessions": 80, "monitor_window": 20, "max_excess_drawdown": 0.08,
                        "approval_days": 15, "max_order_volume": 0.1, "max_open_symbols": 1,
                        "broker_symbols": ["US500"]}, "seed": seed,
    }
    if null:
        protocol["id"] = "synthetic-null"
        protocol["hypothesis"]["claim"] = "Nullkontrolle ohne eingebauten Marktvorteil"
    (folder / "protocol.json").write_bytes(canonical(protocol) + b"\n")
    return protocol, dev, protected, calendar, iso


def demo(folder, seed=71, *, null=False):
    folder = Path(folder)
    protocol, development_dir, protected, calendar, dates = _fixtures(folder, seed, null=null)
    registry = Registry(folder / "fixture.sqlite3")
    registry.initialize()
    lifecycle.configure(registry, development_dir, protected, calendar, identity(), identity())
    ref = registry.register(protocol)["protocol"]
    request = "synthetic-chain"
    historical = validation.run(registry, request, ref, development_dir, calendar)
    result = {"scope": "fixture", "development": historical}
    if null or historical["decision"] != "DEVELOPMENT_PASS":
        return result
    if not registry.get("holdout", request):
        lifecycle.authorize_holdout(registry, request)
        lifecycle.holdout(registry, request, request)
    result["holdout"] = registry.require("holdout", request)["body"]
    if result["holdout"]["decision"] != "HISTORICAL_PASS":
        return result

    def clock(day, time):
        moment = dt.datetime.fromisoformat(f"{day}T{time}+00:00")
        return lambda: moment

    enrollment = lifecycle.enroll(registry, request, clock=clock(dates[1492], "13:00"))
    begin = dates.index(enrollment["first"])
    end = dates.index(enrollment["evaluation_end"])
    rng = np.random.default_rng(seed_for(seed, "new-observations"))
    for i, day in enumerate(dates[begin:end + 1], start=begin):
        signal_day = dates[i - 1]
        lifecycle.capture(registry, request, signal_day, day, 1, digest(signal_day.encode()), clock=clock(signal_day, "16:10"))
        net, benchmark = rng.normal([0.0065, 0.0002], [0.005, 0.002])
        lifecycle.settle(registry, request, day, float(net), float(benchmark), digest(day.encode()), clock=clock(day, "16:10"))
    result["prospective"] = lifecycle.prospective(registry, request)
    result["monitoring"] = lifecycle.monitor(registry, request)
    result["order_scope"] = "SIMULATION_ONLY"
    return result
