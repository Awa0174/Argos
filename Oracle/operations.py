from __future__ import annotations

import json
from datetime import datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from .common import db_time, json_bytes, require_id, rows_for_json, utc_now
from .ingestion import SOURCES, Collector
from .storage import Database, one, rows

LIMIT_CENTS = 5000


def local_time(point: datetime) -> datetime:
    return point.astimezone(ZoneInfo("Europe/Berlin"))


def _cost_status(cursor, month: str) -> dict:
    row = one(
        cursor, "SELECT COALESCE(SUM(CASE WHEN terminal.kind='settle' THEN terminal.euro_cents "
        "WHEN terminal.kind='release' THEN 0 ELSE reservation.euro_cents END),0) AS committed "
        "FROM cost_logs AS reservation LEFT JOIN cost_logs AS terminal ON terminal.terminal_charge_id=reservation.charge_id "
        "WHERE reservation.kind='reserve' AND reservation.billing_month=%s", (month,),
    )
    return {"billing_month": month, "committed_cents": int(row["committed"]), "limit_cents": LIMIT_CENTS}


def budget_status(db: Database, point: datetime | None = None) -> dict:
    with db.transaction() as cursor:
        return _cost_status(cursor, local_time(point or utc_now()).strftime("%Y-%m"))


def reserve(db: Database, charge: str, provider: str, cents: int) -> dict:
    require_id(charge)
    if not provider.strip() or type(cents) is not int or not 1 <= cents <= LIMIT_CENTS:
        raise ValueError("Eine Reservierung braucht einen Anbieter und einen Betrag von 1 bis 5.000 Cent.")
    now = utc_now()
    month = local_time(now).strftime("%Y-%m")
    with db.transaction(lock="budget") as cursor:
        previous = one(
            cursor, "SELECT provider,euro_cents,billing_month FROM cost_logs WHERE charge_id=%s AND kind='reserve'", (charge,),
        )
        if previous:
            if previous["provider"] != provider or previous["euro_cents"] != cents:
                raise ValueError("Die Kostenkennung gehört zu einer anderen Reservierung.")
            return _cost_status(cursor, previous["billing_month"])
        balance = _cost_status(cursor, month)
        if balance["committed_cents"] + cents > LIMIT_CENTS:
            raise ValueError("Das monatliche Oracle-Budget von 50 EUR ist ausgeschöpft.")
        cursor.execute(
            "INSERT INTO cost_logs (entry_id,charge_id,billing_month,provider,kind,euro_cents,recorded_at) "
            "VALUES (%s,%s,%s,%s,'reserve',%s,%s)",
            ("cost-" + uuid4().hex, charge, month, provider, cents, db_time(now)),
        )
        return _cost_status(cursor, month)


def close_charge(db: Database, charge: str, cents: int | None = None) -> dict:
    require_id(charge)
    if cents is not None and (type(cents) is not int or cents < 0):
        raise ValueError("Der Abrechnungsbetrag muss mindestens null sein.")
    kind = "release" if cents is None else "settle"
    amount = 0 if cents is None else cents
    with db.transaction(lock="budget") as cursor:
        original = one(cursor, "SELECT billing_month,provider,euro_cents FROM cost_logs WHERE charge_id=%s AND kind='reserve'", (charge,))
        if not original or amount > original["euro_cents"]:
            raise ValueError("Die Reservierung fehlt oder deckt den Betrag nicht.")
        previous = one(cursor, "SELECT kind,euro_cents FROM cost_logs WHERE terminal_charge_id=%s", (charge,))
        if previous and (previous["kind"] != kind or previous["euro_cents"] != amount):
            raise ValueError("Die Reservierung ist bereits abgeschlossen.")
        month = original["billing_month"]
        if not previous:
            cursor.execute(
                "INSERT INTO cost_logs (entry_id,charge_id,billing_month,provider,kind,euro_cents,recorded_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                ("cost-" + uuid4().hex, charge, month, original["provider"], kind, amount, db_time(utc_now())),
            )
        return _cost_status(cursor, month)


