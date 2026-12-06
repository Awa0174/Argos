"""Geschützte Holdout-Auswertung, prospektive Beobachtung und Freigabezustand."""

import datetime as dt
import json
from pathlib import Path

import pandas as pd

import validierung as argos

from .data import code_version, engine_version, execution_version, market_data, partition_file, read_calendar
from .protocol import canonical, integer, key, now, number, sha256, utc
from .registry import identity
from .statistics import Insufficient, net_effect, tail_risk
from .validation import METHODS
from .verification import compare_execution


def configure(registry, development, restricted, calendar, worker, reviewer):
    development, restricted, calendar = map(lambda value: Path(value).resolve(), (development, restricted, calendar))
    if (development == restricted or development.is_relative_to(restricted) or restricted.is_relative_to(development)
            or calendar.is_relative_to(restricted) or registry.path.is_relative_to(restricted)):
        raise ValueError("Entwicklungsdaten, geschützte Daten, Kalender und Register brauchen getrennte Zugriffspfade")
    if not worker or not reviewer:
        raise ValueError("Worker und Prüfer benötigen Betriebssystem-Identitäten")
    return registry.put("site", "paths-v1", {"development": str(development), "restricted": str(restricted),
                                             "calendar": str(calendar), "worker": worker, "reviewer": reviewer})["body"]


def paths(registry):
    return registry.require("site", "paths-v1")["body"]


def _protocol(registry, request):
    registered = registry.require("request", key(request))["body"]
    protocol = registry.require("protocol", registered["protocol"])
    if protocol["sha256"] != registered["sha256"]:
        raise ValueError("Registrierung und Protokollhash widersprechen sich")
    return protocol["body"]


def _assert_current(protocol, report):
    if (protocol["strategy"]["code_sha256"] != code_version(protocol["strategy"]["method"])
            or report["engine_sha256"] != engine_version() or report["execution_sha256"] != execution_version()):
        raise ValueError("Registrierte Strategie, Aegis-Kern oder Orderpfad wurden seit der Entwicklung geändert")


def _development(registry, request):
    p = _protocol(registry, request)
    record = registry.require("development", request)
    if p["purpose"] != "confirmatory" or record["body"]["decision"] != "DEVELOPMENT_PASS":
        raise ValueError("Bestätigender Entwicklungsabschluss fehlt")
    _assert_current(p, record["body"])
    return p, record


def authorize_holdout(registry, request):
    p, development = _development(registry, request)
    config = paths(registry)
    actor = identity()
    if actor != config["reviewer"] or (p["scope"] == "research" and config["worker"] == config["reviewer"]):
        raise ValueError("Holdout-Genehmigung erfordert den eingetragenen Prüfer und getrennte Identitäten für Forschungsdaten")
    return registry.put("holdout_authorization", request, {"development": development["sha256"], "reviewer": actor,
                        "worker": config["worker"], "scope": p["scope"]})["body"]


