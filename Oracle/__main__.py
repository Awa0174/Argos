from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date
from pathlib import Path

from .common import Settings, read_json, require_id, rows_for_json, sha256, utc_now, utc_time
from .fixtures import DEMO_URL, demo_case, fed_fixture, fred_fixture
from .ingestion import FED_RSS, FRED_OBSERVATIONS, Capture, Collector, rss_items, vintage_value
from .knowledge import event_analysis, graph_paths, register_graph
from .operations import budget_status, close_charge, collect_once, periodic_reports, reserve, shadow_collect, shadow_entries, state, write_report
from .registry import Registry
from .research import compare_information_models
from .server import dashboard_server
from .storage import Database, one


def demo(db: Database) -> dict:
    if not db.settings.demo:
        raise ValueError("Die Demodaten benötigen eine separate Oracle-Datenbank.")
    db.initialize()
    collector = Collector(db)
    registry = Registry(db)
    captured = utc_now()
    feed = fed_fixture()
    fed = collector.save_fed(Capture(FED_RSS, feed, captured), rss_items(feed), {})
    fred = collector.save_fred("DEMO", Capture(FRED_OBSERVATIONS + "?series_id=DEMO", fred_fixture(), captured))
    event_id = "evt-" + sha256(DEMO_URL.encode())
    design, dataset, artifacts = demo_case(event_id)
    for key, artifact in artifacts.items():
        registry.put_artifact(key, artifact)
    registered = registry.register(design)
    locked = registry.freeze(design["hypothesis_id"], "offline-demo")
    result = registry.run(design["hypothesis_id"], dataset, mode="fixture", seed=18)
    with db.transaction() as cursor:
        document = one(cursor, "SELECT document_id FROM event_evidence WHERE event_id=%s AND event_version=1", (event_id,))
    if not document:
        raise ValueError("Der synthetische RSS-Eintrag hat kein Ereignis ergeben.")
    graph = register_graph(db, {
        "entities": [
            {"entity_id": "demo_fed", "kind": "institution", "label": "Federal Reserve (Demo)"},
            {"entity_id": "demo_rate", "kind": "indicator", "label": "Leitzins (Demo)"},
            {"entity_id": "demo_bonds", "kind": "market", "label": "Anleihemarkt (Demo)"},
        ],
        "relationships": [
            {"relationship_id": "demo-r1", "relationship_version": 1, "subject_id": "demo_fed", "object_id": "demo_rate",
             "relation_type": "defines_target", "document_id": document["document_id"], "status": "confirmed"},
            {"relationship_id": "demo-r2", "relationship_version": 1, "subject_id": "demo_rate", "object_id": "demo_bonds",
             "relation_type": "may_affect", "document_id": document["document_id"], "status": "inferred"},
        ],
    })
    current = utc_now()
    analysis = event_analysis(db, event_id, as_of=current, ledger=current)
    write_report(db, "daily", current)
    return {"demo": True, "fed": fed, "fred": fred, "registered": registered, "locked": locked,
            "result": result, "graph": graph, "analysis": analysis}


def _arguments():
    parser = argparse.ArgumentParser(prog="python -m Oracle", description="Eigenständige Forschungsplattform")
    parser.add_argument("--demo", action="store_true", help="Separate lokale Demo-Datenbank auswählen")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="MySQL-Tabellen anlegen und aktualisieren")
    commands.add_parser("demo", help="Offline-Durchlauf mit künstlichen Daten")
    commands.add_parser("state", help="Aktuellen Forschungsstand als JSON ausgeben")
    feed = commands.add_parser("collect", help="Freie offizielle Quellen abrufen")
    feed.add_argument("--no-fed", action="store_true")
    feed.add_argument("--fred", action="append", default=[], metavar="SERIE")
    feed.add_argument("--from", type=date.fromisoformat, default=date(2020, 1, 1), dest="start")
    feed.add_argument("--interval", type=float, metavar="MINUTEN", help="Periodischer Prozess mit Berichten und Shadow-Ablauf")
    asset = commands.add_parser("artifact", help="Forschungsartefakt registrieren")
    asset.add_argument("id")
    asset.add_argument("file", type=Path)
    register = commands.add_parser("register", help="Hypothese registrieren")
    register.add_argument("file", type=Path)
    freeze = commands.add_parser("freeze", help="Registrierte Hypothese vor der Auswertung sperren")
    freeze.add_argument("id")
    freeze.add_argument("--reviewer", required=True)
    run = commands.add_parser("validate", help="Lokale Forschungsprüfung ausführen")
    run.add_argument("id")
    run.add_argument("file", type=Path)
    run.add_argument("--mode", choices=("development", "prospective", "fixture"), default="development")
    run.add_argument("--seed", type=int, default=0)
    compare = commands.add_parser("compare", help="Zeitgerechte OOS-Prognosen gegen Modell A vergleichen")
    compare.add_argument("file", type=Path)
    compare.add_argument("--variants", nargs="+", required=True)
    compare.add_argument("--seed", type=int, default=0)
    vintage = commands.add_parser("vintage", help="Makro-Beobachtung zum Wissensstichtag abfragen")
    vintage.add_argument("series")
    vintage.add_argument("period", type=date.fromisoformat)
    vintage.add_argument("--as-of", type=utc_time, required=True)
    vintage.add_argument("--ledger", type=utc_time)
    graph = commands.add_parser("import-graph", help="Belegte Wirtschaftsbeziehungen speichern")
    graph.add_argument("file", type=Path)
    paths = commands.add_parser("paths", help="Direkte und indirekte Wirtschaftsbeziehungen abfragen")
    paths.add_argument("id")
    paths.add_argument("--include-inferred", action="store_true")
    analysis = commands.add_parser("analyze", help="Vier quellenbezogene Forschungsrollen auswerten")
    analysis.add_argument("id")
    analysis.add_argument("--model", help="Optionales Ollama-Modell auf localhost")
    for command in (paths, analysis):
        command.add_argument("--as-of", type=utc_time)
        command.add_argument("--ledger", type=utc_time)
    report = commands.add_parser("report", help="Tages- oder Wochenbericht erzeugen")
    report.add_argument("kind", choices=("daily", "weekly"))
    shadow = commands.add_parser("shadow", help="Zuvor im Shadow-Prozess erfasste Ereignisse ausgeben")
    shadow.add_argument("--collect", action="store_true")
    costs = commands.add_parser("costs", help="Monatsbudget und Reservierungen")
    costs_actions = costs.add_subparsers(dest="action")
    reserve_cost = costs_actions.add_parser("reserve")
    reserve_cost.add_argument("id")
    reserve_cost.add_argument("provider")
    reserve_cost.add_argument("cents", type=int)
    for action in ("settle", "release"):
        command = costs_actions.add_parser(action)
        command.add_argument("id")
        if action == "settle":
            command.add_argument("cents", type=int)
    web = commands.add_parser("serve", help="Lokales Dashboard starten")
    web.add_argument("--port", type=int, default=8765)
    return parser


