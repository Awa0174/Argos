"""Versioned daily inputs, causal features and the rule-based research replay."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, field, fields, is_dataclass
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
import json
from math import fsum, isfinite, log, sqrt
import re


UTC = timezone.utc
FEATURE_VERSION = "market-features-v1"
RULE_VERSION = "volatility-quantile-v1"
LOW_VOLATILITY = "LOW_VOLATILITY"
MEDIUM_VOLATILITY = "MEDIUM_VOLATILITY"
HIGH_VOLATILITY = "HIGH_VOLATILITY"
UNKNOWN = "UNKNOWN"


def _utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise ValueError("a timezone-aware UTC datetime is required")
    return value.astimezone(UTC)


def _parse_utc(value: str) -> datetime:
    return _utc(datetime.fromisoformat(value))


def _session_id(value: str) -> None:
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("session_id must be a YYYY-MM-DD local session date")


def wire(value):
    """Return a JSON-compatible public representation with canonical UTC times."""
    if isinstance(value, datetime):
        return _utc(value).isoformat().replace("+00:00", "Z")
    if isinstance(value, timedelta):
        return value // timedelta(microseconds=1)
    if is_dataclass(value):
        return {member.name: wire(getattr(value, member.name)) for member in fields(value) if member.init}
    if isinstance(value, Mapping):
        return {key: wire(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [wire(item) for item in value]
    return value


def fingerprint(value) -> str:
    encoded = json.dumps(wire(value), sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return sha256(encoded.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class Session:
    session_id: str
    opens_at: datetime
    closes_at: datetime
    _session_fingerprint: str = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        _session_id(self.session_id)
        object.__setattr__(self, "opens_at", _utc(self.opens_at))
        object.__setattr__(self, "closes_at", _utc(self.closes_at))
        if self.opens_at >= self.closes_at:
            raise ValueError("session open must precede its close")
        object.__setattr__(self, "_session_fingerprint", fingerprint(self))


@dataclass(frozen=True, slots=True)
class Bar:
    session_id: str
    open: float | None
    close: float | None
    available_at: datetime
    version: int = 1
    _bar_id: str = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        _session_id(self.session_id)
        object.__setattr__(self, "available_at", _utc(self.available_at))
        if type(self.version) is not int or self.version < 1:
            raise ValueError("bar version must be a positive integer")
        for key in ("open", "close"):
            price = getattr(self, key)
            if price is not None:
                if isinstance(price, bool) or not isinstance(price, (float, int)) or not isfinite(price):
                    raise ValueError("bar prices must be finite numbers or null")
                object.__setattr__(self, key, float(price))
        object.__setattr__(self, "_bar_id", fingerprint(self))


@dataclass(frozen=True, slots=True)
class DatasetManifest:
    source_id: str
    partition: str
    source_fingerprint: str
    availability_basis: str
    verified_by: str
    normalized_fingerprint: str

    def __post_init__(self):
        if self.partition != "development":
            raise ValueError("Chronos accepts only the development partition")
        if any(not isinstance(value, str) or not value.strip() for value in (
            self.source_id, self.availability_basis, self.verified_by,
        )):
            raise ValueError("source, availability evidence and its verifier are required")
        for digest in (self.source_fingerprint, self.normalized_fingerprint):
            if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
                raise ValueError("dataset evidence must use lowercase SHA-256 fingerprints")


@dataclass(frozen=True, slots=True)
class Dataset:
    instrument_id: str
    sessions: tuple[Session, ...]
    bars: tuple[Bar, ...]
    data_mode: str = "fixture"
    source_id: str = "synthetic"
    calendar_version: str = "daily-v1"
    price_basis: str = "raw"
    manifest: DatasetManifest | None = None
    _session_index: dict[str, int] = field(init=False, repr=False, compare=False)
    _bar_versions: dict[str, tuple[tuple[datetime, ...], tuple[Bar, ...]]] = field(init=False, repr=False, compare=False)
    _opens: tuple[datetime, ...] = field(init=False, repr=False, compare=False)
    _normalized_fingerprint: str = field(init=False, repr=False, compare=False)
    _dataset_version: str = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        for value in (self.instrument_id, self.source_id, self.calendar_version, self.price_basis):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("instrument, source, calendar and price basis are required")
        sessions = tuple(self.sessions)
        if not sessions or not all(isinstance(item, Session) for item in sessions):
            raise ValueError("a dataset requires one or more sessions")
        for earlier, later in zip(sessions, sessions[1:]):
            if earlier.session_id >= later.session_id or earlier.closes_at > later.opens_at:
                raise ValueError("sessions must be ordered, unique and non-overlapping")
        session_index = {session.session_id: index for index, session in enumerate(sessions)}
        grouped = {}
        for bar in self.bars:
            if not isinstance(bar, Bar) or bar.session_id not in session_index:
                raise ValueError("each bar must belong to a calendar session")
            if bar.available_at < sessions[session_index[bar.session_id]].closes_at:
                raise ValueError("daily bar was available before its session closed")
            grouped.setdefault(bar.session_id, []).append(bar)
        bar_versions = {}
        ordered_bars = []
        for session in sessions:
            versions = tuple(sorted(grouped.get(session.session_id, ()), key=lambda bar: bar.version))
            for earlier, later in zip(versions, versions[1:]):
                if earlier.version == later.version or earlier.available_at > later.available_at:
                    raise ValueError("bar versions must be unique and ordered by availability")
            if versions:
                bar_versions[session.session_id] = (tuple(bar.available_at for bar in versions), versions)
                ordered_bars.extend(versions)
        object.__setattr__(self, "sessions", sessions)
        object.__setattr__(self, "bars", tuple(ordered_bars))
        object.__setattr__(self, "_session_index", session_index)
        object.__setattr__(self, "_bar_versions", bar_versions)
        object.__setattr__(self, "_opens", tuple(session.opens_at for session in sessions))

        normalized = fingerprint({
            "instrument_id": self.instrument_id, "source_id": self.source_id,
            "calendar_version": self.calendar_version, "price_basis": self.price_basis,
            "sessions": self.sessions, "bars": self.bars,
        })
        object.__setattr__(self, "_normalized_fingerprint", normalized)
        if self.data_mode == "fixture":
            if self.manifest is not None:
                raise ValueError("synthetic fixtures do not accept a source attestation")
        elif self.data_mode == "pit_development":
            manifest = self.manifest
            if not isinstance(manifest, DatasetManifest) or manifest.source_id != self.source_id:
                raise ValueError("a matching development source attestation is required")
            if self.source_id == "synthetic" or manifest.normalized_fingerprint != normalized:
                raise ValueError("development source does not match the normalized dataset")
        else:
            raise ValueError("data_mode must be fixture or pit_development")
        object.__setattr__(self, "_dataset_version", fingerprint({
            "normalized": normalized, "data_mode": self.data_mode, "manifest": self.manifest,
        }))

    @property
    def normalized_fingerprint(self) -> str:
        return self._normalized_fingerprint

    @property
    def dataset_version(self) -> str:
        return self._dataset_version

    def to_dict(self) -> dict:
        return wire(self)

    @classmethod
    def from_dict(cls, value: Mapping) -> Dataset:
        fields_in = dict(value)
        fields_in["sessions"] = tuple(Session(**dict(
            item, opens_at=_parse_utc(item["opens_at"]), closes_at=_parse_utc(item["closes_at"]),
        )) for item in fields_in["sessions"])
        fields_in["bars"] = tuple(Bar(**dict(item, available_at=_parse_utc(item["available_at"])))
                                 for item in fields_in["bars"])
        if fields_in.get("manifest") is not None:
            fields_in["manifest"] = DatasetManifest(**fields_in["manifest"])
        return cls(**fields_in)


@dataclass(frozen=True, slots=True)
class ReplayConfig:
    warmup_sessions: int = 0
    train_sessions: int = 252
    refit_every: int = 63
    min_train_samples: int = 100
    volatility_window: int = 20
    momentum_window: int = 20
    trend_window: int = 100
    efficiency_window: int = 50
    trend_min_efficiency: float = 0.25
    periods_per_year: int = 252
    close_delay: timedelta = timedelta(0)
    inference_delay: timedelta = timedelta(0)
    expanding: bool = False

    def __post_init__(self):
        positive = (self.train_sessions, self.refit_every, self.min_train_samples, self.volatility_window,
                    self.momentum_window, self.trend_window, self.efficiency_window, self.periods_per_year)
        if any(type(value) is not int or value < 1 for value in positive):
            raise ValueError("replay window parameters must be positive integers")
        if type(self.warmup_sessions) is not int or self.warmup_sessions < 0:
            raise ValueError("warmup_sessions must be a nonnegative integer")
        if self.volatility_window < 2 or self.min_train_samples < 2 or self.min_train_samples > self.train_sessions:
            raise ValueError("require at least two returns and 2 <= min_train_samples <= train_sessions")
        if type(self.trend_min_efficiency) not in (int, float) or not 0 <= self.trend_min_efficiency <= 1:
            raise ValueError("trend_min_efficiency must be between zero and one")
        if any(not isinstance(delay, timedelta) or delay < timedelta(0) for delay in (self.close_delay, self.inference_delay)):
            raise ValueError("replay delays must be nonnegative timedeltas")
        if not isinstance(self.expanding, bool):
            raise ValueError("expanding must be boolean")

    @classmethod
    def from_dict(cls, value: Mapping) -> ReplayConfig:
        fields_in = dict(value)
        for key in ("close_delay", "inference_delay"):
            if key in fields_in:
                duration = fields_in[key]
                if type(duration) is not int:
                    raise ValueError("serialized replay delay must be an integer number of microseconds")
                fields_in[key] = timedelta(microseconds=duration)
        return cls(**fields_in)


@dataclass(frozen=True, slots=True)
class FeatureSnapshot:
    feature_id: str
    feature_version: str
    session_id: str
    observation_at: datetime
    information_cutoff: datetime
    available_at: datetime | None
    log_return: float | None
    volatility: float | None
    momentum: float | None
    sma_distance: float | None
    trend_efficiency: float | None
    return_reason: str | None
    volatility_reason: str | None
    momentum_reason: str | None
    sma_reason: str | None
    efficiency_reason: str | None
    input_fingerprint: str


@dataclass(frozen=True, slots=True)
class RuleModel:
    model_id: str
    model_version: str
    training_end: datetime | None
    fit_cutoff: datetime
    effective_at: datetime
    low_threshold: float | None
    high_threshold: float | None
    train_count: int
    training_fingerprint: str
    reason: str | None


@dataclass(frozen=True, slots=True)
class RegimeState:
    session_id: str
    observation_at: datetime
    information_cutoff: datetime
    inferred_at: datetime
    tradable_from: datetime | None
    training_end: datetime | None
    fit_cutoff: datetime | None
    volatility_state: str
    trend_state: str
    volatility: float | None
    feature_id: str
    model_id: str | None
    reason: str | None
    trend_reason: str | None


@dataclass(frozen=True, slots=True)
class ReplayResult:
    dataset_version: str
    config: ReplayConfig
    snapshots: tuple[FeatureSnapshot, ...]
    models: tuple[RuleModel, ...]
    states: tuple[RegimeState, ...]


def bar_asof(dataset: Dataset, session_id: str, cutoff: datetime) -> Bar | None:
    return _bar_at(dataset, session_id, _utc(cutoff))


def _bar_at(dataset: Dataset, session_id: str, cutoff: datetime) -> Bar | None:
    versions = dataset._bar_versions.get(session_id)
    if versions is None:
        return None
    times, items = versions
    index = bisect_right(times, cutoff) - 1
    return items[index] if index >= 0 else None


def _prices(bars: list[Bar | None], length: int) -> tuple[list[float] | None, str | None]:
    if len(bars) < length:
        return None, "WARMUP"
    window = bars[-length:]
    if window[-1] is None:
        return None, "MISSING"
    if any(bar is None for bar in window):
        return None, "GAP"
    close = [bar.close for bar in window]
    if any(price is None or price <= 0 for price in close):
        return None, "INVALID_PRICE"
    return close, None


def _volatility(prices, periods_per_year):
    logarithms = [log(price) for price in prices]
    returns = [right - left for left, right in zip(logarithms, logarithms[1:])]
    mean = fsum(returns) / len(returns)
    variance = fsum((value - mean) ** 2 for value in returns) / (len(returns) - 1)
    return sqrt(variance * periods_per_year)


def _momentum(prices):
    return log(prices[-1]) - log(prices[0])


def _mean_distance(prices):
    maximum = max(prices)
    scaled = [price / maximum for price in prices]
    return scaled[-1] / (fsum(scaled) / len(scaled)) - 1


def _efficiency(prices):
    maximum = max(prices)
    scaled = [price / maximum for price in prices]
    path = fsum(abs(right - left) for left, right in zip(scaled, scaled[1:]))
    return min(1.0, abs(scaled[-1] - scaled[0]) / path) if path else 0.0


def _series_identity(dataset: Dataset) -> tuple:
    return (dataset.instrument_id, dataset.data_mode, dataset.source_id, dataset.calendar_version, dataset.price_basis)


def _snapshot(dataset: Dataset, index: int, cutoff: datetime, config: ReplayConfig) -> FeatureSnapshot:
    session = dataset.sessions[index]
    length = max(2, config.volatility_window + 1, config.momentum_window + 1,
                 config.trend_window, config.efficiency_window + 1)
    observed_sessions = dataset.sessions[max(0, index - length + 1):index + 1]
    bars = [_bar_at(dataset, item.session_id, cutoff) for item in observed_sessions]
    calculations = (
        ("log_return", "return_reason", 2, _momentum),
        ("volatility", "volatility_reason", config.volatility_window + 1,
         lambda prices: _volatility(prices, config.periods_per_year)),
        ("momentum", "momentum_reason", config.momentum_window + 1, _momentum),
        ("sma_distance", "sma_reason", config.trend_window, _mean_distance),
        ("trend_efficiency", "efficiency_reason", config.efficiency_window + 1, _efficiency),
    )
    values = {}
    for name, reason_name, window, calculate in calculations:
        prices, reason = _prices(bars, window)
        values[name] = calculate(prices) if prices is not None else None
        values[reason_name] = reason
    inputs = fingerprint([
        (item._session_fingerprint, bar._bar_id if bar is not None else None)
        for item, bar in zip(observed_sessions, bars)
    ])
    feature_id = fingerprint((
        FEATURE_VERSION, _series_identity(dataset), inputs, cutoff,
        config.volatility_window, config.momentum_window, config.trend_window,
        config.efficiency_window, config.periods_per_year,
    ))
    availability = max((bar.available_at for bar in bars if bar is not None), default=None)
    return FeatureSnapshot(feature_id, FEATURE_VERSION, session.session_id, session.closes_at, cutoff,
                           availability, input_fingerprint=inputs, **values)


def feature_snapshot(dataset: Dataset, session_id: str, information_cutoff: datetime,
                     config: ReplayConfig = ReplayConfig()) -> FeatureSnapshot:
    index = dataset._session_index[session_id]
    cutoff = _utc(information_cutoff)
    if cutoff < dataset.sessions[index].closes_at:
        raise ValueError("information cutoff precedes the observed session close")
    return _snapshot(dataset, index, cutoff, config)


def _quantile(sorted_values, quantile):
    position = (len(sorted_values) - 1) * quantile
    left = int(position)
    fraction = position - left
    return sorted_values[left] + fraction * (sorted_values[min(left + 1, len(sorted_values) - 1)] - sorted_values[left])


def classify_volatility(volatility: float | None, low_threshold: float | None, high_threshold: float | None) -> str:
    if volatility is None or low_threshold is None or high_threshold is None:
        return UNKNOWN
    if not (0 <= volatility < float("inf") and 0 <= low_threshold < high_threshold < float("inf")):
        return UNKNOWN
    if volatility < low_threshold:
        return LOW_VOLATILITY
    if volatility > high_threshold:
        return HIGH_VOLATILITY
    return MEDIUM_VOLATILITY


def _fit(dataset: Dataset, index: int, cutoff: datetime, effective_at: datetime, config: ReplayConfig) -> RuleModel:
    window = config.volatility_window + 1
    first = config.warmup_sessions if config.expanding else index - config.train_sessions
    supporting_start = max(0, first - config.volatility_window)
    sessions = dataset.sessions[supporting_start:index]
    bars = [_bar_at(dataset, session.session_id, cutoff) for session in sessions]
    samples = []
    for row in range(first - supporting_start, len(bars)):
        prices, _ = _prices(bars[max(0, row - window + 1):row + 1], window)
        if prices is not None:
            samples.append((sessions[row].closes_at, _volatility(prices, config.periods_per_year)))

    low = high = None
    reason = "INSUFFICIENT_TRAINING"
    if len(samples) >= config.min_train_samples:
        values = sorted(value for _, value in samples)
        low, high = _quantile(values, 0.25), _quantile(values, 0.75)
        reason = None if low < high else "DEGENERATE_THRESHOLDS"
    training_end = samples[-1][0] if samples else None
    inputs = fingerprint(([
        (session._session_fingerprint, bar._bar_id if bar is not None else None)
        for session, bar in zip(sessions, bars)
    ], samples))
    model_id = fingerprint((RULE_VERSION, FEATURE_VERSION, _series_identity(dataset), config, cutoff, effective_at, inputs))
    return RuleModel(model_id, RULE_VERSION, training_end, cutoff, effective_at, low, high, len(samples), inputs, reason)


def _state(dataset: Dataset, snapshot: FeatureSnapshot, model: RuleModel | None, config: ReplayConfig) -> RegimeState:
    inferred = snapshot.information_cutoff + config.inference_delay
    reason = snapshot.volatility_reason
    if reason is None:
        reason = "MODEL_NOT_READY" if model is None else model.reason
    volatility_state = UNKNOWN
    tradable_from = None
    if reason is None:
        volatility_state = classify_volatility(snapshot.volatility, model.low_threshold, model.high_threshold)
        opening = bisect_right(dataset._opens, inferred)
        if opening < len(dataset._opens):
            tradable_from = dataset._opens[opening]
    trend_reason = snapshot.sma_reason or snapshot.efficiency_reason
    trend_state = UNKNOWN
    if trend_reason is None:
        distance = snapshot.sma_distance
        if snapshot.trend_efficiency < config.trend_min_efficiency or distance == 0:
            trend_state = "SIDEWAYS"
        else:
            trend_state = "UP" if distance > 0 else "DOWN"
    return RegimeState(
        snapshot.session_id, snapshot.observation_at, snapshot.information_cutoff, inferred, tradable_from,
        model.training_end if model else None, model.fit_cutoff if model else None, volatility_state, trend_state,
        snapshot.volatility, snapshot.feature_id, model.model_id if model else None, reason, trend_reason,
    )


def replay(dataset: Dataset, config: ReplayConfig = ReplayConfig()) -> ReplayResult:
    """Visit decision sessions in order and refit only on eligible earlier sessions."""
    snapshots, models, states = [], [], []
    model = None
    first_fit = config.warmup_sessions + config.train_sessions
    previous_cutoff = None
    for index, session in enumerate(dataset.sessions):
        cutoff = session.closes_at + config.close_delay
        if index >= first_fit and (index - first_fit) % config.refit_every == 0:
            model = _fit(dataset, index, previous_cutoff, cutoff, config)
            models.append(model)
        snapshot = _snapshot(dataset, index, cutoff, config)
        snapshots.append(snapshot)
        states.append(_state(dataset, snapshot, model, config))
        previous_cutoff = cutoff
    return ReplayResult(dataset.dataset_version, config, tuple(snapshots), tuple(models), tuple(states))