def holdout(registry, request, confirmation):
    p, dev = _development(registry, request)
    config, actor = paths(registry), identity()
    authorization = registry.require("holdout_authorization", request)["body"]
    if (confirmation != request or authorization["development"] != dev["sha256"]
            or authorization["worker"] != actor or actor != config["worker"]):
        registry.audit("holdout_denied", request, {"reason": "Bestätigung, Identität oder Evidenz passt nicht"})
        raise ValueError("Holdout-Genehmigung, Worker-Identität und Auftragsbestätigung erforderlich")
    criterion = {"test": "holdout", "gate": "05", "required": True, "metrics": {}}
    parameters = dev["body"]["selected_parameters"]
    if not parameters:
        raise ValueError("Festgeschriebene Parameter fehlen")
    # Read development warmup first. The protected path is resolved only after consumption.
    calendar = Path(config["calendar"])
    dev_path = partition_file(Path(config["development"]), p["data"]["development_sha256"])
    development = market_data(p, "development", dev_path, calendar)
    registry.consume(request, p, actor)
    try:
        file = partition_file(Path(config["restricted"]), p["data"]["holdout_sha256"])
        protected = market_data(p, "holdout", file, calendar)
        if len(protected.sessions) < p["robustness"]["min_holdout"]:
            raise Insufficient("Holdout hat zu wenig Sitzungen")
        warmup = parameters["sma"] + 32
        data = {s: pd.concat([development.data[s].iloc[-warmup:], protected.data[s]]) for s in protected.data}
        strategy, comparator = METHODS[p["strategy"]["method"]]
        trace_index = pd.DatetimeIndex([development.sessions[-1], *protected.sessions])
        trace = strategy(data, parameters).loc[trace_index]
        base = comparator(data).loc[trace_index]
        cost = argos.KostenModell(**p["costs"])
        sim = argos.simuliere(data, trace, cost)
        raw = sim.renditen.loc[protected.sessions]
        benchmark = argos.simuliere(data, base, cost).renditen.loc[protected.sessions]
        settings = p["statistics"]
        effect = net_effect(raw - benchmark, settings["min_effect"], settings["hac_lags"], settings["alpha"])
        floor = next(c["metrics"]["oos_sharpe"] for c in dev["body"]["checks"] if c["name"] == "walk_forward") * 0.5
        risk = tail_risk(raw)
        ref_errors = compare_execution(data, trace, cost, sim)
        enough = (effect["effective_observations"] >= settings["min_effective"]
                  and effect["power_at_effect_vs_zero"] >= settings["power"])
        achieved = (argos.sharpe(raw) >= max(0.0, floor) and argos.sharpe(raw) > 0
                    and risk["max_drawdown"] >= -p["robustness"]["max_drawdown"])
        status = ("INVALID" if max(ref_errors.values()) > 1e-8 else "FAIL" if not achieved else
                  "PASS" if enough and effect["p"] < settings["alpha"] else "INCONCLUSIVE")
        # The research-visible result gives the preregistered decision and aggregate information only.
        criterion.update(status=status, reason="Versiegelter Holdout mit eingefrorener Strategie und registriertem Vergleich",
                         metrics={"sessions": len(raw), "effective_observations": effect["effective_observations"],
                                  "execution_reconciled": max(ref_errors.values()) <= 1e-8})
    except (OSError, ValueError, ArithmeticError, KeyError, TypeError) as error:
        criterion.update(status="INCONCLUSIVE" if isinstance(error, Insufficient) else "INVALID",
                         reason="Holdout-Auswertung erfüllt die Daten- oder Mindestinformationsanforderungen nicht",
                         metrics={"category": type(error).__name__})
    result = {"contract_version": 1, "request": request, "development_sha256": dev["sha256"], "scope": p["scope"],
              "decision": {"PASS": "HISTORICAL_PASS", "INVALID": "INVALID", "FAIL": "REJECTED",
                           "INCONCLUSIVE": "INCONCLUSIVE"}[criterion["status"]],
              "checks": [criterion]}
    return registry.store_holdout(request, result, actor)["body"]


def _calendar(registry, protocol):
    return read_calendar(Path(paths(registry)["calendar"]), protocol["data"]["calendar_sha256"], protocol["market"])


def enroll(registry, request, *, clock=now):
    p, dev = _development(registry, request)
    historical = registry.require("holdout", request)
    if historical["body"]["decision"] != "HISTORICAL_PASS" or historical["body"]["development_sha256"] != dev["sha256"]:
        raise ValueError("Gültige historische Entscheidung fehlt")
    old = registry.get("enrollment", request)
    if old:
        return old["body"]
    instant = clock()
    hours = _calendar(registry, p)
    calendar = list(hours)
    earliest = p["windows"]["holdout"][1]
    eligible = [target for previous, target in zip(calendar, calendar[1:]) if target >= earliest
                and hours[previous][1] >= instant]
    count = p["prospective"]["min_sessions"]
    if len(eligible) < count:
        raise ValueError("Registrierter Kalender deckt die geplante prospektive Stichprobe nicht ab")
    return registry.put("enrollment", request, {"historical_sha256": historical["sha256"], "registered_at": instant.isoformat(),
                        "first": eligible[0], "evaluation_end": eligible[count - 1], "scope": p["scope"]})["body"]


def _observer(registry, policy):
    actor = identity()
    config = paths(registry)
    if policy["scope"] == "research" and actor != config["reviewer"]:
        raise ValueError("Prospektive Beobachtungen erfordern die eingetragene Beobachteridentität")
    return actor


