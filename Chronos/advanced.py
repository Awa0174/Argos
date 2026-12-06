"""Frozen statistical regime models and structural diagnostics."""

from dataclasses import dataclass
from hashlib import sha256
import json

import numpy as np
import pandas as pd
from scipy.special import logsumexp
from sklearn.cluster import KMeans
from sklearn.mixture import GaussianMixture
from threadpoolctl import threadpool_limits

from modelle.regime import GaussHMM
from modelle.strukturbruch import alarme, bocpd, pelt


@dataclass(frozen=True)
class TimedPanel:
    """Successive observation rows from one declared session calendar."""

    observations: pd.DataFrame
    available_at: pd.DatetimeIndex

    def checked(self):
        frame = self.observations
        index = frame.index
        if (not isinstance(index, pd.DatetimeIndex) or index.tz is None
                or index.hasnans or not index.is_unique or not index.is_monotonic_increasing):
            raise ValueError("Observation timestamps must be unique, sorted and timezone-aware.")
        if (not isinstance(self.available_at, pd.DatetimeIndex) or len(self.available_at) != len(index)
                or self.available_at.tz is None or self.available_at.hasnans
                or not self.available_at.is_monotonic_increasing or (self.available_at < index).any()):
            raise ValueError("Availability must be timezone-aware, ordered and at least the observation time.")
        values = frame.to_numpy(dtype=float)
        if (not frame.columns.is_unique or not all(isinstance(s, str) for s in frame.columns)
                or not len(frame.columns) or not np.isfinite(values).all()):
            raise ValueError("A complete panel with unique named features and finite values is required.")
        return values


def _immutable_rows(array):
    return tuple(tuple(float(value) for value in row) for row in array)


@dataclass(frozen=True)
class StatisticalModel:
    method: str
    columns: tuple[str, ...]
    training_end: str
    fit_cutoff: str
    training_sha256: str
    seed: int
    converged: bool | None
    center: tuple[float, ...]
    scale: tuple[float, ...]
    parameters: tuple
    transition: tuple
    last_filtered: tuple[float, ...]

    @property
    def model_id(self):
        return "stat-v1-" + sha256(json.dumps(vars(self), sort_keys=True, allow_nan=False).encode()).hexdigest()

    def infer(self, panel: TimedPanel, *, confidence=0.6):
        """Return out-of-sample assignments in availability order."""
        values = panel.checked()
        if tuple(panel.observations.columns) != self.columns:
            raise ValueError("Inference columns differ from the frozen fit.")
        if not 0 < confidence <= 1:
            raise ValueError("Confidence threshold must be in (0, 1].")
        if len(values) and (panel.observations.index[0] <= pd.Timestamp(self.training_end)
                            or panel.available_at[0] <= pd.Timestamp(self.fit_cutoff)):
            raise ValueError("Inference must follow the training observations and fitting cutoff.")
        normalized = (values - self.center) / self.scale
        output = []
        if self.method == "kmeans":
            distances = ((normalized[:, None, :] - np.asarray(self.parameters[0])) ** 2).sum(axis=2)
            for position, row in enumerate(distances):
                closest = int(row.argmin())
                tied = np.count_nonzero(np.isclose(row, row[closest], rtol=0, atol=1e-12)) > 1
                output.append(self._row(panel, position, "UNCERTAIN" if tied else f"STATE_{closest}",
                                        "ASSIGNMENT", distances=row.tolist()))
            return output
        emission = self._emissions(normalized)
        previous = np.asarray(self.last_filtered)
        transition = np.asarray(self.transition)
        for position, log_density in enumerate(emission):
            prior = previous @ transition if self.transition else previous
            log_weights = np.log(np.maximum(prior, 1e-300)) + log_density
            posterior = np.exp(log_weights - logsumexp(log_weights))
            label = (f"STATE_{posterior.argmax()}"
                     if self.converged is not False and posterior.max() >= confidence else "UNCERTAIN")
            output.append(self._row(panel, position, label, "FILTERED" if self.transition else "ASSIGNMENT",
                                    probabilities=posterior.tolist(),
                                    predicted=prior.tolist() if self.transition else None))
            if self.transition:
                previous = posterior
        return output

    def _row(self, panel, position, label, mode, **details):
        return {"observation_at": panel.observations.index[position].isoformat(),
                "information_cutoff": panel.available_at[position].isoformat(), "state": label,
                "model_id": self.model_id, "mode": mode, "model_converged": self.converged, **details}

    def _emissions(self, values):
        location, variance = (np.asarray(parameter) for parameter in self.parameters)
        if self.method == "markov_switching":
            design = np.column_stack((np.ones(len(values)), values[:, :-1]))
            residual = values[:, -1, None] - design @ location.T
            return -0.5 * (residual ** 2 / variance + np.log(2 * np.pi * variance))
        residual = values[:, None, :] - location
        return -0.5 * (residual ** 2 / variance + np.log(2 * np.pi * variance)).sum(axis=2)


