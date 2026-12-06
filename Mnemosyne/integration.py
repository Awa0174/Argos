from __future__ import annotations

from .core import ResearchError, digest, identifier, require, timestamp, words
from .storage import reference

MODULE_TYPES = {
    "Oracle": {"source", "document", "event", "hypothesis", "validation_request", "validation_result"},
    "Prometheus": {"publication", "replication"},
    "Chronos": {"dataset", "regime"},
    "Nexus": {"relationship"},
    "Hydra": {"strategy"},
    "Psyche": {"behavior_study"},
    "Hermes": {"cost_model", "execution_measurement"},
    "Helios": {"portfolio_study", "benchmark"},
    "Cassandra": {"indicator", "stress_result"},
    "Atlas": {"source", "dataset"},
    "Eden": {"simulation"},
}


def external(registry, project, source, key, fingerprint, kind, title, body, *, zone="B", request_id=None):
    """Append one version of an external record, preserving its original digest and namespace."""
    identifier(source)
    require(kind in {"module_record", "legacy_record", "migration_report"}, "Ungültiger externer Objekttyp.")
    require(isinstance(key, str) and 0 < len(key) <= 1000, "Ungültige externe Schlüsselidentität.")
    require(isinstance(fingerprint, str) and len(fingerprint) == 64, "Externe Prüfsumme erforderlich.")
    actor, store = registry.actor, registry.store
    actor.allow(project, zone, {"operator", "adapter"} if zone in ("A", "B") else {"operator", "validator"})

    def apply(db):
        store.get(db, actor, project, kind="project")
        previous = db.execute("SELECT id,version,sha256 FROM aliases WHERE project=? AND source=? AND external_key=?",
                              (project, source, key)).fetchone()
        if previous:
            require(previous["sha256"] == fingerprint, "Abweichender Inhalt für dieselbe externe Identität.",
                    "version_conflict")
            return store.get(db, actor, previous["id"], previous["version"])
        row = store.put(db, actor, kind=kind, project=project, zone=zone, title=title,
                        body={"source_system": source, "external_key": key, "source_sha256": fingerprint, **body})
        db.execute("INSERT INTO aliases VALUES (?,?,?,?,?,?)",
                   (project, source, key, fingerprint, row["id"], row["version"]))
        return row

    request_id = request_id or f"external:{digest([project, source, key])}"
    return store.command(actor, f"{kind}.imported", {"project": project, "source": source, "key": key,
                         "sha256": fingerprint, "kind": kind, "zone": zone, "body": body}, apply, request_id)


def module_record(registry, project, module, record, *, namespace="fixture"):
    require(isinstance(record, dict) and record.get("contract_version") == 1, "Vertragsversion 1 erforderlich.")
    require(module in MODULE_TYPES and record.get("record_type") in MODULE_TYPES[module], "Unbekannter Modultyp.")
    require(registry.actor.role == "operator"
            or (registry.actor.role == "adapter" and registry.actor.name == f"module.{module.casefold()}"),
            "Modulidentität stimmt nicht.", "forbidden")
    identifier(namespace)
    kind = record["record_type"]
    if module == "Oracle":
        from Oracle.common import validate_record
        try:
            validate_record(record, kind)
        except ValueError as error:
            raise ResearchError("invalid_input", str(error)) from error
        keys = {
            "source": ("source_id", "source_version"), "document": ("document_id",), "event": ("event_id", "event_version"),
            "hypothesis": ("hypothesis_id",), "validation_request": ("request_id",),
            "validation_result": ("request_id", "argos_run_id", "result_version"),
        }[kind]
        identity = [record[k] for k in keys]
    else:
        identity = [identifier(record.get("id")), record.get("version")]
        require(type(identity[-1]) is int and identity[-1] > 0, "Modulversion fehlt.")
    result = external(registry, project, module, f"{namespace}:{kind}:{digest(identity)}", digest(record),
                      "module_record", f"{module} · {kind}", {"namespace": namespace, "record": record})
    return result


