"""Registered Chronos research using the existing local Mnemosyne registry."""

from __future__ import annotations

import dataclasses
import io
import json
import math
import platform
import zipfile
from datetime import timedelta
from pathlib import Path

from Aegis.chronos import CHECK_PROFILE, validate_study
from Mnemosyne.api import dispatch
from Mnemosyne.core import (Actor, ResearchError, canonical, digest, identifier, now, require, sha256, source_bytes,
                            timestamp)
from Mnemosyne.integration import module_record
from Mnemosyne.registry import Registry
from Mnemosyne.storage import reference
from lauf_sperre import exklusiver_lauf


ADAPTER = "chronos.volatility.research.v1"
STUDY_ID = "CHR-001"
ENDPOINT = "paired_daily_net_difference"
RESEARCHER = "chronos.researcher"
VALIDATOR = "aegis.chronos.local"
STUDY_MEDIA = "application/json"
SOURCE_PATHS = (
    "Chronos/core.py", "Chronos/research.py", "Chronos/integration.py", "Chronos/laboratory.py", "Aegis/chronos.py",
    "Aegis/protocol.py", "Aegis/statistics.py", "ereignisse/auswertung.py", "validierung.py",
    "laufzettel.py", "backtest_mit_risiko.py", "erster_backtest.py", "risiko.py", "auftragsbuch.py",
)


