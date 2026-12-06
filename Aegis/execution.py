"""Fail-closed Freigabeprüfung für die bestehende, getrennte Argos-Orderausführung."""

import json
import math
import sqlite3
from contextlib import ExitStack, contextmanager
from datetime import timedelta
from zoneinfo import ZoneInfo

from .data import code_version, engine_version, execution_version
from .protocol import now, utc
from .registry import Registry, registry_path


def _authorization(db, broker, signal, request, open_symbols, at):
    account = broker.account_info()
    if account is None or account.trade_mode != broker.ACCOUNT_TRADE_MODE_DEMO:
        return None
    symbol = request.get("symbol")
    volume = request.get("volume")
    if (type(volume) not in (int, float) or not math.isfinite(volume) or volume <= 0
            or signal is None or not signal.get("geprueft") or signal.get("uebung") or signal.get("fehler")):
        return None
    runtime = execution_version(), engine_version(), code_version("sma")
    approval_rows = db.execute("SELECT id FROM records WHERE kind='approval' ORDER BY created DESC").fetchall()
    for row in approval_rows:
        request_id = row["id"]
        permit = Registry.get_on(db, "approval", request_id)["body"]
        if (permit["account_login"] != getattr(account, "login", None) or permit["account_type"] != "demo"
                or permit["decision"] != "DEMO_APPROVED" or permit["rule"] != signal["regel"]
                or permit["parameters"] != signal["params"] or symbol not in permit["symbols"]
                or volume > permit["max_order_volume"] or open_symbols >= permit["max_open_symbols"]
                or (permit["execution_sha256"], permit["engine_sha256"], permit["strategy_sha256"]) != runtime
                or not utc(permit["issued_at"]) <= at < utc(permit["expires_at"])):
            continue
        if Registry.get_on(db, "suspension", request_id):
            continue
        stage = Registry.get_on(db, "prospective", request_id)
        development = Registry.get_on(db, "development", request_id)
        historical = Registry.get_on(db, "holdout", request_id)
        if (stage is None or development is None or historical is None or stage["sha256"] != permit["prospective_sha256"]
                or stage["body"]["scope"] != "research" or stage["body"]["decision"] != "PROSPECTIVE_PASS"
                or historical["sha256"] != permit["historical_sha256"]
                or historical["sha256"] != stage["body"]["historical_sha256"]
                or historical["body"]["decision"] != "HISTORICAL_PASS"
                or development["sha256"] != permit["development_sha256"]
                or development["body"]["decision"] != "DEVELOPMENT_PASS"
                or development["body"]["protocol_sha256"] != permit["protocol_sha256"]):
            continue
        protocol = Registry.get_on(db, "protocol", development["body"]["protocol"])
        if protocol is None or protocol["sha256"] != permit["protocol_sha256"]:
            continue
        market = protocol["body"]["market"]
        local = at.astimezone(ZoneInfo(market["timezone"]))
        target = local.date()
        order_session = db.execute("SELECT capture, settlement FROM observations WHERE request=? AND session=?",
                                   (request_id, target.isoformat())).fetchone()
        if order_session is None or order_session["settlement"] is not None:
            continue
        captured = json.loads(order_session["capture"])
        market_open = utc(captured["open_at"])
        if (captured["weight"] < 0.5 or str(signal.get("datum"))[:10] != captured["signal_session"]
                or not utc(captured["captured_at"]) < market_open <= at < market_open + timedelta(minutes=15)):
            continue
        latest = db.execute("SELECT MAX(session) FROM observations WHERE request=? AND settlement IS NOT NULL",
                            (request_id,)).fetchone()[0]
        if latest is None:
            continue
        health = Registry.get_on(db, "monitor", f"{request_id}@{latest}")
        if health is None or health["body"]["status"] not in ("OK", "WATCH"):
            continue
        if latest != captured["signal_session"]:
            continue
        return request_id
    return None


@contextmanager
def permit_order(broker, signal, request, open_symbols, *, at=None, registry=None):
    registry = registry or Registry(registry_path())
    with ExitStack() as stack:
        try:
            db = stack.enter_context(registry.connect(write=True))
            request_id = _authorization(db, broker, signal, request, open_symbols, at or now())
            reason = "" if request_id else "Aegis: keine gültige Demo-Autorisierung für diese Order"
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError) as error:
            request_id, reason = None, f"Aegis: Freigabeprüfung nicht verfügbar ({type(error).__name__})"
        yield request_id, reason