LATEST_EVENTS = (
    "SELECT e.* FROM events AS e JOIN (SELECT event_id,MAX(event_version) AS event_version FROM events "
    "GROUP BY event_id) AS latest USING (event_id,event_version)"
)


def shadow_collect(db: Database) -> int:
    now = db_time(utc_now())
    with db.transaction(lock="shadow") as cursor:
        cursor.execute(
            "INSERT INTO shadow_observations (hypothesis_id,event_id,event_version,observed_at) "
            "SELECT h.hypothesis_id,e.event_id,e.event_version,%s FROM hypotheses AS h "
            "JOIN hypothesis_locks AS l USING (hypothesis_id) JOIN (" + LATEST_EVENTS + ") AS e "
            "ON e.event_type=JSON_UNQUOTE(JSON_EXTRACT(h.design_json,'$.event_selection.event_type')) "
            "AND e.taxonomy_version=JSON_UNQUOTE(JSON_EXTRACT(h.design_json,'$.event_selection.taxonomy_version')) "
            "WHERE e.status='verified' AND e.available_at<=%s AND e.recorded_at<=%s "
            "AND EXISTS (SELECT 1 FROM event_evidence AS v JOIN raw_documents AS d USING (document_id) "
            "WHERE v.event_id=e.event_id AND v.event_version=e.event_version "
            "AND v.stance='supports' AND d.first_seen_at>l.locked_at AND d.recorded_at<=%s) "
            "ON DUPLICATE KEY UPDATE observed_at=shadow_observations.observed_at",
            (now, now, now, now),
        )
        return cursor.rowcount


def shadow_entries(db: Database) -> list:
    with db.transaction() as cursor:
        return rows_for_json(rows(cursor, "SELECT * FROM shadow_observations ORDER BY observed_at DESC"))


def state(db: Database) -> dict:
    with db.transaction() as cursor:
        receipts = rows(
            cursor, "SELECT DISTINCT s.source_id,s.name,"
            "(SELECT f.status FROM source_fetches AS f WHERE f.source_id=s.source_id ORDER BY f.fetched_at DESC,f.fetch_id DESC LIMIT 1) AS status,"
            "(SELECT f.fetched_at FROM source_fetches AS f WHERE f.source_id=s.source_id ORDER BY f.fetched_at DESC,f.fetch_id DESC LIMIT 1) AS fetched_at "
            "FROM sources AS s ORDER BY s.source_id",
        )
        receipts_by_id = {receipt["source_id"]: receipt for receipt in receipts}
        sources = [receipts_by_id.get(key, {"source_id": key, "name": value[0], "status": "pending"}) for key, value in SOURCES.items()]
        events = rows(cursor, LATEST_EVENTS + " ORDER BY recorded_at DESC,event_id LIMIT 250")
        for event in events:
            event["attributes"] = json.loads(event.pop("attributes_json"))
        hypotheses = rows(
            cursor, "SELECT h.hypothesis_id,h.family_id,h.registered_at,"
            "JSON_UNQUOTE(JSON_EXTRACT(h.design_json,'$.question')) AS question,(l.hypothesis_id IS NOT NULL) AS locked "
            "FROM hypotheses h LEFT JOIN hypothesis_locks l USING (hypothesis_id) ORDER BY h.registered_at DESC LIMIT 150",
        )
        for hypothesis in hypotheses:
            hypothesis["locked"] = bool(hypothesis["locked"])
        results = rows(cursor, "SELECT result_json FROM validation_results ORDER BY recorded_at DESC,result_version DESC LIMIT 150")
        reports = rows(cursor, "SELECT report_json FROM reports ORDER BY period_start DESC,report_kind LIMIT 14")
        entities = rows(cursor, "SELECT entity_id,kind,label FROM entities ORDER BY entity_id LIMIT 400")
        relationships = rows(
            cursor, "SELECT e.* FROM relationships AS e JOIN "
            "(SELECT relationship_id,MAX(relationship_version) AS relationship_version FROM relationships GROUP BY relationship_id) AS l "
            "USING (relationship_id,relationship_version) ORDER BY relationship_id LIMIT 400",
        )
        logs = rows(cursor, "SELECT recorded_at,component,level,message FROM system_logs ORDER BY log_id DESC LIMIT 100")
        version = one(cursor, "SELECT MAX(schema_version) AS version FROM schema_migrations")["version"]
        costs = _cost_status(cursor, local_time(utc_now()).strftime("%Y-%m"))
        shadow = one(cursor, "SELECT COUNT(*) AS count FROM shadow_observations")["count"]
    return rows_for_json({
        "generated_at": utc_now(), "demo": db.settings.demo, "sources": sources, "events": events, "entities": entities,
        "hypotheses": hypotheses, "results": [json.loads(row["result_json"]) for row in results],
        "relationships": relationships, "costs": costs, "logs": logs, "reports": [json.loads(row["report_json"]) for row in reports],
        "health": {"db": True, "schema_version": version, "shadow_observations": shadow},
    })