def capture(registry, request, signal_session, target_session, weight, source_sha, *, clock=now):
    p = _protocol(registry, request)
    actor = _observer(registry, p)
    start = registry.require("enrollment", request)["body"]
    hours = _calendar(registry, p)
    calendar = list(hours)
    if target_session not in calendar or calendar.index(target_session) < 1:
        raise ValueError("Zielsitzung fehlt im registrierten Kalender")
    index = calendar.index(target_session)
    instant = clock()
    target_open, target_close = hours[target_session]
    record = {"signal_session": signal_session, "target_session": target_session, "weight": number(weight, 0, 1),
              "source_sha256": sha256(source_sha), "open_at": target_open.isoformat(), "close_at": target_close.isoformat()}
    with registry.connect(write=True) as db:
        existing = db.execute("SELECT capture FROM observations WHERE request=? AND session=?",
                              (request, target_session)).fetchone()
        if existing:
            old = json.loads(existing["capture"])
            if any(old[k] != value for k, value in record.items()):
                raise ValueError("Prospektives Signal wurde bereits unveränderlich gespeichert")
            return old
        first = calendar.index(start["first"])
        previous = db.execute("SELECT MAX(session) FROM observations WHERE request=?", (request,)).fetchone()[0]
        expected = first if previous is None else calendar.index(previous) + 1
        if (index != expected or calendar[index - 1] != signal_session or instant < utc(start["registered_at"])
                or not hours[signal_session][1] <= instant < target_open):
            raise ValueError("Signal muss vor der Zieleröffnung und lückenlos im registrierten Fenster eintreffen")
        record["captured_at"] = instant.isoformat()
        db.execute("INSERT INTO observations VALUES (?,?,?,NULL)", (request, target_session, canonical(record)))
        registry.audit_on(db, "shadow_capture", request, actor, {"session": target_session})
    return record


def settle(registry, request, day, net, benchmark, source_sha, *, clock=now):
    p = _protocol(registry, request)
    actor = _observer(registry, p)
    instant = clock()
    record = {"net": number(net, -0.999999, 10), "benchmark": number(benchmark, -0.999999, 10),
              "source_sha256": sha256(source_sha)}
    with registry.connect(write=True) as db:
        row = db.execute("SELECT capture,settlement FROM observations WHERE request=? AND session=?", (request, day)).fetchone()
        if row is None:
            raise ValueError("Prospektives Signal für diese Sitzung fehlt")
        if row["settlement"]:
            old = json.loads(row["settlement"])
            if any(old[k] != value for k, value in record.items()):
                raise ValueError("Abrechnung wurde bereits unveränderlich gespeichert")
            return old
        if instant < utc(json.loads(row["capture"])["close_at"]):
            raise ValueError("Ergebnis darf erst nach der Zielsitzung eingetragen werden")
        record["settled_at"] = instant.isoformat()
        db.execute("UPDATE observations SET settlement=? WHERE request=? AND session=?", (canonical(record), request, day))
        registry.audit_on(db, "shadow_settlement", request, actor, {"session": day})
    if registry.get("prospective", request):
        monitor(registry, request)
    return record


def observations_on(db, request, through=None):
    where, arguments = ("", (request,)) if through is None else (" AND session<=?", (request, through))
    return db.execute("SELECT session,settlement FROM observations WHERE request=?" + where + " ORDER BY session", arguments).fetchall()


def prospective(registry, request):
    p, dev = _development(registry, request)
    enrollment = registry.require("enrollment", request)["body"]
    through = enrollment["evaluation_end"]
    with registry.connect(write=True) as db:
        previous = registry.get_on(db, "prospective", request)
        if previous:
            return previous["body"]
        observations = observations_on(db, request, through)
        totals = len(observations)
        completed = sum(row["settlement"] is not None for row in observations)
        if (totals != p["prospective"]["min_sessions"] or totals != completed or observations[-1]["session"] != through):
            return {"decision": "PENDING", "observed": totals, "settled": completed,
                    "required_sessions": p["prospective"]["min_sessions"]}
        results = [json.loads(row["settlement"]) for row in observations]
        difference = [item["net"] - item["benchmark"] for item in results]
        cfg = p["statistics"]
        try:
            effect = net_effect(difference, cfg["min_effect"], cfg["hac_lags"], cfg["alpha"])
            risk = tail_risk([item["net"] for item in results])
            enough = (effect["effective_observations"] >= cfg["min_effective"]
                      and effect["power_at_effect_vs_zero"] >= cfg["power"])
            status = ("REJECTED" if risk["max_drawdown"] < -p["robustness"]["max_drawdown"] else
                      "PROSPECTIVE_PASS" if enough and effect["p"] < cfg["alpha"] else "INCONCLUSIVE")
            metrics = {"effect": effect, "risk": risk}
        except Insufficient as error:
            status, metrics = "INCONCLUSIVE", {"reason": str(error)}
        return registry.put_on(db, "prospective", request, {"contract_version": 1, "request": request,
                               "scope": p["scope"], "development_sha256": dev["sha256"], "decision": status,
                               "historical_sha256": enrollment["historical_sha256"],
                               "first": enrollment["first"], "last": through, "metrics": metrics})["body"]


