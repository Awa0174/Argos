"""Lokale Kommandozeile für Aegis und den Mnemosyne-Vertrag."""

import argparse
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from . import lab, lifecycle, validation
from .data import ROOT, code_version, engine_version, execution_version
from .extensions import PROFILES, analyze
from .protocol import canonical, digest, fingerprint, integer, key, load_json, number
from .registry import Registry, identity, registry_path
from .statistics import Insufficient


PUBLIC = ("protocol", "request", "development", "holdout", "enrollment", "prospective", "approval", "suspension",
          "monitor", "laboratory", "extension", "legacy")


def _import_legacy(registry, root):
    output = []
    for name in ("HYPOTHESEN.md", "laufzettel.jsonl", "laufzettel_studien.jsonl", "versuchsbuch.json",
                 "pruefung5_stand.json", "holdout_tresor.json", "regeln_freigabe.json"):
        path = root / name
        if not path.is_file() or path.is_symlink():
            output.append({"source": name, "status": "unavailable"})
            continue
        raw = path.read_bytes()
        sha = digest(raw)
        entry = {"source": name, "sha256": sha, "size": len(raw), "status": "historical_metadata_only",
                 "eligible_for_authorization": False}
        if name == "HYPOTHESEN.md":
            entry["headings"] = [line.lstrip("# ") for line in raw.decode("utf-8-sig").splitlines()
                                 if line.startswith("## ")]
        if name == "holdout_tresor.json":
            # Import only previously logged access windows. Do not copy outcomes or daily data.
            try:
                seen = json.loads(raw)
                entry["known_accesses"] = len(seen) if isinstance(seen, list) else None
            except ValueError:
                entry["known_accesses"] = None
                seen = None
            for record in seen if isinstance(seen, list) else [{}]:
                if not isinstance(record, dict):
                    record = {}
                outcome = record.get("ergebnis") or {}
                try:
                    start = dt.date.fromisoformat(record["holdout_start"])
                    end = dt.date.fromisoformat(outcome.get("bis", "9999-12-30")) + dt.timedelta(days=1)
                    if end <= start:
                        end = dt.date.max
                except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                    start, end = dt.date.min, dt.date.max
                markets = record.get("maerkte") or []
                markets = sorted({value for value in markets if isinstance(value, str)}) if isinstance(markets, list) else []
                provenance = {"source_sha256": sha, "start": start.isoformat(), "end": end.isoformat(), "symbols": markets}
                registry.put("legacy_access", fingerprint(provenance), provenance)
        registry.put("legacy", f"{name}@{sha}", entry)
        output.append(entry)
    return output


def _report(registry, request):
    output = {"request": request}
    for kind in ("development", "holdout", "enrollment", "prospective", "approval", "suspension"):
        record = registry.get(kind, request)
        if record is not None:
            output[kind] = record
    if len(output) == 1:
        raise ValueError("Kein gespeicherter Bericht für den Auftrag")
    return output


def _markdown(report):
    lines = [f"# Aegis-Prüfbericht {report['request']}", "",
             "| Stufe | Entscheidung | SHA-256 |", "|---|---|---|"]
    for kind, record in report.items():
        if kind != "request":
            lines.append(f"| {kind} | {record['body'].get('decision', 'gespeichert')} | {record['sha256']} |")
    for kind in ("development", "holdout"):
        if kind not in report:
            continue
        lines += ["", f"## {kind}", "", "| Gate | Prüfung | Status | Begründung |", "|---|---|---|---|"]
        for check in report[kind]["body"]["checks"]:
            reason = check["reason"].replace("|", " / ").replace("\n", " ")
            lines.append(f"| {check['gate']} | {check.get('name', 'holdout')} | {check['status']} | {reason} |")
    return "\n".join(lines)


