from __future__ import annotations

import json
from datetime import date

from . import research
from .common import ROOT, db_time, json_bytes, require_id, sha256, utc_now, utc_time, validate_record, wire_time
from .storage import Database, one


def _fingerprint(hypothesis: dict) -> str:
    event = hypothesis["event_selection"]
    simulation = hypothesis["simulation"]
    validation = hypothesis["validation"]
    return sha256(json_bytes({
        "event": {key: event[key] for key in ("event_type", "taxonomy_version", "expectation_basis")},
        "universe": hypothesis["universe"]["sha256"], "benchmark": hypothesis["benchmark"],
        "prediction": hypothesis["prediction"], "requirements": sorted(hypothesis["data_requirements"]),
        "simulation": {key: value["sha256"] if isinstance(value, dict) else value for key, value in simulation.items()},
        "validation": {key: value["sha256"] if key == "method_plan" else value
                       for key, value in validation.items() if key != "rejection_criteria"},
    }))


class Registry:
    def __init__(self, database: Database):
        self.db = database

    def put_artifact(self, identifier: str, data) -> dict:
        with self.db.transaction() as cursor:
            return self.db.put_artifact(cursor, identifier, data)

    def register(self, proposal: dict) -> dict:
        if not isinstance(proposal, dict):
            raise ValueError("Eine Hypothese benötigt ein JSON-Objekt.")
        identifier = require_id(proposal.get("hypothesis_id"))
        with self.db.transaction(lock="hypotheses") as cursor:
            existing = one(cursor, "SELECT registered_at,design_sha256 FROM hypotheses WHERE hypothesis_id=%s", (identifier,))
            registered = existing["registered_at"] if existing else db_time(utc_now())
            design = {**proposal, "registered_at": wire_time(registered)}
            validate_record(design, "hypothesis")
            bounds = design["validation"]["development_window"]
            if not date.fromisoformat(bounds["start"]) < date.fromisoformat(bounds["end_exclusive"]) <= date.fromisoformat(design["validation"]["holdout_start"]):
                raise ValueError("Das Entwicklungsfenster muss vor dem gesperrten Holdout enden.")
            if existing:
                if existing["design_sha256"] != sha256(json_bytes(design)):
                    raise ValueError("Die Hypothese ist bereits registriert. Eine Variante benötigt eine neue ID.")
                self.db.blobs.get(existing["design_sha256"])
                return {"hypothesis_id": identifier, "design_sha256": existing["design_sha256"], "existing": True}
            fingerprint = _fingerprint(design)
            duplicate = one(cursor, "SELECT hypothesis_id FROM hypotheses WHERE design_fingerprint=%s", (fingerprint,))
            if duplicate:
                raise ValueError(f"Gleiches ausführbares Design bereits registriert: {duplicate['hypothesis_id']}.")
            parent_id = design.get("parent_id")
            if parent_id:
                parent = one(cursor, "SELECT family_id FROM hypotheses WHERE hypothesis_id=%s", (parent_id,))
                if not parent or parent["family_id"] != design["family_id"]:
                    raise ValueError("Die Vorgängerhypothese muss in derselben Forschungsfamilie liegen.")
            raw = json_bytes(design)
            digest = self.db.blobs.put(raw)
            cursor.execute(
                "INSERT INTO hypotheses (hypothesis_id,family_id,parent_id,contract_version,design_sha256,design_fingerprint,design_json,registered_at) "
                "VALUES (%s,%s,%s,1,%s,%s,%s,%s)",
                (identifier, design["family_id"], parent_id, digest, fingerprint, raw.decode(), registered),
            )
        return {"hypothesis_id": identifier, "design_sha256": digest, "existing": False}

    def _design(self, cursor, hypothesis_id: str) -> tuple[dict, str]:
        row = one(cursor, "SELECT design_sha256 FROM hypotheses WHERE hypothesis_id=%s", (require_id(hypothesis_id),))
        if not row:
            raise ValueError(f"Hypothese {hypothesis_id} fehlt.")
        digest = row["design_sha256"]
        design = json.loads(self.db.blobs.get(digest))
        validate_record(design, "hypothesis")
        return design, digest

    def _parameters(self, cursor, design: dict) -> tuple[dict, dict, dict, dict]:
        simulation = design["simulation"]
        refs = [design["universe"], simulation["cost_model"], simulation["capital_rule"], design["validation"]["method_plan"]]
        contents = [self.db.get_artifact(cursor, ref) for ref in refs]
        if not all(isinstance(item, dict) for item in contents):
            raise ValueError("Universum, Kosten, Kapitalregel und Methodenplan benötigen JSON-Objekte.")
        return tuple(contents)

    def freeze(self, hypothesis_id: str, reviewer: str) -> dict:
        if not isinstance(reviewer, str) or not reviewer.strip():
            raise ValueError("Die Sperre braucht einen Namen für die Forschungsfreigabe.")
        with self.db.transaction(lock="hypotheses") as cursor:
            design, digest = self._design(cursor, hypothesis_id)
            self._parameters(cursor, design)
            lock = one(cursor, "SELECT locked_at,approved_by FROM hypothesis_locks WHERE hypothesis_id=%s", (hypothesis_id,))
            if not lock:
                lock = {"locked_at": db_time(utc_now()), "approved_by": reviewer.strip()}
                cursor.execute(
                    "INSERT INTO hypothesis_locks (hypothesis_id,design_sha256,locked_at,approved_by) VALUES (%s,%s,%s,%s)",
                    (hypothesis_id, digest, lock["locked_at"], lock["approved_by"]),
                )
        return {"hypothesis_id": hypothesis_id, "locked_at": wire_time(lock["locked_at"]), "reviewer": lock["approved_by"]}

    def _bind_evidence(self, cursor, hypothesis: dict, dataset: dict, mode: str) -> list:
        as_of = db_time(utc_time(dataset["as_of"]))
        if as_of > db_time(utc_now()):
            raise ValueError("Der Datenstichtag liegt in der Zukunft.")
        selected = []
        for item in dataset["events"]:
            event_id = require_id(item["event_id"])
            version = item["event_version"]
            if type(version) is not int or version < 1:
                raise ValueError("Jedes Ereignis braucht eine gültige Oracle-Fassung.")
            if mode == "prospective":
                shadow = one(
                    cursor, "SELECT event_version,observed_at FROM shadow_observations WHERE hypothesis_id=%s AND event_id=%s",
                    (hypothesis["hypothesis_id"], event_id),
                )
                if not shadow or shadow["event_version"] != version or shadow["observed_at"] > as_of:
                    raise ValueError("Prospektive Ereignisse müssen im Shadow-Betrieb protokolliert sein.")
            event = one(
                cursor, "SELECT event_type,taxonomy_version,status,available_at,processed_at,recorded_at FROM events "
                "WHERE event_id=%s AND event_version=%s AND recorded_at<=%s AND available_at<=%s",
                (event_id, version, as_of, as_of),
            )
            latest = one(
                cursor, "SELECT MAX(event_version) AS event_version FROM events WHERE event_id=%s AND recorded_at<=%s",
                (event_id, as_of),
            )
            if (not event or event["status"] != "verified"
                    or event["taxonomy_version"] != hypothesis["event_selection"]["taxonomy_version"]
                    or (mode == "development" and latest["event_version"] != version)):
                raise ValueError(f"Die verwendete Ereignisfassung ist am Stichtag unbelegt oder überholt: {event_id}.")
            evidence = one(
                cursor, "SELECT MIN(d.first_seen_at) AS first_seen_at,MAX(d.available_at) AS evidence_available_at "
                "FROM event_evidence AS e JOIN raw_documents AS d ON d.document_id=e.document_id "
                "WHERE e.event_id=%s AND e.event_version=%s AND e.stance='supports' AND d.recorded_at<=%s",
                (event_id, version, as_of),
            )
            if not evidence or not evidence["first_seen_at"] or not evidence["evidence_available_at"]:
                raise ValueError(f"Dem Ereignis {event_id} fehlt ein zeitgerechter Beleg.")
            ready = max(event["available_at"], event["processed_at"], event["recorded_at"], evidence["evidence_available_at"])
            if mode == "prospective":
                ready = max(ready, shadow["observed_at"])
            selected.append({
                "event_id": event_id, "cluster_id": event_id, "entry_session": item["entry_session"],
                "event_type": event["event_type"], "status": event["status"], "available_at": wire_time(ready),
                "processed_at": wire_time(event["processed_at"]), "recorded_at": wire_time(event["recorded_at"]),
                "first_seen_at": wire_time(evidence["first_seen_at"]),
                "evidence_available_at": wire_time(evidence["evidence_available_at"]),
            })
        return selected

    def _evaluate(self, cursor, design: dict, dataset: dict, mode: str, seed: int) -> dict:
        try:
            universe, costs, capital, plan = self._parameters(cursor, design)
            if dataset["target"] not in universe["targets"] or universe["benchmark"] != design["benchmark"]:
                raise ValueError("Zielreihe oder Benchmark entsprechen nicht dem registrierten Universum.")
            if capital.get("allocation") != "one_position_no_leverage":
                raise ValueError("Die Kapitalregel muss eine Einzelposition ohne Hebel vorgeben.")
            inputs = {**dataset, "cost_bps": costs["cost_bps"], "plan": plan}
            if mode in {"fixture", "development"} and "out_of_sample_start" in plan:
                inputs["out_of_sample_start"] = plan["out_of_sample_start"]
            elif mode == "development":
                raise ValueError("Der Methodenplan braucht einen unveränderlichen OOS-Stichtag.")
            if mode != "fixture":
                if not isinstance(dataset.get("provenance"), dict) or not all(
                    isinstance(dataset["provenance"].get(key), str) and dataset["provenance"][key].strip()
                    for key in ("prices", "calendar")
                ):
                    raise ValueError("Der Datenstand braucht die Herkunft von Kursen und Handelssitzungen.")
                inputs["events"] = self._bind_evidence(cursor, design, inputs, mode)
            return research.validate(design, inputs, seed=seed, mode=mode)
        except (ValueError, KeyError, TypeError) as error:
            return {"outcome": "blocked", "checks": dict.fromkeys(research.CHECKS, "not_run"),
                    "reasons": [str(error) if isinstance(error, ValueError) else "Der Datenstand oder der Methodenplan ist unvollständig."],
                    "metrics": {}}

    def run(self, hypothesis_id: str, dataset: dict, *, mode: str, seed: int = 0) -> dict:
        if mode not in {"fixture", "development", "prospective"} or type(seed) is not int or not 0 <= seed <= 4_294_967_295:
            raise ValueError("Ungültiger Prüfmodus oder Seed.")
        if (mode == "fixture") != self.db.settings.demo:
            raise ValueError("Fixture-Prüfungen laufen ausschließlich in der separaten Demo-Datenbank.")
        if not isinstance(dataset, dict):
            raise ValueError("Ein Studiendatenstand benötigt ein JSON-Objekt.")
        snapshot_sha = sha256(json_bytes(dataset))
        request_id = "req-" + sha256(json_bytes([hypothesis_id, snapshot_sha, mode, seed]))
        with self.db.transaction(lock=request_id) as cursor:
            previous = one(cursor, "SELECT result_json FROM validation_results WHERE request_id=%s ORDER BY result_version DESC LIMIT 1", (request_id,))
            if previous:
                result = json.loads(previous["result_json"])
                self.db.blobs.get(snapshot_sha)
                self.db.blobs.get(result["design_sha256"])
                self.db.blobs.get(result["request_sha256"])
                self.db.get_artifact(cursor, result["run_record"])
                return result
            hypothesis, digest = self._design(cursor, hypothesis_id)
            lock = one(cursor, "SELECT locked_at FROM hypothesis_locks WHERE hypothesis_id=%s AND design_sha256=%s", (hypothesis_id, digest))
            if not lock:
                raise ValueError("Die Hypothese muss vor der Prüfung gesperrt sein.")
            manifest = self.db.put_artifact(cursor, "data-" + snapshot_sha, dataset)
            request = {
                "record_type": "validation_request", "contract_version": 1, "request_id": request_id,
                "hypothesis_id": hypothesis_id, "design_sha256": digest, "mode": mode, "data_manifest": manifest,
                "requested_at": wire_time(utc_now()), "seed": seed,
            }
            validate_record(request, "validation_request")
            request_sha = self.db.blobs.put(json_bytes(request))
            cursor.execute(
                "INSERT INTO experiments (request_id,hypothesis_id,design_sha256,request_sha256,manifest_sha256,mode,seed,requested_at) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (request_id, hypothesis_id, digest, request_sha, snapshot_sha, mode, seed, db_time(request["requested_at"])),
            )
            evaluation = self._evaluate(cursor, hypothesis, dataset, mode, seed)
            run = {"engine": "oracle-standalone-v1", "request": request,
                   "research_code_sha256": sha256((ROOT / "research.py").read_bytes()), **evaluation}
            report = self.db.put_artifact(cursor, "run-" + request_id[4:], run)
            result = {
                "record_type": "validation_result", "contract_version": 1, "request_id": request_id, "request_sha256": request_sha,
                "hypothesis_id": hypothesis_id, "design_sha256": digest, "manifest_sha256": snapshot_sha, "mode": mode,
                "result_version": 1, "argos_run_id": "oracle-" + request_id[4:], "outcome": evaluation["outcome"],
                "checks": evaluation["checks"], "reasons": evaluation["reasons"], "run_record": report,
                "completed_at": wire_time(utc_now()),
            }
            validate_record(result, "validation_result")
            cursor.execute(
                "INSERT INTO validation_results (request_id,result_version,argos_run_id,outcome,result_json,recorded_at) "
                "VALUES (%s,1,%s,%s,%s,%s)",
                (request_id, result["argos_run_id"], result["outcome"], json_bytes(result).decode(), db_time(result["completed_at"])),
            )
        return result