def _forward_backward(log_density, transition, initial):
    """EM training statistics for a frozen training prefix."""
    log_transition = np.log(np.maximum(transition, 1e-300))
    forward = np.empty_like(log_density)
    forward[0] = np.log(np.maximum(initial, 1e-300)) + log_density[0]
    for i in range(1, len(forward)):
        forward[i] = logsumexp(forward[i - 1, :, None] + log_transition, axis=0) + log_density[i]
    backward = np.zeros_like(forward)
    for i in range(len(forward) - 2, -1, -1):
        backward[i] = logsumexp(log_transition + (log_density[i + 1] + backward[i + 1])[None, :], axis=1)
    likelihood = logsumexp(forward[-1])
    states = np.exp(forward + backward - likelihood)
    transitions = np.exp(forward[:-1, :, None] + log_transition
                         + (log_density[1:] + backward[1:])[:, None, :] - likelihood).sum(axis=0)
    return likelihood, states, transitions


def _switching_regression(values, states, max_iter, seed):
    rng = np.random.default_rng(seed)
    design = np.column_stack((np.ones(len(values)), values[:, :-1]))
    target = values[:, -1]
    base = np.linalg.lstsq(design, target, rcond=None)[0]
    coefficients = np.tile(base, (states, 1)) + rng.normal(0, 0.02, (states, design.shape[1]))
    variances = max(float(np.var(target - design @ base)), 1e-4) * np.linspace(0.35, 1.65, states)
    transition = np.full((states, states), 0.05 / (states - 1))
    np.fill_diagonal(transition, 0.95)
    initial = np.full(states, 1 / states)
    previous = -np.inf
    converged = False

    for iteration in range(max_iter + 1):
        residual = target[:, None] - design @ coefficients.T
        density = -0.5 * (residual ** 2 / variances + np.log(2 * np.pi * variances))
        likelihood, weights, counts = _forward_backward(density, transition, initial)
        if abs(likelihood - previous) <= 1e-5 * max(1, abs(likelihood)):
            converged = True
            break
        if iteration == max_iter:
            break
        previous = likelihood
        counts += 1e-8
        transition = counts / counts.sum(axis=1, keepdims=True)
        initial = weights[0] / weights[0].sum()
        for state in range(states):
            if weights[:, state].sum() <= 1e-8:
                continue
            root = np.sqrt(weights[:, state])
            coefficients[state] = np.linalg.lstsq(design * root[:, None], target * root, rcond=None)[0]
            residual = target - design @ coefficients[state]
            variances[state] = max(1e-4, float(np.average(residual ** 2, weights=weights[:, state])))

    order = np.argsort(variances, kind="stable")
    return (coefficients[order], variances[order], transition[np.ix_(order, order)],
            weights[-1, order] / weights[-1].sum(), converged)