def _parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=registry_path(), help="Pfad des lokalen Mnemosyne-Registers")
    parts = parser.add_subparsers(dest="command", required=True)
    parts.add_parser("identity", help="Ausführende Betriebssystem-Identität anzeigen")
    parts.add_parser("versions", help="Hashwerte der aktuellen Strategie- und Ausführungsversionen anzeigen")
    init = parts.add_parser("init", help="Lokales Register und getrennte Datenpfade einrichten")
    for name in ("development", "restricted", "calendar"):
        init.add_argument(f"--{name}", type=Path, required=True)
    init.add_argument("--reviewer", required=True)
    init.add_argument("--worker", required=True)
    register = parts.add_parser("register", help="Prüfprotokoll vor der Auswertung versiegeln")
    register.add_argument("file", type=Path)
    run = parts.add_parser("run", help="Registrierte Entwicklungspartition prüfen")
    run.add_argument("request")
    run.add_argument("protocol")
    run.add_argument("--repeat", action="store_true", help="Entwicklungsbericht neu berechnen und auf Identität prüfen")
    for command in ("authorize-holdout", "holdout", "enroll", "capture", "settle", "prospective", "approve-demo",
                    "monitor", "suspend", "report", "audit"):
        sub = parts.add_parser(command)
        sub.add_argument("request")
        if command == "holdout":
            sub.add_argument("--confirm", required=True)
        elif command == "capture":
            sub.add_argument("--signal-session", required=True)
            sub.add_argument("--target-session", required=True)
            sub.add_argument("--weight", type=float, required=True)
            sub.add_argument("--source-sha256", required=True)
        elif command == "settle":
            sub.add_argument("--session", required=True)
            sub.add_argument("--net", type=float, required=True)
            sub.add_argument("--benchmark", type=float, required=True)
            sub.add_argument("--source-sha256", required=True)
        elif command == "approve-demo":
            sub.add_argument("--login", type=int, required=True)
        elif command == "suspend":
            sub.add_argument("--reason", required=True)
        elif command == "report":
            sub.add_argument("--markdown", action="store_true")
    result = parts.add_parser("get", help="Einzelnen Datensatz mit SHA-256 und Registrierungszeit abrufen")
    result.add_argument("kind", choices=PUBLIC)
    result.add_argument("record_id")
    parts.add_parser("list").add_argument("kind", choices=PUBLIC)
    fixture = parts.add_parser("demo", help="Vollständige synthetische Prüfstrecke ausführen")
    fixture.add_argument("--output", type=Path, help="Leerer Ordner zum Behalten der synthetischen Artefakte")
    fixture.add_argument("--seed", type=int, default=71)
    fixture.add_argument("--null", action="store_true", help="Nullmarkt durch alle Entwicklungsgates schicken")
    calibration = parts.add_parser("calibrate", help="HAC und Holm anhand synthetischer Nullfälle und bekannter Effekte messen")
    calibration.add_argument("record_id")
    calibration.add_argument("--seed", type=int, default=83)
    calibration.add_argument("--runs", type=int, default=400)
    calibration.add_argument("--sessions", type=int, default=756)
    calibration.add_argument("--alpha", type=float, default=0.05)
    calibration.add_argument("--effect", type=float, default=0.0025)
    calibration.add_argument("--lags", type=int, default=20)
    calibration.add_argument("--variants", type=int, default=5, help="Gesamtzahl der Tests in der Holm-Familie")
    extension = parts.add_parser("analyze", help="Ein Forschungsprofil der letzten Phase ausführen")
    extension.add_argument("profile", choices=PROFILES)
    extension.add_argument("record_id")
    extension.add_argument("file", type=Path)
    extension.add_argument("--seed", type=int, default=0)
    legacy = parts.add_parser("import-legacy", help="Historische Hinweise und Dateifingerabdrücke erfassen")
    legacy.add_argument("--root", type=Path, default=ROOT)
    return parser


