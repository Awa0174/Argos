from __future__ import annotations

from datetime import date, timedelta
from xml.sax.saxutils import escape

from .common import json_bytes, sha256

DEMO_URL = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20200102a.htm"


def fed_fixture(*, link: str = DEMO_URL, revised: bool = False) -> bytes:
    target_range = "4 to 4-1/4 percent" if revised else "4-1/4 to 4-1/2 percent"
    text = "The Committee decided to maintain the target range for the federal funds rate at " + target_range + "."
    return (
        '<rss version="2.0"><channel><title>Synthetic fixture</title>'
        f'<item><title>Federal Reserve issues FOMC statement</title><link>{escape(link)}</link>'
        f'<description>{escape(text)}</description><pubDate>Thu, 02 Jan 2020 18:00:00 GMT</pubDate>'
        '</item></channel></rss>'
    ).encode()


def fred_fixture() -> bytes:
    return json_bytes({
        "count": 2, "observations": [
            {"date": "2020-01-01", "realtime_start": "2020-02-01", "realtime_end": "2020-02-29", "value": "4.2"},
            {"date": "2020-01-01", "realtime_start": "2020-03-01", "realtime_end": "9999-12-31", "value": "4.5"},
        ],
    })


def demo_case(event_id: str | None = None) -> tuple[dict, dict, dict]:
    beginning = date(2020, 1, 1)
    weekdays = [day for offset in range(260) if (day := beginning + timedelta(days=offset)).weekday() < 5]
    sessions = [day.isoformat() for day in weekdays]
    starts = list(range(33, len(sessions) - 4, 12))
    target = {}
    price = 100.0
    for index, session in enumerate(sessions):
        if index - 1 in starts:
            price *= 1.012 + (index % 5) * 0.0007
        target[session] = price
    events = [{
        "event_id": f"synthetic-{index}", "event_type": "rate_hold",
        "available_at": f"{sessions[index - 1]}T16:00:00.000000Z", "entry_session": sessions[index],
    } for index in starts]
    end = (weekdays[-1] + timedelta(days=1)).isoformat()
    artifacts = {
        "demo-universe": {"targets": ["target"], "benchmark": "market"},
        "demo-costs": {"cost_bps": 5},
        "demo-capital": {"allocation": "one_position_no_leverage"},
        "demo-method": {
            "out_of_sample_start": sessions[25], "resamples": 199, "family_size": 3, "expected_event_sd_bps": 2,
            "complete_trial_ledger": True, "trial_sharpes": [0.0], "effective_trials": 1,
        },
    }

    def ref(key):
        return {"artifact_id": key, "sha256": sha256(json_bytes(artifacts[key]))}

    hypothesis = {
        "record_type": "hypothesis", "contract_version": 1, "hypothesis_id": "oracle-demo-h1", "family_id": "oracle-demo",
        "registered_at": "2019-12-01T10:00:00.000000Z", "question": "Erkennt die Prüfkette den eingebauten Effekt im Testdatensatz?",
        "rationale": "Der synthetische Datensatz enthält nach festgelegten Ereignissen eine bekannte Kursreaktion.",
        "counterarguments": ["Der künstlich erzeugte Effekt hat keine Aussagekraft für reale Märkte."],
        "event_selection": {"event_type": "rate_hold", "taxonomy_version": "fomc-v1",
                            "selection_rule": "Synthetische Ereignisse mit vorab definiertem Abstand.", "expectation_basis": "no_expectation"},
        "universe": ref("demo-universe"), "benchmark": "market",
        "prediction": {"metric": "benchmark_excess_return", "direction": "positive",
                       "horizon_sessions": 2, "minimum_net_effect": 10, "effect_unit": "bps"},
        "simulation": {"entry_rule": "next_eligible_close", "exit_rule": "horizon_close", "calendar": "demo-utc",
                       "cost_model": ref("demo-costs"), "capital_rule": ref("demo-capital")},
        "data_requirements": ["synthetic_closes", "synthetic_events"],
        "validation": {"development_window": {"start": sessions[0], "end_exclusive": end}, "holdout_start": end,
                       "alpha": 0.05, "target_power": 0.8, "minimum_independent_events": 5, "method_plan": ref("demo-method"),
                       "rejection_criteria": "Die abgegrenzte Studienphase erreicht den erwarteten Mindestnettovorteil und die Kontrollprüfungen nicht."},
        "live_trading": False,
    }
    if event_id:
        hypothesis["supporting_events"] = [{"event_id": event_id, "event_version": 1}]
    dataset = {"sessions": sessions, "closes": {"target": target, "market": dict.fromkeys(sessions, 100.0)},
               "target": "target", "events": events}
    return hypothesis, dataset, artifacts
