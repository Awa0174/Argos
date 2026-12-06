from __future__ import annotations

import argparse
import getpass
import json
import os
import sqlite3
import sys
from pathlib import Path

from .api import dispatch
from .core import Actor, ResearchError, digest, new_id
from .integration import Aegis
from .knowledge import Knowledge
from .metaresearch import MetaResearch
from .migration import migrate
from .operations import backup, restore, verify
from .pilot import environment, pilot, replay, source_package
from .registry import Registry
from .server import build_server, read_session_policy
from .storage import home as register_home, reference


def home_path(home=None, profile="fixture"):
    return register_home(profile, home)


def local_registry(home=None, profile="fixture"):
    return Registry(home_path(home, profile), Actor("local.operator", "operator"))


def profile_of(args) -> str:
    """Welches Register ein Befehl ohne --home meint: Altimport, "init --profile research" und der Spiegel des
    echten Aegis-Registers das Forschungsregister, alles andere das Uebungsregister, ausser --forschung ist
    gesetzt. Der Spiegel einer mit --db genannten Aegis-Datei (etwa der Uebungsdatei) geht ins Uebungsregister."""
    if args.action == "init":
        return args.profile
    if args.action == "demo":
        return "fixture"
    if args.action == "aegis-mirror" and not args.db:
        return "research"
    return "research" if args.forschung or args.action == "import-history" else "fixture"


def summary(run):
    return {"id": run["id"], "project": run["project"], "status": run["body"]["status"],
            "outcome": run["body"]["outcome"], "partition": run["body"]["partition"]}


DEMO_KEY = "sma200-v1"


def demo_run(home=None, *, key=None, sma=200):
    """Der SMA-Pilot im Uebungsregister. Liefert (Lauf, Schluessel).
    Ein gespeicherter Lauf wird nie ueberschrieben. Ohne eigenen Schluessel bekommt deshalb jeder neue Stand von
    Code, Umgebung oder Parametern von selbst einen eigenen Pilotlauf neben den frueheren. Wer einen Schluessel
    nennt, bekommt bei einem Widerspruch eine Meldung statt eines zweiten Laufs."""
    key = key or None                                # ein leerer Schluessel ist kein eigener Schluessel
    registry = local_registry(home)
    registry.initialize("fixture")
    try:
        return pilot(registry, key=key or DEMO_KEY, sma=sma), key or DEMO_KEY
    except ResearchError as error:
        if error.code != "version_conflict":
            raise
        if key is not None:
            raise ResearchError("version_conflict", (
                f"Der Pilot '{key}' ist in diesem Register schon mit einem anderen Stand von Code oder Parametern "
                "gespeichert. Ein gespeicherter Lauf wird nie ueberschrieben. Fuer den jetzigen Stand einen neuen "
                f"Schluessel waehlen, zum Beispiel --key {key}-b, oder --key weglassen: Dann waehlt der Befehl "
                "selbst einen freien Schluessel.")) from error
    state = digest({"code": source_package()[1], "environment": environment(), "sma": sma})
    key = f"{DEMO_KEY}-{state[:8]}"
    return pilot(registry, key=key, sma=sma), key


def demo(home=None, *, key=None, sma=200):
    return demo_run(home, key=key, sma=sma)[0]


def demo_story(registry, original, key):
    project = original["project"]
    repeated = replay(registry, original["id"], request_id=f"{key}:example-replay")
    knowledge = Knowledge(registry)
    scope = "Synthetische Argos-SMA-Fixture, 2021–2022"
    original_statement = ("Die vorhandene Argos-Simulation lieferte einen Nettovorteil oberhalb der Fixture-Schwelle."
                          if original["body"]["outcome"] == "supported" else
                          "Die vorhandene Argos-Simulation verfehlte die dokumentierte Fixture-Schwelle.")
    finding = knowledge.finding(project, reference(original), original_statement, scope,
                                ["Technischer Pilot ohne Marktevidenz."], request_id=f"{key}:example-finding")
    claim = knowledge.claim(project, "Der registrierte SMA-Test liefert einen nachvollziehbaren Fixture-Befund.",
                            scope, ["Die Aussage gilt für das eingefrorene Beispiel."], [reference(finding)], [],
                            request_id=f"{key}:example-claim")
    reviewer = Registry(registry.store.root, Actor("fixture.reviewer", "reviewer", frozenset({project})))
    claimed = Knowledge(reviewer).review(project, reference(claim), "E1", "accepted",
                                        "Synthetischer Befund mit verlinktem Lauf und dokumentierter Grenze.",
                                        request_id=f"{key}:example-review")
    registry.define(project, "task", "Trendfilter im neuen Zeitfenster untersuchen", {
        "question": "Wie reagiert der Trendfilter bei zusätzlichen Kosten in einem vorab festgelegten Fenster?",
        "information_value": 0.8, "readiness": 0.6, "effort": 0.3,
    }, request_id=f"{key}:example-task")
    validator = Aegis(Registry(registry.store.root, Actor("aegis.fixture", "validator", frozenset({project}))))
    validator.record(project, {
        "contract_version": 1, "record_type": "validation_result", "id": f"{key}:example-validation",
        "created_at": original["recorded_at"], "run": reference(original),
        "payload": {"test": "fixture execution evidence", "status": "pass", "classification": "synthetic"},
    })
    meta = MetaResearch(registry)
    units = [f"fixture-{i}" for i in range(1, 7)]
    study = meta.register(project, "Meta-Research · synthetische Vergleichsprobe", units=units, seed=7,
                          budget_minutes=20, data_policy="Gleicher synthetischer Korpus und Zeitrahmen",
                          primary="elapsed_minutes", request_id=f"{key}:example-meta")
    for i, unit in enumerate(units):
        meta.observe(study["id"], unit, {"duplicate_attempts": 0, "reproductions_attempted": 1,
                      "reproductions_successful": 1, "elapsed_minutes": 8 + i,
                      "independent_confirmations": 0}, contamination="none_reported",
                     request_id=f"{key}:meta:{unit}")
    return {"original": summary(original), "replay": summary(repeated), "claim": reference(claimed),
            "meta_research": meta.analyze(study["id"])}