def execute(args):
    command = args.command
    if command == "identity":
        return {"actor": identity()}
    if command == "versions":
        return {"sma_sha256": code_version("sma"), "trendkorb_sha256": code_version("trendkorb"),
                "engine_sha256": engine_version(), "execution_sha256": execution_version()}
    if command == "demo":
        seed = integer(args.seed, 0, 2**64 - 1)
        if args.output is None:
            with TemporaryDirectory(prefix="aegis-demo-") as temp:
                return lab.demo(temp, seed, null=args.null)
        if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
            raise ValueError("Demo-Ausgabe braucht einen leeren Ordner")
        return lab.demo(args.output, seed, null=args.null)
    registry = Registry(args.db)
    if command == "init":
        registry.initialize()
        return lifecycle.configure(registry, args.development, args.restricted, args.calendar, args.worker, args.reviewer)
    if command == "register":
        return registry.register(load_json(args.file))
    if command == "run":
        config = lifecycle.paths(registry)
        return validation.run(registry, args.request, args.protocol, Path(config["development"]),
                              Path(config["calendar"]), repeat=args.repeat)
    if command == "get":
        return registry.require(args.kind, args.record_id)
    if command == "list":
        return [{"id": name, "sha256": record["sha256"], "created_at": record["created_at"]}
                for name, record in registry.list(args.kind)]
    if command == "calibrate":
        report = lab.calibration(integer(args.seed, 0, 2**64 - 1), integer(args.runs, 25, 20_000),
                                 integer(args.sessions, 30, 20_000), number(args.alpha, 0.001, 0.05),
                                 number(args.effect, 0, 1), integer(args.lags, 1, args.sessions - 1),
                                 integer(args.variants, 2, 100))
        return registry.put("laboratory", key(args.record_id), report)["body"]
    if command == "analyze":
        config = lifecycle.paths(registry)
        if args.file.resolve().is_relative_to(Path(config["restricted"])):
            raise ValueError("Erweiterungen verarbeiten ausschließlich Entwicklungsdaten")
        body = load_json(args.file)
        seed = integer(args.seed, 0, 2**64 - 1)
        try:
            report = analyze(args.profile, body, seed)
        except (ValueError, KeyError, TypeError, ArithmeticError) as error:
            report = {"contract_version": 1, "profile": args.profile, "scope": "research_diagnostic",
                      "decision": "INCONCLUSIVE" if isinstance(error, Insufficient) else "INVALID", "reason": str(error)}
        report.update(input_sha256=digest(canonical(body)), seed=seed, engine_sha256=engine_version())
        return registry.put("extension", key(args.record_id), report)["body"]
    if command == "import-legacy":
        return _import_legacy(registry, args.root)
    request = key(args.request)
    if command == "holdout":
        return lifecycle.holdout(registry, request, args.confirm)
    if command == "capture":
        return lifecycle.capture(registry, request, args.signal_session, args.target_session, args.weight, args.source_sha256)
    if command == "settle":
        return lifecycle.settle(registry, request, args.session, args.net, args.benchmark, args.source_sha256)
    if command == "approve-demo":
        return lifecycle.approve_demo(registry, request, args.login)
    if command == "suspend":
        return lifecycle.suspend(registry, request, args.reason)
    if command == "report":
        report = _report(registry, request)
        return _markdown(report) if args.markdown else report
    if command == "audit":
        with registry.connect() as db:
            return [{**dict(row), "details": json.loads(row["details"])} for row in db.execute(
                "SELECT * FROM audit WHERE request=? ORDER BY sequence", (request,))]
    commands = {"authorize-holdout": lifecycle.authorize_holdout, "enroll": lifecycle.enroll,
                "prospective": lifecycle.prospective, "monitor": lifecycle.monitor}
    return commands[command](registry, request)


def main(argv=None):
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        result = execute(args)
        # ASCII escaping keeps automation output readable on Windows consoles of either code page.
        print(result if isinstance(result, str) else json.dumps(result, indent=2, allow_nan=False))
        if args.command == "demo":
            if args.null:
                return int(result["development"]["decision"] not in ("REJECTED", "INCONCLUSIVE"))
            return int(result.get("prospective", {}).get("decision") != "PROSPECTIVE_PASS")
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError) as error:
        print(f"Aegis: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