def approve_demo(registry, request, login, *, clock=now):
    p, dev = _development(registry, request)
    config = paths(registry)
    actor = identity()
    if p["scope"] != "research" or actor != config["reviewer"]:
        raise ValueError("Echte Demo-Autorisierung erfordert den eingetragenen Prüfer und Forschungsdaten")
    stage = registry.require("prospective", request)
    if stage["body"]["decision"] != "PROSPECTIVE_PASS" or stage["body"]["development_sha256"] != dev["sha256"]:
        raise ValueError("Bestandene prospektive Validierung fehlt")
    historical = registry.require("holdout", request)
    if historical["body"]["decision"] != "HISTORICAL_PASS" or historical["sha256"] != stage["body"]["historical_sha256"]:
        raise ValueError("Nachweis des historischen Abschlusses fehlt")
    from regeln import MT5_SYMBOL

    strategy, limits = p["strategy"], p["prospective"]
    symbol = strategy["symbols"][0]
    if (strategy["method"] != "sma" or len(strategy["symbols"]) != 1 or symbol not in MT5_SYMBOL
            or strategy["argos_rule"] != f"SMA 200 ({symbol})" or limits["broker_symbols"] != [MT5_SYMBOL[symbol]]):
        raise ValueError("Die Orderbindung v1 unterstützt genau eine zugeordnete Argos-SMA-Regel")
    health = monitor(registry, request)
    if health["status"] not in ("OK", "WATCH"):
        raise ValueError("Aktuelle Monitoring-Evidenz fehlt")
    with registry.connect(write=True) as db:
        if registry.get_on(db, "suspension", request):
            raise ValueError("Auftrag ist suspendiert")
        prior = registry.get_on(db, "approval", request)
        if prior:
            if prior["body"]["account_login"] != login:
                raise ValueError("Auftrag ist bereits an ein anderes Demokonto gebunden")
            return prior["body"]
        current = clock()
        fields = {"contract_version": 1, "request": request, "decision": "DEMO_APPROVED", "account_type": "demo",
                  "account_login": integer(login, 1, 2**63 - 1), "issued_at": current.isoformat(),
                  "expires_at": (current + dt.timedelta(days=limits["approval_days"])).isoformat(),
                  "prospective_sha256": stage["sha256"], "development_sha256": dev["sha256"],
                  "historical_sha256": historical["sha256"],
                  "protocol_sha256": dev["body"]["protocol_sha256"], "execution_sha256": execution_version(),
                  "engine_sha256": engine_version(), "strategy_sha256": strategy["code_sha256"],
                  "rule": strategy["argos_rule"], "parameters": dev["body"]["selected_parameters"],
                  "symbols": limits["broker_symbols"], "max_order_volume": limits["max_order_volume"],
                  "max_open_symbols": limits["max_open_symbols"], "reviewer": actor}
        return registry.put_on(db, "approval", request, fields)["body"]


def suspend(registry, request, reason):
    policy = _protocol(registry, request)
    actor = _observer(registry, policy)
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Suspendierung benötigt eine Begründung")
    return registry.put("suspension", request, {"request": request, "reason": reason, "actor": actor})["body"]


def monitor(registry, request):
    p = _protocol(registry, request)
    actor = _observer(registry, p)
    registry.require("prospective", request)
    settings = p["prospective"]
    with registry.connect(write=True) as db:
        if registry.get_on(db, "suspension", request):
            return {"status": "SUSPENDED", "request": request}
        rows = observations_on(db, request)
        complete = [row for row in rows if row["settlement"] is not None]
        if len(complete) < settings["monitor_window"] or len(complete) != len(rows):
            return {"status": "PENDING", "request": request, "complete": len(complete)}
        returns = [json.loads(row["settlement"]) for row in complete]
        net = pd.Series([item["net"] for item in returns])
        comparator = pd.Series([item["benchmark"] for item in returns])
        relative = (1 + net) / (1 + comparator) - 1
        excess_drawdown = tail_risk(relative.tail(settings["monitor_window"]))["max_drawdown"]
        split = p["prospective"]["min_sessions"]
        diag = argos.verfall_pruefen(relative.iloc[split:], relative.iloc[:split], fenster=settings["monitor_window"])
        status = ("SUSPENDED" if excess_drawdown <= -settings["max_excess_drawdown"] else
                  "WATCH" if diag.status in ("beobachten", "abschalten") else "OK")
        report = {"request": request, "status": status, "last_session": complete[-1]["session"],
                  "excess_drawdown": excess_drawdown, "cusum_diagnostic": diag.status}
        registry.put_on(db, "monitor", f"{request}@{report['last_session']}", report)
        if status == "SUSPENDED":
            registry.put_on(db, "suspension", request, {"request": request, "actor": actor,
                            "reason": "Registrierte Grenze für relativen Drawdown überschritten"})
        return report