def parser():
    commands = argparse.ArgumentParser(prog="python -m Mnemosyne", description="Argos-Forschungsregister")
    commands.add_argument("--home", type=Path, help="Registerordner, optional MNEMOSYNE_HOME")
    commands.add_argument("--forschung", action="store_true",
                          help="Forschungsregister (Mnemosyne/daten/archiv) statt Uebungsregister (Mnemosyne/daten/pilot)")
    sub = commands.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="Datenbank initialisieren")
    init.add_argument("--profile", default="research", choices=("fixture", "research"))
    fixture = sub.add_parser("demo", help="Registrierten SMA-Pilot mit synthetischen Kursen ausführen")
    fixture.add_argument("--key", help=f"Eigener Schluessel fuer den Pilotlauf (sonst {DEMO_KEY}, bei geaendertem "
                                       "Code oder Parameter von selbst ein neuer)")
    fixture.add_argument("--sma", type=int, default=200)
    fixture.add_argument("--full", action="store_true", help="Replay, Finding, Review und Vertragstest speichern")
    again = sub.add_parser("replay", help="Einen abgeschlossenen Piloten exakt wiederholen")
    again.add_argument("run_id")
    again.add_argument("--request-id")
    sub.add_parser("doctor", help="Register, Audit und Artefakte prüfen")
    history = sub.add_parser("import-history", help="Argos-Archive prüfen und Provenienz übernehmen")
    history.add_argument("--source", type=Path, default=Path(__file__).resolve().parent.parent)
    history.add_argument("--apply", action="store_true", help="Bericht und Herkunftsbelege dauerhaft speichern")
    command = sub.add_parser("call", help="Versionierten Python-Befehl aus einer JSON-Datei ausführen")
    command.add_argument("name")
    command.add_argument("file", type=Path)
    save = sub.add_parser("backup", help="Konsistente, verschlüsselte Windows-Sicherung schreiben")
    save.add_argument("file", type=Path)
    recover = sub.add_parser("restore", help="Verschlüsselte Sicherung in ein neues Register einspielen")
    recover.add_argument("file", type=Path)
    recover.add_argument("target", type=Path)
    recover.add_argument("--expected-head")
    mirror = sub.add_parser("aegis-mirror", help="Versiegelte Aegis-Belege in dieses Register spiegeln")
    mirror.add_argument("--db", type=Path,
                        help="Andere Aegis-Datei, etwa die Uebungsdatei. Sie geht ins Uebungsregister. Ohne --db: "
                             "das echte Aegis-Register (AEGIS_REGISTRY, sonst Aegis/state/mnemosyne.sqlite3), "
                             "es geht ins Forschungsregister.")
    mirror.add_argument("--status", action="store_true", help="Nur zählen, was fehlt. Ändert keinen Eintrag.")
    web = sub.add_parser("serve", help="Lokales Forschungsdashboard öffnen")
    web.add_argument("--port", type=int, default=8770)
    web.add_argument("--project", action="append", help="Dashboard-Zugriff auf Projekt-ID begrenzen")
    web.add_argument("--actors", type=Path, help="Optionale lokale API-Rollen und Tokenprüfsummen")
    return commands


def run(args):
    registry = local_registry(args.home, profile_of(args))
    if args.action == "init":
        registry.initialize(args.profile)
        return {"initialized": True, "profile": args.profile, "path": str(registry.store.root)}
    if args.action == "demo":
        run, key = demo_run(args.home, key=args.key, sma=args.sma)
        return {"key": key, **(demo_story(registry, run, key) if args.full else summary(run))}
    if args.action == "replay":
        return summary(replay(registry, args.run_id, request_id=args.request_id or new_id()))
    if args.action == "doctor":
        return verify(registry)
    if args.action == "import-history":
        if args.apply:
            registry.initialize("research")
        return migrate(registry, args.source, dry_run=not args.apply)
    if args.action == "call":
        return dispatch(registry, args.name, json.loads(args.file.read_text(encoding="utf-8-sig")))
    if args.action == "aegis-mirror":
        from Aegis.registry import registry_path

        from .aegis_mirror import mirror, status
        action = status if args.status else mirror
        return action(args.db or registry_path(), registry.store.root, profile=profile_of(args))
    if args.action == "backup":
        return backup(registry, args.file)
    if args.action == "restore":
        return restore(args.file, args.target, expected_head=args.expected_head)
    if args.action == "serve":
        with registry.store.connect():
            pass
        password = os.getenv("MNEMOSYNE_DASHBOARD_PASSWORD") or getpass.getpass("Dashboard-Passwort: ")
        actors = read_session_policy(args.actors) if args.actors else None
        with build_server(registry.store.root, args.port, password, projects=args.project, actors=actors) as server:
            print(f"http://127.0.0.1:{server.server_port} · Benutzer mnemosyne", flush=True)
            server.serve_forever()


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        result = run(args)
        if result is not None:
            # ASCII serialization keeps Windows PowerShell native pipes lossless.
            print(json.dumps(result, indent=2, allow_nan=False))
    except KeyboardInterrupt:
        return 130
    except ResearchError as error:
        print(f"{error.code}: {error}", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, TypeError, ValueError, KeyError) as error:
        print(f"unavailable: {type(error).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
