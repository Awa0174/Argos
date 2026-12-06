"""Queries over a published, read-only study projection."""

from datetime import datetime


def _when(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Der Zeitstempel benötigt eine Zeitzone.")
    return timestamp


def query_projection(run, section, *, as_of=None, limit=30, before=None):
    """Return bounded result views. A history cursor is the earliest returned session."""
    if not 1 <= limit <= 500:
        raise ValueError("Das Abfragelimit liegt zwischen 1 und 500.")
    if run.get("partition") not in {"fixture", "development"} or not run.get("run_ref"):
        raise ValueError("Eine veröffentlichte Chronos-Studienprojektion ist erforderlich.")
    study = run.get("study_result") or {}
    base = {key: run.get(key) for key in ("partition", "run_ref", "report_ref", "status", "outcome")}
    if section == "summary":
        if as_of is not None or before is not None:
            raise ValueError("Die Zusammenfassung beschreibt den vollständigen publizierten Lauf.")
        return {**base, "study_id": run.get("study_id"), "validation": run.get("validation", []),
                "dataset": study.get("dataset"), "arms": study.get("arms"), "primary": study.get("primary"),
                "limitations": study.get("limitations", [])}
    if section not in {"current", "history", "models"}:
        raise ValueError("Unbekannte Chronos-Ansicht.")
    if section != "history" and before is not None:
        raise ValueError("Der Cursor ist nur für die Historienansicht verfügbar.")
    cutoff = _when(as_of) if as_of else None
    states = [row for row in study.get("states", []) if (cutoff is None or _when(row["inferred_at"]) <= cutoff)
              and (before is None or row["session_id"] < before)]
    if section == "current":
        return {**base, "state": states[-1] if states else None}
    if section == "models":
        ids = {row["model_id"] for row in states}
        return {**base, "models": [row for row in study.get("models", []) if row["model_id"] in ids]}
    selected = states[-limit:]
    return {**base, "states": selected, "before": selected[0]["session_id"] if len(states) > limit else None}