def _environment() -> dict:
    import numpy as np
    import pandas as pd
    import scipy

    return {"python": platform.python_version(), "system": platform.system(), "machine": platform.machine(),
            "numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__}


def _source_package() -> tuple[bytes, dict]:
    root = Path(__file__).resolve().parents[1]
    stream = io.BytesIO()
    files = {}
    with zipfile.ZipFile(stream, "w") as archive:
        for path in SOURCE_PATHS:
            data = source_bytes(root / path)
            files[path] = sha256(data)
            archive.writestr(zipfile.ZipInfo(path), data)
    return stream.getvalue(), files


def _partition(dataset) -> str:
    if dataset.data_mode == "fixture":
        return "fixture"
    require(dataset.manifest is not None and dataset.manifest.partition == "development",
            "Die Chronos-Studie benötigt ein zugelassenes Entwicklungsmanifest.", "forbidden")
    return "development"


def _register(registry, project, dataset, config, partition, instrument, prefix):
    from .research import study_costs

    source_package, code = _source_package()
    environment = _environment()
    dataset_bytes = canonical(dataset.to_dict())
    window = {"start": timestamp(dataset.sessions[0].opens_at.isoformat()),
              "end": timestamp((dataset.sessions[-1].closes_at + timedelta(microseconds=1)).isoformat())}
    available = max(timestamp(bar.available_at.isoformat()) for bar in dataset.bars)
    dataset_as_of = max(available, window["end"])
    dataset_artifact = registry.artifact(project, "Chronos · Tagesdaten", dataset_bytes, media=STUDY_MEDIA,
                                         request_id=f"{prefix}:data-bytes")
    source = registry.define(project, "source", "Chronos · Datenherkunft", {
        "provider": dataset.source_id,
        "license": "synthetic-project-fixture" if partition == "fixture" else "development-manifest-reference",
        "retrieved_at": available,
        "timestamp_basis": "latest_recorded_bar_availability",
        "data_mode": dataset.data_mode,
    }, request_id=f"{prefix}:source")
    version = registry.define(project, "dataset", "Chronos · versionierte Tagesdaten", {
        "source": reference(source), "artifact": reference(dataset_artifact), "partition": partition,
        "synthetic": partition == "fixture", "window": window, "as_of": dataset_as_of,
        "transform": "chronos.dataset/v1", "data_mode": dataset.data_mode, "instrument_id": instrument,
        "dataset_version": dataset.dataset_version, "data_sha256": sha256(dataset_bytes),
        "calendar_version": dataset.calendar_version, "price_basis": dataset.price_basis,
    }, request_id=f"{prefix}:dataset")
    args = json.loads(canonical(dataclasses.asdict(config)))
    source_artifact = registry.artifact(project, "Chronos · Quellstand", source_package, media="application/zip",
                                        zone="B", request_id=f"{prefix}:code")
    family = registry.define(project, "family", "Long/Cash · Volatilitätsfilter", {
        "mechanism": "Trendfolge mit vorab definierter Volatilitätsbedingung",
    }, request_id=f"{prefix}:family")
    strategy = registry.define(project, "strategy", "Long/Cash · Chronos-Baseline", {
        "family": reference(family), "structure": {
            "adapter": ADAPTER, "instrument_id": instrument, "baseline": "long_when_close_above_sma_200",
            "filter": "halve_baseline_when_rv20_above_training_q75", "eligibility": "next_eligible_open",
        },
    }, request_id=f"{prefix}:strategy")
    hypothesis = registry.define(project, "hypothesis", f"{STUDY_ID} · Volatility Regimes", {
        "question": "Erhöht die registrierte Volatilitätsregel den mittleren täglichen Nettoertrag?",
        "rationale": "Der Filter verändert die Exposition bei hoher realisierter Volatilität.",
        "null": "Die gepaarte Nettoverbesserung erreicht die registrierte wirtschaftliche Schwelle nicht.",
        "alternative": "Die gepaarte Nettoverbesserung überschreitet die registrierte Schwelle.",
        "scope": f"{instrument} · {partition} · exploratory",
        "primary_endpoint": ENDPOINT,
        "rejection_criteria": "Die registrierte Effekt- und Unsicherheitsschwelle wird nicht überschritten.",
    }, request_id=f"{prefix}:hypothesis")
    protocol = registry.define(project, "protocol", f"{STUDY_ID} · Prüfplan", {
        "method": ADAPTER, "window": window, "dataset": reference(version), "primary_endpoint": ENDPOINT,
        "benchmark": "original_strategy_and_matched_exposure", "costs": dataclasses.asdict(study_costs()),
        "parameters": args, "seed": config.seed, "validation_profile": CHECK_PROFILE,
        "code": code, "source_package": reference(source_artifact), "environment": environment,
        "tolerances": {ENDPOINT: {"absolute": 1e-12, "relative": 1e-10}},
    }, request_id=f"{prefix}:protocol")
    registration = registry.register(project, reference(hypothesis), reference(protocol),
                                     request_id=f"{prefix}:register")
    experiment = registry.experiment(project, hypothesis["title"], "exploratory", reference(hypothesis),
                                     reference(protocol), reference(version), registration=reference(registration),
                                     strategy=reference(strategy), request_id=f"{prefix}:experiment")
    inputs = {"parameters": args, "seed": config.seed, "adapter": ADAPTER, "environment": environment,
              "code": code, "source_package": reference(source_artifact), "cost_model": protocol["body"]["costs"]}
    return version, registration, experiment, inputs


def _artifact_payload(registry, artifact_ref):
    row = registry.get(artifact_ref["id"], artifact_ref["version"], "artifact")
    require(reference(row) == artifact_ref, "Artefaktversion kann nicht belegt werden.", "integrity_error")
    content = registry.artifact_bytes(row["id"])
    require(sha256(content) == row["body"]["sha256"], "Artefaktprüfsumme weicht ab.", "integrity_error")
    return json.loads(content)


def _execute(registry, experiment, dataset, config, instrument, inputs, prefix):
    from .core import Dataset
    from .research import run_study

    initial = registry.start(experiment["id"], inputs, request_id=f"{prefix}:start")
    run = registry.get(initial["id"], kind="run")
    if run["body"]["status"] != "started":
        return run
    run_id = initial["id"]
    try:
        persisted = Dataset.from_dict(_artifact_payload(registry, dataset["body"]["artifact"]))
        require(persisted.dataset_version == dataset["body"]["dataset_version"],
                "Registrierte Datenversion weicht vom Studienartefakt ab.", "integrity_error")
        result = run_study(persisted, instrument=instrument, config=config)
        require(isinstance(result, dict) and {"primary", "placebo", "folds", "seed"} <= result.keys(),
                "Studienergebnis entspricht nicht dem Artefaktvertrag.")
        artifacts = {}
        artifact = registry.artifact(run["project"], "Chronos · vollständiger Studienlauf", canonical(result),
                                     media=STUDY_MEDIA, zone="B", request_id=f"{prefix}:result")
        artifacts["study"] = reference(artifact)
        if result.get("models"):
            manifest = {
                "schema_version": 1, "dataset_ref": reference(dataset), "training_run_start_ref": reference(initial),
                "inputs": inputs, "models": result["models"],
            }
            model_artifact = registry.artifact(run["project"], "Chronos · eingefrorene Modellversionen",
                                               canonical(manifest), media=STUDY_MEDIA, zone="B",
                                               request_id=f"{prefix}:models")
            artifacts["models"] = reference(model_artifact)
    except KeyboardInterrupt:
        registry.finalize(run_id, "aborted", "aborted", failures=["TECH-03"], reason="Chronos-Lauf unterbrochen.",
                          request_id=f"{prefix}:aborted")
        raise
    except Exception as error:
        return registry.finalize(run_id, "failed", "invalid", failures=["TECH-01"],
                                 reason=f"Chronos-Lauf fehlgeschlagen ({type(error).__name__}).",
                                 request_id=f"{prefix}:failed")
    delta = (result.get("primary") or {}).get("mean_daily_delta")
    metric = {"value": delta, "unit": "fraction_per_session"}
    if type(delta) not in (int, float) or not math.isfinite(delta):
        metric.update(value=None, missing="insufficient_paired_observations")
    return registry.finalize(run_id, "completed", "inconclusive", metrics={ENDPOINT: metric}, artifacts=artifacts,
                             failures=["STAT-01"], reason="Explorativer Lauf ohne unabhängige Bestätigung.",
                             request_id=f"{prefix}:finish")


def _validate(registry, dataset, run):
    actor = Actor(VALIDATOR, "validator", frozenset({run["project"]}))
    validator = Registry(registry.store.root, actor)
    terminal = validator.get(run["id"], run["version"], "run")
    require(reference(terminal) == reference(run) and terminal["body"]["status"] == "completed",
            "Aegis benötigt einen gültigen Abschlusslauf.", "invalid_transition")
    experiment_ref = terminal["body"]["experiment"]
    experiment = validator.get(experiment_ref["id"], experiment_ref["version"], "experiment")
    require(reference(experiment) == experiment_ref and experiment["body"]["dataset"] == reference(dataset),
            "Aegis-Prüfauftrag bindet einen anderen Datenstand.", "version_conflict")
    result_artifact = terminal["body"]["artifacts"]["study"]
    result = _artifact_payload(validator, result_artifact)
    data = _artifact_payload(validator, dataset["body"]["artifact"])
    inputs = terminal["body"]["inputs"]
    checks = validate_study(data, inputs["parameters"], result, dataset_version=dataset["body"]["dataset_version"],
                            costs=inputs["cost_model"])
    evidence = []
    for check in checks:
        evidence_id = f"{run['id']}:{CHECK_PROFILE}:{check['test']}"
        previous = validator.search(run["project"], kind="validation_result", text=evidence_id, limit=2)
        existing = next((record for record in previous if record["body"]["id"] == evidence_id), None)
        payload = {**check, "profile": CHECK_PROFILE,
                   "dataset_ref": reference(dataset), "result_artifact": result_artifact,
                   "scope": "registered_exploratory_technical", "independent_host": False}
        if existing:
            require(existing["body"]["run"] == reference(terminal) and existing["body"]["payload"] == payload,
                    "Vorhandene Aegis-Evidenz bindet einen anderen Prüfstand.", "version_conflict")
            evidence.append(existing)
            continue
        evidence.append(dispatch(validator, "store_validation", {"project": run["project"], "envelope": {
            "contract_version": 1, "record_type": "validation_result", "id": evidence_id,
            "created_at": now(), "run": reference(terminal), "payload": payload,
        }}))
    return result, evidence


def _report(run, dataset, registration, result, evidence):
    scope = "SYNTHETISCH" if run["body"]["partition"] == "fixture" else "EXPLORATIV"
    refs = [
        ("Registrierung", reference(registration)), ("Datenversion", reference(dataset)), ("Lauf", reference(run))
    ]
    lines = [f"# {STUDY_ID} · Additional Value of Volatility Regimes", "", f"**{scope}**", ""]
    for name, ref in refs:
        lines.append(f"- {name} `{ref['id']}` v{ref['version']} · SHA-256 `{ref['sha256']}`")
    lines.extend(["", "## Ergebnis", "", f"- Ausführung `{run['body']['status']}`",
                  f"- Forschungsurteil `{run['body']['outcome']}`"])
    if run["body"].get("reason"):
        lines.append(f"- {run['body']['reason']}")
    if result:
        primary = result["primary"]
        placebo = result["placebo"]
        lines.extend([
            f"- Vergleiche aus {len(result['folds'])} Walk-forward-Blöcken und "
            f"{primary['observations']} gemeinsam bewerteten Handelssitzungen.",
            f"- Nettoeffekt B minus A pro Sitzung **{_percentage(primary.get('mean_daily_delta'))}**. "
            f"Arithmetisch annualisiert **{_percentage(primary.get('annualized_delta'))}**.",
            f"- {placebo['matched']} gematchte Placebos. Auswertungsstatus `{placebo['status']}`.",
        ])
        if interval := primary.get("daily_interval"):
            lines.append(f"- 95-%-Intervall pro Sitzung von {_percentage(interval[0])} bis {_percentage(interval[1])}.")
        if stress := result.get("stress"):
            lines.append("- Nettoeffekt pro Sitzung unter Kostenstress. " + ", ".join(
                f"{multiplier}× {_percentage(effect['mean_daily_delta'])}" for multiplier, effect in stress.items()
            ) + ".")
        if costs := result.get("cost_model"):
            lines.append(f"- Kosten je Umschichtung aus {_percentage(costs['gebuehr_prozent'])} Provision, "
                         f"{_percentage(costs['spread'])} Gesamtspread und {_percentage(costs['slippage'])} Slippage "
                         f"plus {costs['gebuehr_fix']:g} fixe Geldeinheiten je Order.")
        study = run["body"]["artifacts"]["study"]
        lines.extend(["", "## Reproduktion", "", f"- Runner `{ADAPTER}` und Seed `{result['seed']}`.",
                      f"- Studienartefakt `{study['id']}` v{study['version']} · SHA-256 `{study['sha256']}`.",
                      "- Parameter, Datenstand, Kalender und Quellstand sind über die Laufreferenz festgeschrieben."])
    lines.extend(["", "## Aegis-Prüfung", ""])
    for record in evidence:
        item = record["body"]["payload"]
        lines.append(f"- `{item['test']}` · **{item['status']}** · {item['reason']} · "
                     f"`{record['id']}` v{record['version']} · SHA-256 `{record['sha256']}`")
    if not evidence:
        lines.append("Für diesen Lauf liegt kein Prüfbeleg vor.")
    lines.extend(["", "## Aussagegrenzen", "",
                  "Die lokalen Prüfungen binden technische Evidenz an den Lauf. Die Registrierungs- und "
                  "Validierungsrollen sind lokal getrennt. Der Lauf begründet keine bestätigte Marktwirkung "
                  "und keine Handelsfreigabe."])
    return "\n".join(lines) + "\n"


def _percentage(value):
    return f"{value:.4%}" if value is not None else "offen"


def _publish(registry, run, dataset, registration, result, evidence, prefix):
    project = run["project"]
    report = _report(run, dataset, registration, result, evidence)
    artifact = registry.artifact(project, "Chronos · reproduzierbarer Forschungsbericht", report.encode("utf-8"),
                                 media="text/markdown", zone="B", request_id=f"{prefix}:report")
    if result is None:
        return report, artifact, None
    run_ref = reference(run)
    adapter = Registry(registry.store.root, Actor("module.chronos", "adapter", frozenset({project})))
    record = {"contract_version": 1, "record_type": "regime", "id": run["id"], "version": run["version"],
              "study_id": STUDY_ID, "run_ref": run_ref, "dataset_ref": reference(dataset),
              "report_ref": reference(artifact), "data_mode": dataset["body"]["data_mode"],
              "study_result_ref": run["body"]["artifacts"]["study"],
              "model_versions_ref": run["body"]["artifacts"].get("models")}
    published = module_record(adapter, project, "Chronos", record,
                              namespace="fixture" if run["body"]["partition"] == "fixture" else "development")
    return report, artifact, published


def run_registered_study(home, dataset, config=None, *, request_id, instrument=None) -> dict:
    """Run a local exploratory study with an immutable registration and separate Aegis evidence."""
    from .core import Dataset
    from .research import StudyConfig

    require(isinstance(dataset, Dataset) and bool(dataset.sessions and dataset.bars),
            "Chronos benötigt ein nicht leeres Tagesdatenobjekt.")
    config = StudyConfig() if config is None else config
    require(isinstance(config, StudyConfig), "Ein gültiger registrierbarer Studienentwurf ist erforderlich.")
    instrument = dataset.instrument_id if instrument is None else instrument
    require(instrument == dataset.instrument_id, "Instrument und Datenmanifest stimmen nicht überein.")
    identifier(request_id)
    partition = _partition(dataset)
    prefix = f"chronos:{digest(request_id)}"
    home = Path(home)
    operator = Registry(home, Actor("chronos.local.operator", "operator"))
    operator.initialize("fixture" if partition == "fixture" else "research")
    try:
        with exklusiver_lauf(home / f"{prefix.removeprefix('chronos:')}.chronos.lock"):
            project = operator.project("Chronos · Regimeforschung", request_id="chronos.project.v1")
            registry = Registry(home, Actor(RESEARCHER, "researcher", frozenset({project["id"]})))
            version, registration, experiment, inputs = _register(
                registry, project["id"], dataset, config, partition, instrument, prefix,
            )
            run = _execute(registry, experiment, version, config, instrument, inputs, prefix)
            if run["body"]["status"] == "completed":
                result, evidence = _validate(registry, version, run)
            else:
                result, evidence = None, []
            report, artifact, published = _publish(registry, run, version, registration, result, evidence, prefix)
    except SystemExit as error:
        raise ResearchError("unavailable", "Der registrierte Chronos-Auftrag wird bereits bearbeitet.") from error
    checks = [{key: item["body"]["payload"][key] for key in ("test", "status", "reason")} for item in evidence]
    return {"study_id": STUDY_ID, "partition": partition, "purpose": "exploratory",
            "project_ref": reference(project), "registration_ref": reference(registration),
            "dataset_ref": reference(version), "experiment_ref": reference(experiment), "run_ref": reference(run),
            "status": run["body"]["status"], "outcome": run["body"]["outcome"], "study_result": result,
            "validation": checks, "validation_refs": [reference(item) for item in evidence],
            "report_ref": reference(artifact), "publication_ref": reference(published) if published else None,
            "report": report}