class Aegis:
    """Versioned local evidence contract for a trusted Aegis actor."""

    def __init__(self, registry):
        require(registry.actor.role == "validator", "Validierungsidentität erforderlich.", "forbidden")
        self.registry = registry
        self.store = registry.store
        self.actor = registry.actor

    def resolve(self, project, ref, kind):
        with self.store.connect() as db:
            return self.registry.resolve(db, project, "C", ref, kind)

    def list_trials(self, project, family, until):
        family_id = identifier(family)
        self.actor.allow(project, "B", {"validator"})
        until = timestamp(until)
        from .storage import SELECT, unpack
        with self.store.connect() as db:
            query = SELECT + """
                JOIN attempts a ON a.run_id=o.id
                JOIN versions exp ON exp.id=a.experiment AND exp.version=1
                JOIN versions strat ON strat.id=json_extract(exp.body, '$.strategy.id')
                    AND strat.version=json_extract(exp.body, '$.strategy.version')
                WHERE o.kind='run' AND o.project=? AND o.zone IN ('A','B','C')
                  AND json_extract(strat.body, '$.family.id')=?
                  AND v.version=(SELECT max(x.version) FROM versions x WHERE x.id=o.id AND x.recorded_at<=?)
                ORDER BY v.recorded_at, o.id"""
            records = [unpack(row) for row in db.execute(query, (project, family_id, until))]
        return {"family": family_id, "until": until, "registry_scope": "recorded_mnemosyne_attempts",
                "historical_completeness": "unknown", "trials": records}

    def record(self, project, envelope):
        require(isinstance(envelope, dict) and envelope.get("contract_version") == 1, "Vertragsversion 1 erforderlich.")
        expected = {"contract_version", "record_type", "id", "created_at", "run", "payload"}
        require(set(envelope) == expected, "Ungültiger Aegis-Envelope.")
        kind = envelope["record_type"]
        require(kind in {"validation_result", "validation_decision"}, "Unbekannter Aegis-Datensatz.")
        external_id = identifier(envelope["id"])
        timestamp(envelope["created_at"])
        payload = envelope["payload"]
        require(isinstance(payload, dict), "Ungültige Prüfdetails.")
        self.actor.allow(project, "C", {"validator"})

        def apply(db):
            run = self.registry.resolve(db, project, "C", envelope["run"], "run")
            require(run["body"]["status"] != "started", "Validierung braucht ein Laufresultat.")
            if kind == "validation_result":
                require(payload.get("status") in {"pass", "fail", "inconclusive", "invalid", "aborted"},
                        "Unbekannter Prüfstatus.")
                words(payload.get("test"), "Prüfmethode")
            else:
                status = payload.get("status")
                require(status in {"approved", "denied", "expired", "suspended", "unavailable"},
                        "Unbekannter Entscheidungsstatus.")
                words(payload.get("scope"), "Geltungsbereich")
                if payload.get("expires_at") is not None:
                    timestamp(payload["expires_at"])
                require(status != "approved" or (run["body"]["partition"] != "fixture"
                        and self.store.profile(db) == "research" and run["body"]["outcome"] == "supported"),
                        "Dieser Lauf kann keine aktive Freigabe belegen.", "forbidden")
            row = self.store.put(db, self.actor, kind=kind, project=project, zone="C",
                                 title=f"Aegis · {kind}", body={**envelope, "run": reference(run)})
            self.store.edge(db, self.actor, row, "VALIDATES", run)
            return row

        return self.store.command(self.actor, "validation.completed" if kind == "validation_result" else
                                  "validation.decision_recorded", {"project": project, **envelope}, apply,
                                  f"aegis:{digest(external_id)}")

    def approval(self, project, strategy, protocol, scope, at):
        self.actor.allow(project, "C", {"validator"})
        at = timestamp(at)
        scope = words(scope, "Geltungsbereich")
        with self.store.connect() as db:
            s = self.registry.resolve(db, project, "C", strategy, "strategy")
            p = self.registry.resolve(db, project, "C", protocol, "protocol")
            decisions = db.execute("""SELECT v.id,v.body,v.recorded_at FROM objects o JOIN versions v ON v.id=o.id
                WHERE o.kind='validation_decision' AND o.project=? AND o.zone='C' AND v.recorded_at<=?
                  AND json_extract(v.body, '$.payload.scope')=? ORDER BY v.recorded_at DESC, o.id""", (project, at, scope))
            import json
            for decision in decisions:
                body = json.loads(decision["body"])
                if timestamp(body["created_at"]) > at:
                    continue
                run = self.registry.resolve(db, project, "C", body["run"], "run")
                experiment = self.registry.resolve(db, project, "C", run["body"]["experiment"], "experiment")
                if experiment["body"].get("strategy") != reference(s) or experiment["body"]["protocol"] != reference(p):
                    continue
                status = body["payload"]["status"]
                expiry = body["payload"].get("expires_at")
                if status == "approved" and expiry and timestamp(expiry) <= at:
                    status = "expired"
                return {"status": status, "decision_id": decision["id"], "scope": scope, "as_of": at}
        return {"status": "unavailable", "scope": scope, "as_of": at}

    def publish_summary(self, project, validation, *, scope, group, independent, request_id):
        self.actor.allow(project, "C", {"validator"})
        scope, group = words(scope, "Geltungsbereich"), identifier(group)
        require(type(independent) is bool, "Unabhängigkeit muss ausdrücklich angegeben werden.")

        def apply(db):
            proof = self.registry.resolve(db, project, "C", validation, "validation_result")
            run = self.registry.resolve(db, project, "B", proof["body"]["run"], "run")
            require(proof["owner"] == self.actor.name and proof["body"]["payload"]["status"] == "pass"
                    and run["body"]["partition"] not in ("fixture", "final_holdout"),
                    "Dieser Beleg kann nicht freigegeben werden.", "forbidden")
            body = {"run": reference(run), "scope": scope, "group": group,
                    "independent": independent and self.actor.name != run["owner"], "policy": "aegis-summary-v1"}
            public = self.store.put(db, self.actor, kind="validation_summary", project=project, zone="B",
                                    title="Aegis · freigegebener Nachweis", body=body)
            self.store.edge(db, self.actor, public, "VALIDATES", run)
            self.store.edge(db, self.actor, proof, "RELEASED_AS", public)
            return public

        return self.store.command(self.actor, "validation.summary_released",
                                  dict(project=project, validation=validation, scope=scope, group=group,
                                       independent=independent), apply, request_id)

    def reserve_holdout(self, project, experiment_id, *, request_id):
        self.actor.allow(project, "C", {"validator"})

        def apply(db):
            require(self.store.profile(db) == "fixture", "Realer Holdout-Pfad ist gesperrt.", "forbidden")
            exp = self.store.get(db, self.actor, experiment_id, kind="experiment")
            require(exp["project"] == project and exp["zone"] == "C" and exp["body"]["partition"] == "final_holdout"
                    and exp["body"].get("registration") and exp["body"].get("strategy"),
                    "Reservierung braucht ein registriertes geschütztes Experiment.")
            dataset = self.registry.resolve(db, project, "C", exp["body"]["dataset"], "dataset")
            strategy = self.registry.resolve(db, project, "C", exp["body"]["strategy"], "strategy")
            family = identifier(strategy["body"].get("family", {}).get("id"))
            existing = db.execute("""SELECT dataset_id,dataset_version FROM holdout_reservations
                                    WHERE project=? AND family=?""", (project, family))
            for entry in existing:
                past = self.store.get(db, self.actor, entry["dataset_id"], entry["dataset_version"], "dataset")["body"]
                current = dataset["body"]
                overlaps = max(past["window"]["start"], current["window"]["start"]) < min(
                    past["window"]["end"], current["window"]["end"])
                require(not overlaps, "Testfenster dieser Familie wurde bereits reserviert.", "invalid_transition")
            reservation = self.store.put(db, self.actor, kind="holdout", project=project, zone="C",
                                         title="Holdout-Reservierung", body={"status": "reserved",
                                         "experiment": reference(exp), "dataset": reference(dataset), "family": family})
            db.execute("INSERT INTO holdout_reservations VALUES (?,?,?,?,?)",
                       (project, dataset["id"], dataset["version"], family, reservation["id"]))
            self.store.edge(db, self.actor, reservation, "USES_DATASET", dataset)
            return reservation

        return self.store.command(self.actor, "holdout.reserved", {"project": project, "experiment": experiment_id},
                                  apply, request_id)

    def read_holdout(self, reservation_id, run_id):
        reservation = self.registry.get(reservation_id, kind="holdout")
        self.actor.allow(reservation["project"], "C", {"validator"})
        # A disclosure is one-time even if the caller does not receive the bytes.
        with self.store.connect(write=True) as db:
            require(self.store.profile(db) == "fixture", "Realer Holdout-Pfad ist gesperrt.", "forbidden")
            current = self.store.get(db, self.actor, reservation_id, kind="holdout")
            run = self.store.get(db, self.actor, run_id, kind="run")
            require(current["body"]["status"] == "reserved" and current["owner"] == self.actor.name
                    and run["owner"] == self.actor.name and run["body"]["status"] == "started"
                    and run["body"]["inputs"].get("holdout_reservation", {}).get("id") == reservation_id,
                    "Keine offenstehende Offenlegung für diesen Lauf.", "invalid_transition")
            project = current["project"]
            dataset = self.registry.resolve(db, project, "C", current["body"]["dataset"], "dataset")
            artifact = self.registry.resolve(db, project, "C", dataset["body"]["artifact"], "artifact")
            data = self.store.read_blob(artifact["zone"], artifact["body"])
            result = self.store.put(db, self.actor, kind="holdout", project=project, zone="C", title=current["title"],
                                    body={**current["body"], "status": "consumed", "run": reference(run)},
                                    object_id=reservation_id, prior=1)
            self.store.event(db, self.actor, "holdout.disclosed", result, run_id)
        return data
