"""Eingabeverträge, kanonische Identitäten und deterministische Gate-Entscheidungen."""

import datetime as dt
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from zoneinfo import ZoneInfo

from . import __version__


IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z")
SHA256 = re.compile(r"[a-f0-9]{64}\Z")
STATUSES = {"PASS", "FAIL", "INCONCLUSIVE", "INVALID", "NOT_APPLICABLE", "PENDING"}
DAILY_TESTS = (
    ("00", "registration"), ("01", "data_integrity"), ("01", "leakage"),
    ("02", "costs"), ("02", "benchmark"), ("03", "net_effect"),
    ("03", "multiple_testing"), ("03", "deflated_sharpe"),
    ("04", "walk_forward"), ("04", "random_timing"), ("04", "parameters"),
    ("04", "tail_risk"), ("05", "reference"),
)
FIELDS = {
    "schema_version", "id", "version", "purpose", "scope", "hypothesis", "strategy", "market",
    "windows", "data", "costs", "temporal", "statistics", "robustness", "prospective", "seed",
}


def canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def digest(value) -> str:
    return hashlib.sha256(value).hexdigest()


def fingerprint(value) -> str:
    return digest(canonical(value))


def load_json(path: Path):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Doppelte JSON-Schlüssel")
        return result

    value = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    canonical(value)
    return value


def utc(value: str) -> dt.datetime:
    result = dt.datetime.fromisoformat(value)
    if result.utcoffset() is None:
        raise ValueError("Zeitstempel erfordert eine Zeitzone")
    return result.astimezone(dt.UTC)


def now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def seed_for(seed: int, name: str) -> int:
    return int(fingerprint([seed, name])[:16], 16)


def fields(value, expected):
    if not isinstance(value, dict) or set(value) != set(expected):
        raise ValueError(f"Erwartete Felder: {', '.join(sorted(expected))}")
    return value


def key(value):
    if not isinstance(value, str) or not IDENTIFIER.fullmatch(value):
        raise ValueError("Ungültige Kennung")
    return value


def sha256(value):
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise ValueError("Ungültiger SHA-256-Wert")
    return value


def number(value, lower, upper):
    if type(value) not in (int, float) or not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f"Zahl außerhalb des Bereichs [{lower}, {upper}]")
    return value


def integer(value, lower, upper):
    number(value, lower, upper)
    if type(value) is not int:
        raise ValueError("Ganzzahl erforderlich")
    return value


def date_window(window):
    if not isinstance(window, list) or len(window) != 2:
        raise ValueError("Das Zeitfenster braucht zwei ISO-Daten")
    lower, upper = [dt.date.fromisoformat(day) for day in window]
    if lower >= upper or window != [lower.isoformat(), upper.isoformat()]:
        raise ValueError("Ungültiges halboffenes Zeitfenster")
    return lower, upper


