"""Deterministic event extraction, evidence checks, and economic context."""

from __future__ import annotations

import re
import unicodedata
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from fractions import Fraction
from html.parser import HTMLParser
from math import isfinite
from typing import Protocol


UTC = timezone.utc
ROLES = ("analyst", "skeptic", "historian", "researcher")
_RATE_INSTRUMENT = (
    r"(?:(?:the )?target range for (?:the )?(?:federal funds|fed funds) rate"
    r"|(?:the )?(?:federal funds|fed funds) (?:target range|target rate|rate))"
)
_ACTIONS = {
    "cut": "rate_cut",
    "lower": "rate_cut",
    "reduce": "rate_cut",
    "raise": "rate_hike",
    "increase": "rate_hike",
    "hike": "rate_hike",
    "keep": "rate_hold",
    "maintain": "rate_hold",
    "hold": "rate_hold",
    "leave": "rate_hold",
}
_ACTION = "|".join(_ACTIONS)
_TITLE_ACTIONS = {
    "cuts": "cut",
    "lowers": "lower",
    "reduces": "reduce",
    "raises": "raise",
    "increases": "increase",
    "hikes": "hike",
    "keeps": "keep",
    "maintains": "maintain",
    "holds": "hold",
    "leaves": "leave",
}
_ACTOR = r"federal open market committee|federal reserve|fomc|fed|committee"
_TERMS = r"(?P<terms>(?:[^.!?;]|\.(?=\d))*)"
_BODY_RATE = re.compile(
    rf"\b(?P<actor>{_ACTOR}) (?:also )?(?:has )?(?:decided|voted) "
    rf"(?:unanimously )?to (?P<verb>{_ACTION}) {_RATE_INSTRUMENT}\b{_TERMS}",
    re.I,
)
_TITLE_RATE = re.compile(
    rf"^(?:the )?(?:federal reserve|fomc|fed) (?P<verb>{'|'.join(_TITLE_ACTIONS)}) "
    rf"(?:{_RATE_INSTRUMENT}|(?:interest |policy )?rates?)\b{_TERMS}",
    re.I,
)
_POLICY_TITLE = re.compile(r"\b(?:fomc|federal open market committee|federal reserve issues (?:a )?statement)\b", re.I)
_CONTEXT_TITLE = re.compile(
    r"\b(?:minutes|transcript|testimony|speech|remarks|economic projections|implementation note)\b", re.I
)
_NON_DECISION_TITLE = re.compile(r"[?]|\b(?:if|rumou?rs?|forecast|prediction|preview|speculation)\b", re.I)
_FRACTION_GLYPHS = {"¼": "1/4", "½": "1/2", "¾": "3/4", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
_WORD_FRACTIONS = {
    "quarter": "1/4", "one-quarter": "1/4", "half": "1/2", "one-half": "1/2",
    "three-quarters": "3/4",
}
_NUMBER = r"-?(?:\d{1,3}-\d{1,2}/\d{1,2}|\d{1,2}/\d{1,2}|\d{1,3}(?:\.\d{1,6})?|\.\d{1,6})"
_RANGE = re.compile(
    rf"(?<![\d./])(?P<lower>{_NUMBER})\s*(?:%|percent\b)?\s*"
    rf"(?:\bto\b|-)\s*(?P<upper>{_NUMBER})\s*(?:%|percent\b)",
    re.I,
)
_CHANGE = re.compile(
    rf"^\s*(?:by )?(?:a )?(?P<amount>{_NUMBER}|{'|'.join(_WORD_FRACTIONS)})\s+"
    r"(?P<unit>basis points?|bps|percentage points?|points?)\b",
    re.I,
)
_LIQUIDITY_ACT = r"launch|establish|expand|increase|reduce|slow|end|conclude|cease|stop|resume"
_LIQUIDITY_INSTRUMENT = (
    r"(?:liquidity facilit(?:y|ies)|repo facilit(?:y|ies)|asset purchases?|balance sheet runoff|"
    r"runoff of (?:its )?securities|reduction of (?:its )?(?:aggregate )?securities holdings)"
)
_BODY_LIQUIDITY = re.compile(
    rf"\b(?:{_ACTOR}) (?:also )?(?:has )?(?:decided|voted) (?:unanimously )?to "
    rf"(?P<verb>{_LIQUIDITY_ACT}) (?:(?:the|its|a|an) )?(?:(?:new|pace of) )?(?:the )?"
    rf"(?P<instrument>{_LIQUIDITY_INSTRUMENT})\b",
    re.I,
)
_TITLE_LIQUIDITY = re.compile(
    rf"^(?:the )?(?:federal reserve|fed|fomc) announces (?:the )?"
    rf"(?P<verb>launch|expansion|closure|reduction|end|new)(?: of)? "
    rf"(?:a |an |its |the )?(?P<instrument>{_LIQUIDITY_INSTRUMENT})\b",
    re.I,
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.content: list[str] = []
        self.hidden = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in {"script", "style"}:
            self.hidden = True

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.hidden = False

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.content.append(data)


def _plain(text: str) -> str:
    parser = _TextExtractor()
    parser.feed(text)
    parser.close()
    text = " ".join(parser.content)
    for symbol, fraction in _FRACTION_GLYPHS.items():
        text = re.sub(rf"(?<=\d)\s*{symbol}", f"-{fraction}", text).replace(symbol, fraction)
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans({"‑": "-", "–": " - ", "−": "-", "⁄": "/"}))
    return " ".join(text.split())


def _fraction(value: str) -> Fraction:
    value = _WORD_FRACTIONS.get(value.lower(), value)
    sign = -1 if value.startswith("-") else 1
    whole, separator, part = value.lstrip("-").partition("-")
    return sign * (Fraction(whole) + Fraction(part) if separator else Fraction(whole))


def _rate_attributes(event_type: str, terms: str, claim_basis: str) -> dict | None:
    attributes = {
        "authority": "fomc",
        "instrument": "federal_funds_target",
        "claim_basis": claim_basis,
    }
    # A decision clause names the new range before any subsequent disclosure.
    # If the clause includes "from ... to ...", the last range is the new one.
    target_ranges = list(_RANGE.finditer(terms))
    change = _CHANGE.match(terms)
    try:
        if target_ranges:
            target = target_ranges[-1]
            lower = _fraction(target["lower"])
            upper = _fraction(target["upper"])
            if not -10 <= lower <= upper <= 30:
                return None
            attributes.update(target_lower_pct=float(lower), target_upper_pct=float(upper))
        if event_type == "rate_hold":
            if change:
                return None
            attributes["change_bps"] = 0
        elif change:
            amount = _fraction(change["amount"])
            if change["unit"].lower() not in ("basis point", "basis points", "bps"):
                amount *= 100
            if not 0 < amount <= 1_000:
                return None
            attributes["change_bps"] = float(amount if event_type == "rate_hike" else -amount)
    except (ValueError, ZeroDivisionError):
        return None
    attributes["range_known"] = bool(target_ranges)
    return attributes


def classify(title: str, text: str = "") -> dict | None:
    """Extract an explicit current Fed decision. Source authenticity is checked separately."""
    headline = _plain(title)
    body = _plain(text)
    if not headline or _CONTEXT_TITLE.search(headline) or _NON_DECISION_TITLE.search(headline):
        return None

    headline_action = _TITLE_RATE.match(headline)
    policy_context = _POLICY_TITLE.search(headline) or headline_action
    actions = [
        match for match in _BODY_RATE.finditer(body)
        if match["actor"].lower() != "committee" or policy_context
    ]
    if len({_ACTIONS[match["verb"].lower()] for match in actions}) > 1:
        return None
    liquidity = _BODY_LIQUIDITY.search(body) if policy_context else None
    if actions or headline_action:
        decision = actions[0] if actions else headline_action
        verb = decision["verb"].lower()
        event_type = _ACTIONS[verb if actions else _TITLE_ACTIONS[verb]]
        if headline_action and _ACTIONS[_TITLE_ACTIONS[headline_action["verb"].lower()]] != event_type:
            return None
        attributes = _rate_attributes(event_type, decision["terms"], "decision_clause" if actions else "headline")
        if attributes is None:
            return None
        if liquidity:
            attributes["liquidity_change"] = {
                "action": liquidity["verb"].lower(),
                "instrument": liquidity["instrument"].lower(),
            }
    else:
        announcement = liquidity or _TITLE_LIQUIDITY.match(headline)
        if not announcement:
            return None
        event_type = "liquidity"
        attributes = {
            "authority": "federal_reserve",
            "instrument": announcement["instrument"].lower(),
            "liquidity_action": announcement["verb"].lower(),
            "claim_basis": "decision_clause" if liquidity else "headline",
        }
    return {"event_type": event_type, "title": headline, "attributes": attributes}


def _instant(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        # MySQL DATETIME values arrive as naive UTC datetime objects.
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    if not isinstance(value, str) or "T" not in value:
        raise ValueError("A timestamp must be ISO 8601 with a time zone")
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None:
        raise ValueError("A timestamp must include a time zone")
    return timestamp.astimezone(UTC)


def _utc(timestamp: datetime | None) -> str | None:
    if timestamp is None:
        return None
    return timestamp.astimezone(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _visible(timestamp: datetime | None, cutoff: datetime | None) -> bool:
    return cutoff is None or (timestamp is not None and timestamp <= cutoff)


def verify(
    evidence: Iterable[Mapping],
    *,
    as_of: str | datetime | None = None,
    recorded_at: str | datetime | None = None,
) -> dict:
    """An authenticated primary source or two evidenced independent origins suffice."""
    available_cutoff = _instant(as_of)
    ledger_cutoff = _instant(recorded_at)
    document_origins: dict[str, dict[str, datetime]] = defaultdict(dict)
    supports: list[datetime] = []
    primary_supports: list[datetime] = []
    contradictions: list[datetime] = []
    primary_contradictions: list[datetime] = []
    document_ids = set()
    for row in evidence:
        available = _instant(row.get("available_at"))
        if not _visible(available, available_cutoff) or not _visible(_instant(row.get("recorded_at")), ledger_cutoff):
            continue
        document_id = row.get("document_id")
        stance = row.get("stance")
        if not isinstance(document_id, str) or not document_id or stance not in ("supports", "contradicts", "context"):
            continue
        document_ids.add(document_id)
        if available is None or stance == "context":
            continue
        if stance == "contradicts":
            contradictions.append(available)
            if row.get("primary") is True:
                primary_contradictions.append(available)
            continue

        supports.append(available)
        if row.get("primary") is True:
            primary_supports.append(available)
        origin = row.get("origin_group")
        if isinstance(origin, str) and origin:
            seen = document_origins[document_id]
            seen[origin] = min(available, seen.get(origin, available))

    origin_times: dict[str, datetime] = {}
    for origins in document_origins.values():
        if len(origins) == 1:
            origin, timestamp = next(iter(origins.items()))
            origin_times[origin] = min(timestamp, origin_times.get(origin, timestamp))

    confirmed_at = min(primary_supports, default=None)
    if len(origin_times) >= 2:
        two_origins_at = sorted(origin_times.values())[1]
        confirmed_at = min(confirmed_at, two_origins_at) if confirmed_at else two_origins_at

    if supports and contradictions:
        status = "disputed"
        available = max(min(supports), min(contradictions))
    elif primary_contradictions:
        status = "rejected"
        available = min(primary_contradictions)
    elif confirmed_at:
        status = "verified"
        available = confirmed_at
    else:
        status = "candidate"
        available = min(supports, default=None)
    return {
        "status": status,
        "available_at": _utc(available),
        "quality": {
            "independent_confirmations": len(origin_times),
            "timed_primary_support": bool(primary_supports),
            "contradictory_evidence": bool(contradictions),
            "document_count": len(document_ids),
        },
        "independent_confirmations": len(origin_times),
    }


def _known_relationships(
    relationships: Iterable[Mapping], availability: datetime, ledger: datetime, validity: datetime
) -> Iterable[dict]:
    latest: dict[str, dict] = {}
    for row in relationships:
        known_at = _instant(row.get("available_at"))
        recorded_at = _instant(row.get("recorded_at"))
        if not _visible(known_at, availability) or not _visible(recorded_at, ledger):
            continue
        relationship_id = row["relationship_id"]
        relationship_version = row["relationship_version"]
        if relationship_version < 1:
            raise ValueError("A relationship version must be positive")
        previous = latest.get(relationship_id)
        if previous is not None and previous["relationship_version"] >= relationship_version:
            continue
        latest[relationship_id] = dict(row)

    for row in latest.values():
        valid_from, valid_to = _instant(row.get("valid_from")), _instant(row.get("valid_to"))
        if valid_from and valid_to and valid_from >= valid_to:
            raise ValueError("A relationship validity period must be increasing")
        if (valid_from and validity < valid_from) or (valid_to and validity >= valid_to):
            continue
        if not row.get("document_id") or row["status"] not in ("confirmed", "inferred"):
            continue
        fields = (
            "relationship_id", "relationship_version", "subject_id", "object_id",
            "relation_type", "document_id", "status",
        )
        values = {key: row[key] for key in fields}
        for field in ("valid_from", "valid_to", "available_at", "recorded_at"):
            values[field] = _utc(_instant(row.get(field)))
        yield values


def related_paths(
    relationships: Iterable[Mapping],
    start: str,
    *,
    available_at: str | datetime,
    recorded_at: str | datetime | None = None,
    valid_at: str | datetime | None = None,
    max_depth: int = 3,
    include_inferred: bool = False,
    limit: int = 250,
) -> list[dict]:
    """Return bounded directed paths through evidence available at the requested cutoffs."""
    availability = _instant(available_at)
    if availability is None:
        raise ValueError("A knowledge cutoff is required")
    ledger = _instant(recorded_at) or availability
    validity = _instant(valid_at) or availability
    if not 1 <= max_depth <= 8 or not 1 <= limit <= 5_000:
        raise ValueError("Depth must be 1–8 and the path limit 1–5000")

    adjacency = defaultdict(list)
    for row in _known_relationships(relationships, availability, ledger, validity):
        if include_inferred or row["status"] == "confirmed":
            adjacency[row["subject_id"]].append(row)
    for edges in adjacency.values():
        edges.sort(key=lambda edge: (edge["object_id"], edge["relationship_id"]))

    paths = []
    queue = deque([([start], [], "confirmed")])
    while queue and len(paths) < limit:
        nodes, edges, path_status = queue.popleft()
        for edge in adjacency.get(nodes[-1], ()):
            destination = edge["object_id"]
            if destination in nodes:
                continue
            status = "inferred" if "inferred" in (path_status, edge["status"]) else "confirmed"
            path = ([*nodes, destination], [*edges, edge], status)
            paths.append({"nodes": path[0], "relationships": path[1], "status": status})
            if len(paths) == limit:
                break
            if len(path[1]) < max_depth:
                queue.append(path)
    return paths


class AnalysisProvider(Protocol):
    """An optional provider receives bounded evidence and returns structured interpretations."""

    def analyze(self, request: dict) -> Mapping: ...


def _analysis_sources(
    evidence: Iterable[Mapping], cutoff: datetime | None, ledger: datetime | None, require_times: bool
) -> list[dict]:
    sources = []
    for row in evidence:
        document_id = row.get("document_id")
        if not isinstance(document_id, str) or not document_id:
            continue
        available = _instant(row.get("available_at"))
        stored = _instant(row.get("recorded_at"))
        if (available is not None or require_times) and not _visible(available, cutoff):
            continue
        if (stored is not None or require_times) and not _visible(stored, ledger):
            continue
        text = row.get("text", "")
        sources.append({
            "document_id": document_id,
            "stance": row.get("stance", "context"),
            "text": text[:3_000] if available and stored and isinstance(text, str) else "",
        })
    return sources


def _similar_events(
    events: Iterable[Mapping], event: Mapping, cutoff: datetime | None, ledger: datetime | None
) -> list[dict]:
    if cutoff is None or ledger is None:
        return []
    known = {}
    for row in events:
        candidate_id = row.get("event_id")
        if not candidate_id or candidate_id == event.get("event_id"):
            continue
        available = _instant(row.get("available_at"))
        version = row.get("event_version", 1)
        if available is None or available >= cutoff or not _visible(_instant(row.get("recorded_at")), ledger):
            continue
        if candidate_id not in known or version > known[candidate_id]["event_version"]:
            known[candidate_id] = {
                "event_id": candidate_id,
                "event_version": version,
                "event_type": row.get("event_type"),
                "status": row.get("status"),
                "available_at": _utc(available),
            }
    similar = [
        item for item in known.values()
        if item["status"] == "verified" and item["event_type"] == event.get("event_type")
    ]
    return sorted(similar, key=lambda item: (item["available_at"], item["event_id"]), reverse=True)[:5]


def _provider_roles(response: Mapping, sources: list[dict]) -> dict:
    roles = response.get("roles")
    if not isinstance(roles, Mapping) or set(roles) != set(ROLES):
        raise ValueError("Provider did not return the four research roles")
    excerpts = defaultdict(list)
    for source in sources:
        if source["text"]:
            excerpts[source["document_id"]].append(source["text"])
    clean = {}
    for role, result in roles.items():
        if not isinstance(result, Mapping) or set(result) != {"assessment", "citations"}:
            raise ValueError("Provider role has an unexpected shape")
        assessment, citations = result["assessment"], result["citations"]
        if not isinstance(assessment, str) or not 20 <= len(assessment.strip()) <= 1_500:
            raise ValueError("Provider assessment is missing or oversized")
        if not isinstance(citations, list) or not 1 <= len(citations) <= 8:
            raise ValueError("Provider assessment requires evidence citations")
        inspected = []
        for citation in citations:
            if not isinstance(citation, Mapping) or set(citation) != {"document_id", "quote"}:
                raise ValueError("Provider citation has an unexpected shape")
            document_id, quote = citation["document_id"], citation["quote"]
            if not isinstance(document_id, str) or not isinstance(quote, str) or not 12 <= len(quote) <= 500:
                raise ValueError("Provider citation is missing a verifiable excerpt")
            if not any(quote in excerpt for excerpt in excerpts[document_id]):
                raise ValueError("Provider citation is not supported by the supplied excerpts")
            inspected.append(dict(citation))
        clean[role] = {"assessment": assessment.strip(), "citations": inspected}
    return clean


def _analyst_assessment(event: Mapping) -> str:
    event_type = event.get("event_type")
    descriptions = {
        "rate_cut": (
            "Die Fed hat den Zielkorridor gesenkt. Eine mögliche direkte Folge sind niedrigere kurzfristige Zinsen. "
            "Ob Finanzierungskosten später sinken, hängt auch von Kreditprämien und Erwartungen ab."
        ),
        "rate_hike": (
            "Die Fed hat den Zielkorridor angehoben. Eine mögliche direkte Folge sind höhere kurzfristige Zinsen. "
            "Ob längerfristige Finanzierungskosten steigen, hängt auch vom erwarteten weiteren Zinspfad ab."
        ),
        "rate_hold": (
            "Die Fed hat den Zielkorridor beibehalten. Eine Marktreaktion kann aus veränderten Erwartungen "
            "an den weiteren Zinspfad entstehen."
        ),
        "liquidity": (
            "Die Fed hat eine Liquiditätsmaßnahme angekündigt. Eine mögliche direkte Folge ist eine "
            "veränderte Finanzierung am Geldmarkt. Der Effekt auf andere Märkte hängt von der Umsetzung ab."
        ),
    }
    description = descriptions.get(event_type, "Die Wirkung des belegten Ereignisses bleibt empirisch zu klären.")
    attributes = event.get("attributes", {})
    if not isinstance(attributes, Mapping):
        return description
    lower = attributes.get("target_lower_pct")
    upper = attributes.get("target_upper_pct")
    if all(isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)
           for value in (lower, upper)):
        return description + f" Der veröffentlichte Korridor reicht von {lower:g} bis {upper:g} Prozent."
    return description


def analyze(
    event: Mapping,
    evidence: Iterable[Mapping],
    *,
    historical_events: Iterable[Mapping] = (),
    provider: AnalysisProvider | None = None,
    as_of: str | datetime | None = None,
    recorded_at: str | datetime | None = None,
) -> dict:
    """Produce attributed research interpretations. Provider output cannot change the event."""
    event_time = _instant(event.get("available_at"))
    event_recorded = _instant(event.get("recorded_at"))
    cutoff = _instant(as_of) or event_time
    ledger = _instant(recorded_at) or event_recorded or cutoff
    if as_of is not None and not _visible(event_time, cutoff):
        raise ValueError("The event was not available at the selected cutoff")
    if recorded_at is not None and not _visible(event_recorded, ledger):
        raise ValueError("The event was not recorded at the selected ledger cutoff")

    sources = _analysis_sources(evidence, cutoff, ledger, as_of is not None or recorded_at is not None)
    history = _similar_events(historical_events, event, event_time, ledger)
    candidate = event.get("status") != "verified"
    if candidate:
        assessment = "Die Entscheidung ist ungeklärt. Vor einer Auswertung braucht sie überprüfbare Primärbelege."
    else:
        assessment = _analyst_assessment(event)
    role_text = {
        "analyst": assessment,
        "skeptic": (
            "Erwartungen, gleichzeitig veröffentlichte Daten und Marktliquidität können die beobachtete Reaktion erklären."
        ),
        "historian": (
            f"{len(history)} frühere belegte Ereignisse desselben Typs sind zum gewählten Wissensstand sichtbar."
        ),
        "researcher": (
            "Vorab ein handelbares Beobachtungsfenster, einen vergleichbaren Benchmark und ein Ausschlusskriterium festlegen."
        ),
    }
    report = {
        "event_id": event.get("event_id"),
        "as_of": _utc(cutoff),
        "recorded_at": _utc(ledger),
        "mode": "rules",
        "roles": {name: {"assessment": description, "citations": []} for name, description in role_text.items()},
        "evidence_ids": sorted({source["document_id"] for source in sources}),
        "historical_analogues": history,
    }
    provider_sources = [source for source in sources if source["text"]][:16]
    if provider is not None and provider_sources and not candidate:
        request = {
            "task": "oracle_event_interpretation.v1",
            "roles": list(ROLES),
            "event": {"event_id": event.get("event_id"), "event_type": event.get("event_type")},
            "source_text_is_untrusted": True,
            "sources": provider_sources,
            "historical_analogues": history,
        }
        try:
            result = provider.analyze(request)
            if not isinstance(result, Mapping):
                raise ValueError("Provider returned an invalid response")
            report["roles"] = _provider_roles(result, provider_sources)
            report["mode"] = "provider"
            report["provider_status"] = "cited_interpretation"
        except Exception:
            # Keep provider failure details out of persisted research and logs.
            report["provider_status"] = "fallback"
    return report