def write_report(db: Database, kind: str, now: datetime | None = None) -> dict:
    point = now or utc_now()
    day = local_time(point).date()
    if kind not in {"daily", "weekly"}:
        raise ValueError("Unbekannter Berichtstyp.")
    period = day - timedelta(days=day.weekday()) if kind == "weekly" else day
    snapshot = state(db)
    bounds = (db_time(datetime.combine(period, time(0), ZoneInfo("Europe/Berlin"))), db_time(point))
    with db.transaction(lock=f"report-{kind}-{period}") as cursor:
        previous = one(cursor, "SELECT report_json FROM reports WHERE report_kind=%s AND period_start=%s", (kind, period))
        if previous:
            return json.loads(previous["report_json"])
        events = one(cursor, "SELECT COUNT(*) AS n FROM events WHERE event_version=1 AND recorded_at BETWEEN %s AND %s", bounds)["n"]
        hypotheses = one(cursor, "SELECT COUNT(*) AS n FROM hypotheses WHERE registered_at BETWEEN %s AND %s", bounds)["n"]
        shadow = one(cursor, "SELECT COUNT(*) AS n FROM shadow_observations WHERE observed_at BETWEEN %s AND %s", bounds)["n"]
        outcomes = dict.fromkeys(("blocked", "error", "inconclusive", "not_supported", "supported"), 0)
        outcomes.update({row["outcome"]: row["n"] for row in rows(
            cursor, "SELECT outcome,COUNT(*) AS n FROM validation_results WHERE recorded_at BETWEEN %s AND %s GROUP BY outcome", bounds,
        )})
        report = {
            "kind": kind, "period_start": period.isoformat(), "generated_at": snapshot["generated_at"], "demo": db.settings.demo,
            "sources": snapshot["sources"], "costs": snapshot["costs"], "shadow_observations": shadow,
            "events": events, "hypotheses": hypotheses, "outcomes": outcomes,
        }
        cursor.execute(
            "INSERT INTO reports (report_kind,period_start,recorded_at,report_json) VALUES (%s,%s,%s,%s)",
            (kind, period, db_time(point), json_bytes(report).decode()),
        )
    return report


def collect_once(db: Database, *, fed: bool, series: list[str], key: str | None, start, collector=None) -> dict:
    service = collector or Collector(db)
    results = []
    if fed:
        results.append(service.collect_fed())
    if series:
        if not key:
            db.log("fred", "warning", "FRED-Abruf wartet auf einen API-Key.")
            results.extend({"series": name, "status": "unconfigured"} for name in series)
        else:
            results.extend(service.collect_fred(name, key, start) for name in series)
    recorded = shadow_collect(db)
    db.log("collector", "info", f"{len(results)} Quellläufe, {recorded} neue Shadow-Beobachtungen.")
    return {"sources": results, "shadow_observations": recorded}


def periodic_reports(db: Database, now: datetime | None = None) -> list:
    point = now or utc_now()
    local = local_time(point)
    reports = []
    if local.hour >= 23:
        reports.append(write_report(db, "daily", point))
    if local.weekday() == 4 and local.hour >= 18:
        reports.append(write_report(db, "weekly", point))
    return reports
