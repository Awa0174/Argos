from __future__ import annotations

import gzip
import json
import re
import zlib
from collections import Counter
from pathlib import Path

from .core import ResearchError, digest, require, sha256
from .integration import external

JOURNALS = (
    "laufzettel.jsonl", "laufzettel_demo.jsonl", "laufzettel_studien.jsonl", "laufzettel_studien_demo.jsonl",
    "intraday/ergebnisse/laufzettel.jsonl",
)
RESTRICTED = (
    "regeln_freigabe.json", "versuchsbuch.json", "versuchsbuch_sicherung.json", "pruefung5_stand.json",
    "holdout_tresor.json", "holdout_tresor_demo.json",
)
RAW_MANIFEST = "echtdaten/rohdaten/abrufe.jsonl"


def existing(root, relative):
    path = root / relative
    require(path.resolve().is_relative_to(root), "Quellpfad liegt außerhalb des Projektordners.")
    return path if path.is_file() else None


def lines(path):
    with path.open("rb") as source:
        for i, raw in enumerate(source, 1):
            if not raw.strip():
                continue
            try:
                row = json.loads(raw)
                require(isinstance(row, dict), "Zeile enthält keinen Datensatz.")
            except (ValueError, UnicodeError):
                row = None
            yield i, raw, row


def records(root, report):
    catalogs = ("HYPOTHESEN.md", "status/studien.json", "ideen/IDEENKATALOG.md")
    for label in catalogs:
        path = existing(root, label)
        if not path:
            report["missing"].append(label)
            continue
        raw = path.read_bytes()
        yield f"{label}:{sha256(raw)}", raw, f"Archivquelle · {path.name}", {
            "locator": label, "classification": "legacy_unreviewed",
        }, "B"
        if path.suffix == ".md":
            sections = re.split(r"(?m)^(?=#{1,3} )", raw.decode("utf-8-sig"))
            for i, section in enumerate(sections):
                if section.startswith("## "):
                    title = section.splitlines()[0][3:243]
                    yield f"{label}:section:{i}:{sha256(section.encode())[:16]}", section.encode(), f"Entwurf · {title}"[:240], {
                        "locator": label, "section": i, "classification": "legacy_unreviewed",
                        "registration": None, "missing": "preregistration_not_verified",
                    }, "B"
    for label in JOURNALS:
        path = existing(root, label)
        if not path:
            report["missing"].append(label)
            continue
        starts, results = set(), set()
        for index, raw, row in lines(path):
            event_type = row.get("art") if row else None
            event_id = row.get("lauf_id") if row else None
            if event_type not in {"LAUFZETTEL", "ERGEBNIS"} or not isinstance(event_id, str):
                report["quarantine"].append(f"{label}:{index}")
                yield f"{label}:{index}", raw, "Ungeklärte Journalzeile", {"locator": label, "line": index}, "C"
                continue
            (starts if event_type == "LAUFZETTEL" else results).add(event_id)
            classification = "fixture" if "demo" in label or row.get("kuenstlich") is True else "legacy_unreviewed"
            yield f"{label}:{index}", raw, f"Legacy-Laufereignis · {event_type}", {
                "locator": label, "line": index, "legacy_run_id": event_id, "legacy_event": event_type,
                "classification": classification, "registration": None,
            }, "B" if classification == "fixture" else "C"
        report["journals"][label] = {"starts": len(starts), "results": len(results),
                                     "missing_terminal": len(starts - results), "orphan_results": len(results - starts)}
    for label in RESTRICTED:
        path = existing(root, label)
        if not path:
            report["missing"].append(label)
            continue
        raw = path.read_bytes()
        yield f"{label}:{sha256(raw)}", raw, "Historisches Prüfartefakt", {
            "locator": label, "classification": "restricted_legacy", "effective_approval": False,
        }, "C"
    if path := existing(root, RAW_MANIFEST):
        for index, raw, row in lines(path):
            key = f"{RAW_MANIFEST}:{index}"
            try:
                relative = row["datei"]
                require(isinstance(relative, str) and Path(relative).as_posix() != ".", "Ungültiger Archivpfad.")
                target = existing(root, f"echtdaten/rohdaten/{relative}")
                require(target and target.resolve().is_relative_to(path.parent.resolve()), "Rohdatei fehlt.")
                packed = target.read_bytes()
                require(sha256(gzip.decompress(packed)) == row["sha256"], "Legacy-Digest weicht ab.")
            except (KeyError, TypeError, OSError, EOFError, ValueError, zlib.error):
                report["quarantine"].append(key)
                yield key, raw, "Ungeklärte Quellreferenz", {"line": index, "locator": RAW_MANIFEST}, "C"
                continue
            report["verified_raw"] += 1
            yield key, raw, "Rohdatenbeleg", {
                "locator": target.relative_to(root).as_posix(), "original_sha256": row["sha256"],
                "stored_sha256": sha256(packed), "source_available_at": row.get("abruf_utc"),
                "classification": "restricted_legacy", "license": "unverified",
            }, "C"
    else:
        report["missing"].append(RAW_MANIFEST)
    archive = root / "kurse_archiv"
    if archive.is_dir():
        for item in sorted(archive.glob("*.csv.gz")):
            label = item.relative_to(root).as_posix()
            path = existing(root, label)
            packed = path.read_bytes()
            try:
                unpacked = sha256(gzip.decompress(packed))
                require(item.name.endswith(f"_{unpacked[:16]}.csv.gz"), "Kursarchiv-Prüfsumme weicht ab.")
            except (OSError, EOFError, ValueError, zlib.error):
                report["quarantine"].append(label)
                continue
            report["verified_prices"] += 1
            yield label, packed, "Historischer Kursstand", {
                "locator": label, "decoded_sha256": unpacked, "classification": "restricted_legacy",
                "partition": "unknown", "license": "unverified",
            }, "C"


def migrate(registry, source, *, dry_run=True):
    """Idempotent ingestion of provenance; upstream files stay byte-for-byte unchanged."""
    root = Path(source).resolve()
    require(root.is_dir(), "Quellordner fehlt.")
    require(registry.actor.role == "operator", "Import benötigt Betriebszugang.", "forbidden")
    require((root / "HYPOTHESEN.md").is_file() or (root / "status/studien.json").is_file(),
            "Quellordner enthält keinen erkennbaren Argos-Bestand.")
    identity = digest(root.as_posix().casefold())
    project = None
    if not dry_run:
        project = registry.project("Import · bisherige Argos-Forschung", request_id=f"migration:{identity}")["id"]
    report = {"dry_run": dry_run, "project": project, "journals": {}, "verified_prices": 0, "verified_raw": 0,
              "missing": [], "quarantine": [], "conflicts": [], "counts": {}}
    counts = Counter()
    for key, raw, title, meta, zone in records(root, report):
        counts[zone] += 1
        if dry_run:
            continue
        try:
            external(registry, project, "argos.legacy", key, sha256(raw), "legacy_record", title, meta, zone=zone)
        except ResearchError as error:
            if error.code != "version_conflict":
                raise
            report["conflicts"].append(key)
            external(registry, project, "argos.conflict", f"{key}:{sha256(raw)}", sha256(raw), "legacy_record",
                     "Importkonflikt", {"original_key": key, "status": "quarantined"}, zone="C")
    report["counts"] = dict(counts)
    if not dry_run:
        fingerprint = digest(report)
        external(registry, project, "argos.migration", fingerprint, fingerprint, "migration_report",
                 "Importabgleich", report, zone="C")
    return report