def dispatch(db, args):
    command = args.command
    if command == "init-db":
        return {"database": db.settings.database, "schema_version": db.initialize()}
    if command == "demo":
        return demo(db)
    if command == "state":
        return state(db)
    if command == "serve":
        with dashboard_server(db, args.port) as http:
            print(f"Oracle Dashboard http://127.0.0.1:{http.server_port}", flush=True)
            http.serve_forever()
        return None
    if command == "collect":
        if db.settings.demo:
            raise ValueError("Für den Offline-Demomodus steht der Befehl demo zur Verfügung.")
        if (args.interval is not None and not 1 <= args.interval <= 1440) or (args.no_fed and not args.fred):
            raise ValueError("Wähle mindestens eine Quelle und bei Intervallbetrieb 1 bis 1.440 Minuten.")
        while True:
            result = collect_once(db, fed=not args.no_fed, series=args.fred, key=os.getenv("FRED_API_KEY"), start=args.start)
            result["reports"] = periodic_reports(db)
            if args.interval is None:
                return result
            print(json.dumps(result, ensure_ascii=False), flush=True)
            time.sleep(args.interval * 60)
    if command == "report":
        return write_report(db, args.kind)
    if command == "shadow":
        if args.collect:
            shadow_collect(db)
        return shadow_entries(db)
    if command == "costs":
        if args.action == "reserve":
            return reserve(db, args.id, args.provider, args.cents)
        if args.action in {"settle", "release"}:
            return close_charge(db, args.id, getattr(args, "cents", None))
        return budget_status(db)
    if command == "vintage":
        return vintage_value(db, require_id(args.series), args.period, args.as_of, args.ledger or utc_now())
    if command == "import-graph":
        return register_graph(db, read_json(args.file))
    if command == "paths":
        now = utc_now()
        return graph_paths(db, args.id, args.as_of or now, args.ledger or now, include_inferred=args.include_inferred)
    if command == "analyze":
        now = utc_now()
        return event_analysis(db, args.id, as_of=args.as_of or now, ledger=args.ledger or now, model=args.model)
    if command == "compare":
        return compare_information_models(read_json(args.file), baseline="A", variants=args.variants, seed=args.seed)
    registry = Registry(db)
    if command == "artifact":
        return registry.put_artifact(args.id, read_json(args.file))
    if command == "register":
        return registry.register(read_json(args.file))
    if command == "freeze":
        return registry.freeze(args.id, args.reviewer)
    return registry.run(args.id, read_json(args.file), mode=args.mode, seed=args.seed)


def main(argv=None) -> int:
    from mysql.connector import Error

    args = _arguments().parse_args(argv)
    try:
        result = dispatch(Database(Settings.from_env(demo=args.demo or args.command == "demo")), args)
    except KeyboardInterrupt:
        return 0
    except Error as error:
        print(f"Oracle: MySQL meldet Fehler {error.errno or 'unbekannt'}. Prüfe Verbindung, Zugang und Schemastand.", file=sys.stderr)
        return 1
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Oracle: {error}", file=sys.stderr)
        return 1
    if args.command != "serve":
        print(json.dumps(rows_for_json(result), ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
