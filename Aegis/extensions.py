"""Phase-7-Forschungsprofile mit getrenntem Geltungsbereich."""

import datetime as dt
import itertools

import numpy as np
import pandas as pd
from scipy import stats

from .protocol import date_window, integer, number, utc
from .statistics import Insufficient, bootstrap, net_effect, tail_risk


PROFILES = ("event", "intraday", "ml", "regimes", "portfolio", "pbo")


def _matrix(values):
    matrix = np.asarray(values, dtype=float)
    if matrix.ndim != 2 or not matrix.size or not np.isfinite(matrix).all() or (matrix <= -1).any():
        raise ValueError("Erwartet wird eine synchronisierte Matrix endlicher Renditen größer als −100 %")
    return matrix


def probability_of_overfitting(returns, blocks):
    matrix = _matrix(returns)
    integer(blocks, 4, 12)
    if blocks % 2 or len(matrix) < blocks * 4 or len(matrix) % blocks or matrix.shape[1] < 2:
        raise Insufficient("PBO braucht gerade, gleich große Zeitblöcke und mindestens zwei Varianten")
    parts = np.split(matrix, blocks)

    def score(data):
        std = data.std(axis=0, ddof=1)
        return np.divide(data.mean(axis=0), std, out=np.zeros_like(std), where=std > 0)

    ranks = []
    block_ids = set(range(blocks))
    for training in itertools.combinations(range(blocks), blocks // 2):
        testing = sorted(block_ids - set(training))
        fitted = score(np.concatenate([parts[i] for i in training]))
        selected = int(np.argmax(fitted))
        out_of_sample = score(np.concatenate([parts[i] for i in testing]))
        rank = stats.rankdata(out_of_sample, method="average")[selected] / (matrix.shape[1] + 1)
        ranks.append(rank)
    return {"blocks": blocks, "splits": len(ranks), "variants": matrix.shape[1],
            "pbo": float(np.mean(np.asarray(ranks) <= 0.5)), "median_selected_oos_rank": float(np.median(ranks))}


def regimes(data):
    """Regime der Sitzung aus Daten bis zum vorherigen Schluss, inklusive Schwellenhistorie."""
    values = _matrix(np.column_stack([data["market_returns"], data["strategy_returns"]]))
    lookback = integer(data["lookback"], 10, 500)
    if len(values) < lookback * 3:
        raise Insufficient("Zu wenig Historie für Regime und kausale Volatilitätsschwellen")
    series = pd.Series(values[:, 0])
    trend = series.rolling(lookback).sum().shift()
    volatility = series.rolling(lookback).std().shift()
    high = volatility.expanding(min_periods=lookback).quantile(0.75).shift()
    low = volatility.expanding(min_periods=lookback).quantile(0.25).shift()
    band = number(data["trend_band"], 0, 1)
    regimes_ = pd.Series(np.select([trend > band, trend < -band], ["bull", "bear"], default="sideways"))
    output = {}
    for name, mask in (("bull", regimes_ == "bull"), ("bear", regimes_ == "bear"),
                       ("sideways", regimes_ == "sideways"), ("high_volatility", volatility >= high),
                       ("low_volatility", volatility <= low)):
        segment = values[(mask & high.notna()).to_numpy()]
        output[name] = {"sessions": len(segment), "mean_net": float(segment[:, 1].mean()) if len(segment) else None,
                        "mean_market": float(segment[:, 0].mean()) if len(segment) else None}
    causal_labels = regimes_.where(trend.notna(), "warmup").tolist()
    return {"lookback": lookback, "groups": output, "causal_trend_labels": causal_labels}


def portfolio(data, seed):
    matrix = _matrix(data["returns"])
    weights = np.asarray(data["weights"], dtype=float)
    if weights.shape != (matrix.shape[1],) or not np.isfinite(weights).all() or np.abs(weights).sum() > 5:
        raise ValueError("Gewichte müssen zur Marktmatrix passen und ein Bruttoexposure bis 5× bilden")
    leverage = float(np.abs(weights).sum())
    margin = number(data["maintenance_margin"], 0, 1)
    mark = matrix @ weights
    financing = max(0.0, leverage - 1) * number(data["financing_annual"], 0, 1) / 252
    losses = mark - financing
    crisis = {}
    for name, transform in (("baseline", losses), ("double_volatility", 2 * mark - financing),
                            ("comonotonic_downside", -np.max(np.abs(matrix), axis=1) * leverage - financing),
                            ("liquidity_haircut", losses - 0.002 * leverage),
                            ("opening_gap", np.r_[-0.10 * leverage - financing, losses]),
                            ("loss_streak", np.r_[np.repeat(-0.02 * leverage - financing, 20), losses])):
        used = np.r_[1.0, np.cumprod(1 + np.maximum(transform, -1))]
        margin_calls = int((used[1:] <= used[:-1] * margin * leverage).sum())
        crisis[name] = {"bankruptcy": bool((transform <= -1).any()), "maintenance_breaches": margin_calls,
                        **(tail_risk(transform) if (transform > -1).all() else {"max_drawdown": -1.0})}
    if (losses <= -1).any():
        raise ValueError("Basisportfolio überschreitet den vollständigen Kapitalverlust")
    samples = [tail_risk(sample @ weights - financing)["max_drawdown"] for sample in bootstrap(
        matrix, integer(data["draws"], 50, 5000), integer(data["block"], 2, len(matrix)), seed, stationary=True)]
    output = {"leverage": leverage, "estimated_daily_financing": financing, "scenarios": crisis,
              "joint_stationary_bootstrap_drawdown_q05": float(np.quantile(samples, 0.05))}
    if "sessions" in data:
        sessions = pd.DatetimeIndex(data["sessions"])
        if len(sessions) != len(matrix) or not sessions.is_unique or not sessions.is_monotonic_increasing:
            raise ValueError("Historische Stressfenster brauchen ausgerichtete, sortierte, eindeutige Sitzungen")
        historical = {}
        for name, first, last in (("financial_crisis", "2008-09-01", "2009-04-01"),
                                  ("pandemic", "2020-02-01", "2020-05-01"),
                                  ("rate_shift", "2022-01-01", "2023-01-01")):
            selected = losses[(sessions >= first) & (sessions < last)]
            historical[name] = {"sessions": len(selected), "risk": tail_risk(selected) if len(selected) else None}
        output["historical_periods"] = historical
    return output


def machine_learning(data):
    from modelle.prognose import log_verlust_je_tag, logistisch

    records = data["rows"]
    X = np.asarray([row["features"] for row in records], dtype=float)
    y = np.asarray([row["label"] for row in records])
    if X.ndim != 2 or X.shape[1] < 2 or np.isinf(X).any() or not np.isin(y, [0, 1]).all():
        raise ValueError("ML erwartet numerische Merkmale und binäre Labels")
    decision = [utc(row["decision_at"]) for row in records]
    available = [utc(row["available_at"]) for row in records]
    labels = [utc(row["label_end"]) for row in records]
    if (any(a >= b for a, b in zip(decision, decision[1:]))
            or any(seen > t or label <= t for t, seen, label in zip(decision, available, labels))):
        raise ValueError("Merkmal- und Labelzeitpunkte sind mit einer kausalen Auswertung unvereinbar")
    embargo = dt.timedelta(days=integer(data["embargo_days"], 0, 365))
    training = integer(data["training"], 50, len(X))
    testing = integer(data["testing"], 10, len(X))
    grid = data["c_values"]
    if not isinstance(grid, list) or not 1 <= len(grid) <= 10 or len(set(grid)) != len(grid):
        raise ValueError("C-Gitter fehlt oder hat Duplikate")
    grid = sorted(number(c, 1e-5, 1000) for c in grid)

    def usable(current, stop):
        index = [i for i in current if labels[i] < decision[stop] - embargo]
        if len(set(y[index])) != 2:
            raise Insufficient("Trainingsfold braucht zwei zeitgerecht bekannte Zielklassen")
        return index

    losses, baselines, reports, ablations = [], [], [], []
    for stop in range(training, len(X) - testing + 1, testing):
        candidates = range(stop - training, stop)
        split = stop - training // 4
        inner_train = usable(range(candidates.start, split), split)
        inner_test = usable(range(split, stop), stop)

        def loss(c):
            prediction = logistisch(c).fit(X[inner_train], y[inner_train]).predict_proba(X[inner_test])[:, 1]
            return float(log_verlust_je_tag(prediction, y[inner_test]).mean())

        selected = min(grid, key=loss)
        outer_train = usable(candidates, stop)
        outer_test = slice(stop, stop + testing)
        model = logistisch(selected).fit(X[outer_train], y[outer_train])
        prediction = model.predict_proba(X[outer_test])[:, 1]
        losses.extend(log_verlust_je_tag(prediction, y[outer_test]))
        baselines.extend(log_verlust_je_tag(y[outer_train].mean(), y[outer_test]))
        ablation = np.delete(X, 0, axis=1)
        prediction = logistisch(selected).fit(ablation[outer_train], y[outer_train]).predict_proba(ablation[outer_test])[:, 1]
        ablations.extend(log_verlust_je_tag(prediction, y[outer_test]))
        reports.append({"start": decision[stop].isoformat(), "c": selected, "train_after_purge": len(outer_train)})
    if len(reports) < 2:
        raise Insufficient("Zu wenig unabhängige äußere ML-Folds")
    return {"folds": reports, "model_log_loss": float(np.mean(losses)), "base_rate_log_loss": float(np.mean(baselines)),
            "ablation_feature_0_log_loss": float(np.mean(ablations)),
            "paired_improvement": net_effect(np.asarray(baselines) - losses, 0, integer(data["hac_lags"], 1, len(losses) - 1),
                                             number(data["alpha"], 0.001, 0.05))}


def intraday(data):
    from intraday.replay import replay
    from intraday.studie import Zeitraum

    start, boundary = date_window(data["development"])
    begin, end = date_window(data["report_window"])
    ticks = pd.DataFrame(data["quotes"])
    if set(ticks.columns) != {"at", "bid", "ask"}:
        raise ValueError("Intraday-Quotes benötigen at, bid und ask")
    index = pd.DatetimeIndex([utc(t) for t in ticks.pop("at")])
    if not index.is_monotonic_increasing or not np.isfinite(ticks.to_numpy(dtype=float)).all():
        raise ValueError("Quotes brauchen eine sortierte UTC-Spur mit endlichen Preisen")
    ticks.index = index
    result = replay(ticks, begin, end - dt.timedelta(days=1), Zeitraum(start, boundary),
                    kosten_bp=number(data["cost_bps"], 0, 10_000), ausschluesse=[dt.date.fromisoformat(d) for d in data["exclude"]])
    valid = result.loc[result["status"] == "ausgewertet"]
    output = {"sessions": len(result), "priced": len(valid), "status_counts": result["status"].value_counts().to_dict()}
    if len(valid) >= 20:
        delta = (valid["strategie_bp"] - valid["taeglich_long_bp"]) / 10_000
        try:
            output["paired_intraday"] = net_effect(delta, 0, 5, 0.05)
        except Insufficient as error:
            output["inference_reason"] = str(error)
        output["mean_double_cost_advantage"] = float((valid["strategie_stress_bp"] - valid["taeglich_long_stress_bp"]).mean() / 10_000)
    return output


def analyze(profile, body, seed):
    if profile == "event":
        from Oracle.research import validate

        mode = body["mode"]
        if mode not in ("fixture", "development"):
            raise ValueError("Der lokale Oracle-Adapter unterstützt Fixture und Entwicklung")
        evidence = validate(body["hypothesis"], body["dataset"], seed=seed, mode=mode)
    elif profile == "pbo":
        evidence = probability_of_overfitting(body["returns"], body["blocks"])
    elif profile == "portfolio":
        evidence = portfolio(body, seed)
    elif profile == "regimes":
        evidence = regimes(body)
    elif profile == "ml":
        evidence = machine_learning(body)
    elif profile == "intraday":
        evidence = intraday(body)
    else:
        raise ValueError("Unbekanntes Forschungsprofil")
    return {"contract_version": 1, "profile": profile, "scope": "research_diagnostic", "evidence": evidence}
