"""Statistische Verfahren mit expliziter Zeitabhängigkeit und kontrollierten Nullmodellen."""

import itertools
import math

import numpy as np
import pandas as pd
from scipy import stats

import validierung as argos
from ereignisse.auswertung import holm


class Insufficient(ValueError):
    """Die Eingabe ist gültig und die Information für das gewählte Verfahren reicht nicht aus."""


def finite(values, minimum=4):
    array = np.asarray(values, dtype=float)
    if array.ndim != 1 or not np.isfinite(array).all():
        raise ValueError("Renditen müssen eine endliche, eindimensionale Reihe sein")
    if len(array) < minimum:
        raise Insufficient(f"Mindestens {minimum} Beobachtungen erforderlich")
    return array


def long_run_variance(centered, lags):
    n = len(centered)
    if not 0 <= lags < n:
        raise Insufficient("HAC-Verzögerung ist zu lang für die Stichprobe")
    variance = float(centered @ centered / n)
    return variance + 2 * sum((1 - lag / (lags + 1)) * float(centered[lag:] @ centered[:-lag] / n)
                              for lag in range(1, lags + 1))


def net_effect(returns, threshold, lags, alpha):
    r = finite(returns)
    mean = float(r.mean())
    centered = r - mean
    variance = long_run_variance(centered, lags)
    if variance <= 0 or r.std() <= 0:
        raise Insufficient("Keine messbare Streuung für die Effektinferenz")
    se = math.sqrt(variance / len(r))
    z = (mean - threshold) / se
    half = se * stats.norm.isf(alpha / 2)
    n_eff = min(len(r), len(r) * float(r.var()) / variance)
    power = float(stats.norm.cdf(threshold / se - stats.norm.isf(alpha)))
    return {"mean": mean, "se": se, "alpha": alpha, "null_ceiling": threshold, "p": float(stats.norm.sf(z)),
            "lower_one_sided": float(mean - se * stats.norm.isf(alpha)), "confidence_interval": [mean - half, mean + half],
            "observations": len(r), "effective_observations": n_eff, "hac_lags": lags,
            "power_at_effect_vs_zero": power, "long_run_variance": variance}


def sharpe_adjusted(returns, trials, floor, lags):
    """Klassische DSR, Argos-Hürde und zusätzlicher HAC-Test desselben Sharpe-Schwellenwerts."""
    r = finite(returns)
    trials = finite(trials, 1)
    annual = math.sqrt(argos.TAGE_PRO_JAHR)
    s = r.std(ddof=1)
    if s <= 0:
        raise Insufficient("Deflated Sharpe benötigt eine positive Renditestreuung")
    sr = r.mean() / s
    n = len(trials)
    gamma = 0.5772156649015329
    hurdle = 0.0 if n == 1 else float(trials.std(ddof=1) * ((1 - gamma) * stats.norm.isf(1 / n)
                                                             + gamma * stats.norm.isf(1 / (n * math.e))))
    skew = stats.skew(r, bias=False)
    kurtosis = stats.kurtosis(r, fisher=False, bias=False)
    variance = (1 - skew * sr + (kurtosis - 1) * sr**2 / 4) / (len(r) - 1)
    if variance <= 0 or not math.isfinite(variance):
        raise Insufficient("Deflated Sharpe ist für diese Stichprobenmomente nicht definiert")
    legacy_hurdle = argos.huerde_mit_hoechststand(trials.tolist(), mindest_huerde=floor)
    standardized = (r - r.mean()) / s
    influence = standardized - (sr / 2) * (standardized**2 - 1)
    variance_hac = long_run_variance(influence - influence.mean(), lags) / len(r)
    if variance_hac <= 0:
        raise Insufficient("Keine messbare Langzeitvarianz für den Sharpe")
    return {
        "observations": len(r), "trials": n, "sharpe_annual_252": float(sr * annual),
        "classical_hurdle": hurdle, "classical_dsr": float(stats.norm.cdf((sr - hurdle / annual) / math.sqrt(variance))),
        "legacy_hurdle": legacy_hurdle, "legacy_p": argos.deflated_sharpe(pd.Series(r), trials.tolist(),
                                                                           mindest_huerde=floor).p_wert,
        "dependence_adjusted_p": float(stats.norm.sf((sr - legacy_hurdle / annual) / math.sqrt(variance_hac))),
    }


def drawdown(values):
    r = finite(values, 1)
    if (r <= -1).any():
        raise ValueError("Ein Renditetag unterschreitet den vollständigen Kapitalverlust")
    equity = np.r_[1.0, np.cumprod(1 + r)]
    if not np.isfinite(equity).all() or (equity <= 0).any():
        raise ValueError("Equity ist numerisch nicht darstellbar")
    return equity / np.maximum.accumulate(equity) - 1


def tail_risk(values):
    r = finite(values, 1)
    dd = drawdown(r)
    underwater = [len(list(run)) for below, run in itertools.groupby(dd < 0) if below]
    tail = np.sort(r)[:max(1, math.ceil(len(r) * 0.05))]
    losses = -r[r < 0]
    return {"max_drawdown": float(dd.min()), "max_underwater_sessions": max(underwater, default=0),
            "unrecovered_sessions": next((i for i, d in enumerate(dd[::-1]) if d >= 0), 0),
            "var_95": -float(np.quantile(r, 0.05)), "expected_shortfall_95": -float(tail.mean()),
            "largest_loss_fraction": float(losses.max() / losses.sum()) if len(losses) else 0.0}


def bootstrap(values, draws, block, seed, *, stationary=False):
    data = np.asarray(values, dtype=float)
    if data.ndim not in (1, 2) or not np.isfinite(data).all():
        raise ValueError("Bootstrap benötigt eine endliche und ausgerichtete Stichprobe")
    n = len(data)
    if block < 1 or block > n or draws < 1:
        raise Insufficient("Blocklänge oder Anzahl der Ziehungen passen zur Stichprobe nicht")
    rng = np.random.default_rng(seed)
    for _ in range(draws):
        if stationary:
            starts = rng.integers(0, n, size=n)
            breaks = np.flatnonzero(rng.random(n - 1) < 1 / block) + 1
            offsets = np.arange(n) - np.maximum.accumulate(np.isin(np.arange(n), breaks) * np.arange(n))
            indexes = (starts[np.arange(n) - offsets] + offsets) % n
        else:
            indexes = argos._block_stichprobe(n, n, block, rng)
        yield data[indexes]
