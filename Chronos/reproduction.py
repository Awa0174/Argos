"""Recompute an exact published study from its registered inputs."""

from Mnemosyne.core import Actor, canonical, require, sha256
from Mnemosyne.registry import Registry
from Mnemosyne.storage import reference

from .core import Dataset
from .integration import _artifact_payload, _environment, _source_package
from .research import StudyConfig, run_study


def _read_reference(registry, ref, kind):
    row = registry.get(ref["id"], ref["version"], kind)
    require(reference(row) == ref, "Registrierte Referenz stimmt nicht überein.", "integrity_error")
    return row


def verify_reproduction(home, projection):
    """Verify provenance and compare canonical outputs without changing the registered run."""
    project = projection["project_ref"]
    registry = Registry(home, Actor("chronos.reproducer", "researcher", frozenset({project["id"]})))
    _read_reference(registry, project, "project")
    run = _read_reference(registry, projection["run_ref"], "run")
    body = run["body"]
    require(body["status"] == "completed" and body["partition"] in {"fixture", "development"},
            "Reproduktion benötigt einen abgeschlossenen und zugelassenen Chronos-Lauf.")
    inputs = body["inputs"]
    require(inputs["code"] == _source_package()[1] and inputs["environment"] == _environment(),
            "Reproduktion benötigt den registrierten Quellstand und die ursprüngliche Umgebung.",
            "missing_provenance")
    experiment = _read_reference(registry, body["experiment"], "experiment")
    registered = _read_reference(registry, experiment["body"]["dataset"], "dataset")
    data = Dataset.from_dict(_artifact_payload(registry, registered["body"]["artifact"]))
    require(data.dataset_version == registered["body"]["dataset_version"],
            "Die normalisierte Datenversion weicht ab.", "integrity_error")
    archived = _artifact_payload(registry, body["artifacts"]["study"])
    actual = run_study(data, config=StudyConfig(**inputs["parameters"]))
    original_digest = sha256(canonical(archived))
    rerun_digest = sha256(canonical(actual))
    require(original_digest == rerun_digest, "Der reproduzierte Studienlauf weicht ab.", "integrity_error")
    return {"run_ref": reference(run), "dataset_version": data.dataset_version,
            "study_sha256": rerun_digest, "status": "identical"}