def validate_protocol(p):
    fields(p, FIELDS)
    integer(p["schema_version"], 1, 1)
    integer(p["version"], 1, 999_999)
    key(p["id"])
    integer(p["seed"], 0, 2**64 - 1)
    if p["purpose"] not in ("exploratory", "confirmatory") or p["scope"] not in ("fixture", "research"):
        raise ValueError("Unbekannter Zweck oder Geltungsbereich")
    h = fields(p["hypothesis"], {"id", "family", "claim", "trial_history", "reject_if"})
    key(h["id"])
    key(h["family"])
    if not all(isinstance(h[name], str) and h[name].strip() for name in ("claim", "reject_if")):
        raise ValueError("Hypothese und Widerlegungskriterium sind Pflicht")
    if h["trial_history"] not in ("complete", "unknown"):
        raise ValueError("Ungültiger Stand der Versuchshistorie")
    s = fields(p["strategy"], {"id", "method", "symbols", "parameters", "code_sha256", "argos_rule"})
    key(s["id"])
    sha256(s["code_sha256"])
    if s["method"] not in ("sma", "trendkorb"):
        raise ValueError("Unbekannte Argos-Strategie")
    if (not isinstance(s["symbols"], list) or not 1 <= len(s["symbols"]) <= 20
            or len(set(map(key, s["symbols"]))) != len(s["symbols"])):
        raise ValueError("Marktliste muss eindeutig sein")
    if not isinstance(s["argos_rule"], str):
        raise ValueError("Argos-Regelname muss Text sein")
    parameter = "sma"
    if not isinstance(s["parameters"], list) or not 1 <= len(s["parameters"]) <= 50:
        raise ValueError("Registriertes Parametergitter fehlt")
    values = [integer(fields(item, {parameter})[parameter], 2, 1000) for item in s["parameters"]]
    if len(set(values)) != len(values):
        raise ValueError("Doppelte Parameterkombination")
    m = fields(p["market"], {"exchange", "timezone", "open", "close", "currency"})
    key(m["exchange"])
    key(m["currency"])
    ZoneInfo(m["timezone"])
    start_clock, end_clock = [dt.time.fromisoformat(m[k]) for k in ("open", "close")]
    if start_clock.tzinfo or end_clock.tzinfo or start_clock >= end_clock:
        raise ValueError("Lokale Börsenzeiten müssen aufsteigend sein")
    w = fields(p["windows"], {"development", "holdout"})
    development = date_window(w["development"])
    holdout = date_window(w["holdout"])
    if development[1] > holdout[0]:
        raise ValueError("Entwicklung und Holdout überlappen")
    data = fields(p["data"], {"development_sha256", "holdout_sha256", "calendar_sha256", "provenance",
                             "price_basis", "universe", "corporate_actions"})
    for label in ("development_sha256", "holdout_sha256", "calendar_sha256"):
        sha256(data[label])
    if data["development_sha256"] == data["holdout_sha256"]:
        raise ValueError("Entwicklung und Holdout müssen unterschiedliche Artefakte sein")
    if any(not isinstance(data[label], str) or not data[label].strip() for label in (
            "provenance", "price_basis", "universe", "corporate_actions")):
        raise ValueError("Datenherkunft, Preisbasis, Universum und Kapitalmaßnahmen sind Pflicht")
    c = fields(p["costs"], {"gebuehr_prozent", "gebuehr_fix", "spread", "slippage", "finanzierung_pa",
                            "leihgebuehr_pa", "konto", "swap_pa"})
    for label in c:
        bounds = (1, 1e12) if label == "konto" else (-1, 1) if label == "swap_pa" else (0, 1e6 if label == "gebuehr_fix" else 1)
        number(c[label], *bounds)
    t = fields(p["temporal"], {"training_sessions", "test_sessions", "anchored", "min_folds", "training_sharpe", "transfer"})
    if type(t["anchored"]) is not bool:
        raise ValueError("anchored erfordert einen booleschen Wert")
    for name in ("training_sessions", "test_sessions", "min_folds"):
        integer(t[name], 1 if name == "min_folds" else 20, 10_000)
    number(t["training_sharpe"], 0.25, 100)
    number(t["transfer"], 0.5, 10)
    q = fields(p["statistics"], {"alpha", "min_effect", "hac_lags", "min_effective", "power", "legacy_dsr_floor",
                                "calibration_id", "family_alpha"})
    number(q["alpha"], 0.001, 0.05)
    number(q["family_alpha"], q["alpha"], 0.05)
    if p["scope"] == "research" and p["purpose"] == "confirmatory":
        key(q["calibration_id"])
    elif q["calibration_id"] is not None:
        key(q["calibration_id"])
    number(q["min_effect"], 0, 0.2)
    integer(q["hac_lags"], 1, 100)
    integer(q["min_effective"], 10, 10_000)
    number(q["power"], 0.5, 0.999)
    number(q["legacy_dsr_floor"], 0, 100)
    r = fields(p["robustness"], {"placebo_draws", "min_placebos", "min_parameter_fraction", "max_drawdown",
                                 "bootstrap_draws", "block", "min_holdout"})
    integer(r["placebo_draws"], 20, 5000)
    integer(r["min_placebos"], max(20, math.ceil(1 / q["alpha"])), r["placebo_draws"])
    integer(r["bootstrap_draws"], 50, 5000)
    integer(r["block"], 2, 500)
    integer(r["min_holdout"], 252 if p["scope"] == "research" else 20, 10_000)
    number(r["min_parameter_fraction"], 0, 1)
    number(r["max_drawdown"], 0.01, 1)
    q = fields(p["prospective"], {"min_sessions", "monitor_window", "max_excess_drawdown", "approval_days",
                                "max_order_volume", "max_open_symbols", "broker_symbols"})
    integer(q["min_sessions"], 20, 10_000)
    integer(q["monitor_window"], 10, 500)
    integer(q["approval_days"], 1, 45)
    integer(q["max_open_symbols"], 1, 20)
    number(q["max_excess_drawdown"], 0.001, 1)
    number(q["max_order_volume"], 0.00001, 1e5)
    symbols = q["broker_symbols"]
    if not isinstance(symbols, list) or len(set(map(key, symbols))) != len(symbols):
        raise ValueError("Broker-Symbole müssen eindeutig sein")
    if p["scope"] == "research" and p["purpose"] == "confirmatory" and not s["argos_rule"].strip():
        raise ValueError("Bestätigender Auftrag benötigt eine eindeutig zugeordnete Argos-Regel")
    return p


@dataclass(frozen=True)
class Check:
    gate: str
    name: str
    status: str
    reason: str
    metrics: dict = field(default_factory=dict)
    required: bool = True

    def __post_init__(self):
        if self.status not in STATUSES or (self.required and self.status == "NOT_APPLICABLE"):
            raise ValueError("Ungültiges Prüfergebnis")


def decision(checks, expected, success):
    identities = [(c.gate, c.name) for c in checks]
    if len(set(identities)) != len(identities):
        return "INVALID"
    mandatory = {c.status for c in checks if (c.gate, c.name) in expected and c.required}
    for status, outcome in (("INVALID", "INVALID"), ("FAIL", "REJECTED"), ("INCONCLUSIVE", "INCONCLUSIVE")):
        if status in mandatory:
            return outcome
    passed = {(c.gate, c.name) for c in checks if c.required and c.status == "PASS"}
    return success if set(expected) <= passed else "PENDING"
