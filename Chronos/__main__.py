"""Chronos offline CLI."""

from argparse import ArgumentDefaultsHelpFormatter, ArgumentParser
from pathlib import Path
import json
import sys

from Mnemosyne.core import ResearchError, digest
from Mnemosyne.storage import home as register_home
from lauf_sperre import exklusiver_lauf
from validierung import schreibe_sicher

from .api import query_projection
from .core import Dataset, ReplayConfig, replay, wire
from .dashboard import render_dashboard


def _read_dataset(path):
    content = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(content, dict):
        raise ValueError("Ein Entwicklungsmanifest muss ein JSON-Objekt sein.")
    try:
        dataset = Dataset.from_dict(content)
    except (TypeError, KeyError) as error:
        raise ValueError(f"Unvollständiges Entwicklungsmanifest ({error}).") from error
    if dataset.data_mode != "pit_development":
        raise ValueError("Externe Eingaben benötigen ein qualifiziertes PIT-Entwicklungsmanifest.")
    return dataset


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    schreibe_sicher(path, json.dumps(wire(value), sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n")


OUTPUT = Path(__file__).resolve().parent / "output"


def _home(args, partition):
    """Das gemeinsame Mnemosyne-Register: Uebungsdaten ins Uebungsregister, Entwicklungsdaten ins Forschungsregister."""
    return register_home("fixture" if partition == "fixture" else "research", args.home)


def _demo_study(home, dataset, config, seed):
    """Die Demo-Studie registrieren. Ein registrierter Auftrag wird nie überschrieben: Haben sich seit dem ersten
    Demo-Lauf Code oder Umgebung geändert, bekommt der jetzige Stand einen eigenen Auftrag im selben Register."""
    from .integration import _environment, _source_package, run_registered_study

    request = f"chronos-demo-v1-{seed}"
    try:
        return run_registered_study(home, dataset, config, request_id=request)
    except ResearchError as error:
        if error.code != "version_conflict":
            raise
    state = digest({"code": _source_package()[1], "environment": _environment()})
    return run_registered_study(home, dataset, config, request_id=f"{request}-{state[:12]}")


def _registered(args, *, demo):
    from .integration import run_registered_study
    from .laboratory import generate
    from .research import StudyConfig

    config = StudyConfig()
    dataset = generate("CH-LAB-03", args.seed, 2200).dataset if demo else _read_dataset(args.dataset)
    args.output.mkdir(parents=True, exist_ok=True)
    with exklusiver_lauf(args.output / ".chronos-export.lock"):
        home = _home(args, "fixture" if demo else "development")
        if demo:
            result = _demo_study(home, dataset, config, args.seed)
        else:
            result = run_registered_study(home, dataset, config, request_id=args.request_id)
        if not demo and not args.publish:
            return {key: result[key] for key in ("run_ref", "status", "outcome", "report_ref")}
        summary = args.output / "studie.json"
        shown = json.loads(summary.read_text(encoding="utf-8")) if summary.exists() else None
        # Die Demo ersetzt nur die Anzeige eines früheren Demo-Laufs (er bleibt im Register). Die Projektion einer
        # Studie und ein älterer Export mit eigenem Register daneben werden nie überschrieben.
        replaceable = demo and shown and shown.get("partition") == "fixture" and not (args.output / "registry").exists()
        if shown and shown["run_ref"] != result["run_ref"] and not replaceable:
            raise ValueError("Der Ausgabeordner enthält bereits die Projektion eines anderen Studienlaufs. "
                             "Bitte mit --output einen neuen Ordner angeben.")
        schreibe_sicher(args.output / "bericht.md", result["report"])
        schreibe_sicher(args.output / "index.html", render_dashboard(result))
        _write_json(summary, {key: value for key, value in result.items() if key != "report"})
    return {"run_ref": result["run_ref"], "status": result["status"], "outcome": result["outcome"],
            "dashboard": str((args.output / "index.html").resolve()),
            "report": str((args.output / "bericht.md").resolve())}


def _lab(args):
    from .laboratory import evaluate, generate

    return evaluate(generate(args.scenario, args.seed, args.sessions))


def _workbench(args):
    from .workbench import run_workbench

    return run_workbench(args.seed)


def _replay(args):
    data = _read_dataset(args.dataset)
    result = replay(data, ReplayConfig())
    return {"data_mode": data.data_mode, "instrument_id": data.instrument_id, "result": wire(result)}


def _inspect(args):
    run = json.loads(args.study.read_text(encoding="utf-8-sig"))
    if not isinstance(run, dict):
        raise ValueError("Die Chronos-Projektion muss ein JSON-Objekt sein.")
    return query_projection(run, args.section, as_of=args.as_of, limit=args.limit, before=args.before)


def _reproduce(args):
    from .reproduction import verify_reproduction

    projection = json.loads(args.study.read_text(encoding="utf-8-sig"))
    if not isinstance(projection, dict) or not {"project_ref", "run_ref"} <= projection.keys():
        raise ValueError("Für die Reproduktion ist eine veröffentlichte Studienprojektion erforderlich.")
    # Aeltere Exporte fuehrten ein eigenes Register neben der Studie. Neue liegen im gemeinsamen Register.
    home = args.study.parent / "registry"
    if args.home or not (home / "research.sqlite").is_file():
        home = _home(args, projection.get("partition", "fixture"))
    if not (home / "research.sqlite").is_file():
        raise ValueError("Das Register zum Studienexport fehlt.")
    try:
        return verify_reproduction(home, projection)
    except ResearchError as error:
        if error.code != "missing_provenance":
            raise
        again = ("\"python -m Chronos demo\"" if projection.get("partition", "fixture") == "fixture" else
                 "\"python -m Chronos study\" mit einer neuen --request-id")
        raise ValueError("Diese Studie wurde mit einem anderen Stand von Code oder Umgebung gespeichert und lässt "
                         "sich nur mit jenem Stand nachrechnen. Ansehen geht weiter mit \"inspect\". Eine Studie "
                         f"zum jetzigen Stand legt {again} an.") from error


def main(argv=None):
    parser = ArgumentParser(description="Chronos · lokale Argos-Regimeforschung",
                            formatter_class=ArgumentDefaultsHelpFormatter)
    subcommands = parser.add_subparsers(dest="command", required=True)
    demo = subcommands.add_parser("demo", help="Synthetische CHR-001-Studie mit Mnemosyne, Aegis und Dashboard")
    demo.add_argument("--seed", type=int, default=20261201)
    # Eigener Ordnername: "chr-001" kann noch einen aelteren Export mit eigenem Register enthalten.
    demo.add_argument("--output", type=Path, default=OUTPUT / "chr-001-gemeinsam")
    study = subcommands.add_parser("study", help="Registrierte explorative Forschung mit PIT-Entwicklungsdaten")
    study.add_argument("--dataset", type=Path, required=True)
    study.add_argument("--request-id", required=True)
    study.add_argument("--output", type=Path, required=True)
    study.add_argument("--publish", action="store_true", help="Lokal zur Anzeige freigegebene Ergebnisse exportieren")
    labs = subcommands.add_parser("lab", help="Ein synthetisches Laborszenario auswerten")
    labs.add_argument("--scenario", default="CH-LAB-03")
    labs.add_argument("--seed", type=int, default=20261201)
    labs.add_argument("--sessions", type=int, default=1512)
    later = subcommands.add_parser("workbench", help="Ausbaustufen auf synthetischen Daten ausführen")
    later.add_argument("--seed", type=int, default=20261201)
    replayer = subcommands.add_parser("replay", help="Point-in-Time-Regime aus einem Entwicklungsmanifest auswerten")
    replayer.add_argument("--dataset", type=Path, required=True)
    inspector = subcommands.add_parser("inspect", help="Eine veröffentlichte Studienprojektion lesen")
    inspector.add_argument("--study", type=Path, required=True)
    inspector.add_argument("--section", choices=("current", "history", "models", "summary"), default="current")
    inspector.add_argument("--as-of")
    inspector.add_argument("--before")
    inspector.add_argument("--limit", type=int, default=30)
    reproduction = subcommands.add_parser("reproduce", help="Registrierte Studie unverändert neu rechnen")
    reproduction.add_argument("--study", type=Path, required=True)
    for subparser in (demo, study, reproduction):
        subparser.add_argument("--home", type=Path,
                               help="Mnemosyne-Registerordner (sonst MNEMOSYNE_HOME, sonst das gemeinsame Register)")
    for subparser in (labs, later, replayer, inspector, reproduction):
        subparser.add_argument("--output", type=Path, help="Ergebnis in diese JSON-Datei schreiben")
    args = parser.parse_args(argv)
    try:
        if args.command in {"study", "demo"}:
            result = _registered(args, demo=args.command == "demo")
        else:
            action = {"lab": _lab, "workbench": _workbench, "replay": _replay, "inspect": _inspect,
                      "reproduce": _reproduce}[args.command]
            result = action(args)
            if args.output:
                _write_json(args.output, result)
                result = {"output": str(args.output.resolve())}
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
    except (OSError, ValueError, ResearchError) as error:
        print(f"Chronos: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