def fit_statistical(panel: TimedPanel, fit_cutoff, *, method="hmm", states=2, seed=0, max_iter=60):
    """Fit on an explicitly selected training partition. Regression uses last column as response."""
    if method not in {"hmm", "markov_switching", "gmm", "kmeans"}:
        raise ValueError(f"Unknown model: {method}")
    if states < 2 or max_iter < 1:
        raise ValueError("At least two states and one iteration are required.")
    values = panel.checked()
    if method == "markov_switching" and values.shape[1] < 2:
        raise ValueError("Switching regression needs a response and a predictor.")
    cutoff = pd.Timestamp(fit_cutoff)
    if cutoff.tz is None or len(values) < 10 * states or panel.available_at[-1] > cutoff:
        raise ValueError("A sufficiently large, fully available training partition is required.")
    center, scale = values.mean(axis=0), values.std(axis=0)
    if np.any(scale <= np.finfo(float).eps) or not np.isfinite(scale).all():
        raise ValueError("Training features require finite, nonzero variation.")
    normalized = (values - center) / scale
    if len(np.unique(normalized, axis=0)) < states:
        raise ValueError("Training data have fewer distinct rows than states.")
    transition = ()
    prior = ()
    converged = None
    with threadpool_limits(limits=1):
        if method == "hmm":
            fit = GaussHMM(states, iterationen=max_iter, seed=seed).fit(normalized)
            parameters = (_immutable_rows(fit.mittel), _immutable_rows(fit.varianz))
            transition = _immutable_rows(fit.uebergang)
            prior = tuple(fit.filtern(normalized)[-1].tolist())
        elif method == "markov_switching":
            coefs, variance, matrix, posterior, converged = _switching_regression(normalized, states, max_iter, seed)
            parameters = (_immutable_rows(coefs), tuple(variance.tolist()))
            transition, prior = _immutable_rows(matrix), tuple(posterior.tolist())
        elif method == "gmm":
            fit = GaussianMixture(states, covariance_type="diag", random_state=seed,
                                  max_iter=max_iter, n_init=3).fit(normalized)
            order = np.argsort(fit.covariances_.sum(axis=1), kind="stable")
            parameters = (_immutable_rows(fit.means_[order]), _immutable_rows(fit.covariances_[order]))
            prior = tuple(fit.weights_[order].tolist())
            converged = bool(fit.converged_)
        else:
            fit = KMeans(states, random_state=seed, n_init=10, max_iter=max_iter).fit(normalized)
            order = np.argsort(fit.cluster_centers_[:, 0], kind="stable")
            parameters = (_immutable_rows(fit.cluster_centers_[order]),)
            converged = bool(fit.n_iter_ < max_iter)
    training_end = panel.observations.index[-1].isoformat()
    training = {"columns": tuple(panel.observations.columns), "values": values.tolist(),
                "observations": list(map(str, panel.observations.index)),
                "available_at": list(map(str, panel.available_at))}
    digest = sha256(json.dumps(training, sort_keys=True, allow_nan=False).encode()).hexdigest()
    return StatisticalModel(method, tuple(panel.observations.columns), training_end, cutoff.isoformat(),
                            digest, seed, converged, tuple(center.tolist()), tuple(scale.tolist()),
                            parameters, transition, prior)


def structural_diagnostics(panel: TimedPanel, *, alarm_threshold=0.6, min_separation=30, warmup=60):
    """Keep the chronology of online alarms separate from retrospective segments."""
    values = panel.checked()
    if values.shape[1] != 1 or len(values) < 2 * warmup:
        raise ValueError("Structural diagnostics need one feature and enough initialization history.")
    if not 0 < alarm_threshold <= 1 or min_separation < 1 or warmup < 3:
        raise ValueError("Invalid detection parameters.")
    series = pd.Series(values[:, 0], index=panel.observations.index)
    recent = max(2, min_separation // 2)
    online = bocpd(series, anlauf=warmup, k=recent)
    alarm_dates = alarme(online, schwelle=alarm_threshold, min_abstand=min_separation)
    return {"online_alarms": [
        {"observation_at": observation.isoformat(),
         "available_at": panel.available_at[series.index.get_loc(observation)].isoformat(),
         "recent_change_probability": float(online.loc[observation, "p_bruch"]),
         "recent_sessions": recent}
        for observation in alarm_dates
    ], "retrospective_segments": [observation.isoformat() for observation in pelt(series, min_abstand=min_separation)],
        "offline_use_only": True}
