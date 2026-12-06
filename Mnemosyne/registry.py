from __future__ import annotations

from .core import Actor, digest, finite, identifier, new_id, now, require, timestamp, words
from .storage import SELECT, Store, reference, unpack

WRITERS = {"researcher", "adapter", "operator"}
EXECUTION_STATES = {"completed", "failed", "aborted"}
OUTCOMES = {"supported", "rejected", "inconclusive", "invalid", "aborted"}
FAILURES = frozenset(f"{prefix}-{i:02d}" for prefix, total in
                     (("STAT", 4), ("ECON", 3), ("ROB", 3), ("DATA", 3), ("TECH", 3))
                     for i in range(1, total + 1))

# Each reference is validated, pinned and stored as a typed graph edge.
DEFINITIONS = {
    "program": (("objective",), {}),
    "question": (("question",), {"program": ("program", "DERIVED_FROM")}),
    "hypothesis": (("question", "rationale", "null", "alternative", "scope", "primary_endpoint",
                    "rejection_criteria"), {"question_ref": ("question", "DERIVED_FROM")}),
    "protocol": (("method", "window", "primary_endpoint", "benchmark", "costs", "tolerances"),
                 {"dataset": ("dataset", "USES_DATASET")}),
    "family": (("mechanism",), {}),
    "strategy": (("structure",), {"family": ("family", "SHARES_MECHANISM"),
                                   "parent": ("strategy", "DERIVED_FROM")}),
    "source": (("provider", "license", "retrieved_at"), {}),
    "dataset": (("partition", "window", "as_of", "transform"), {
        "source": ("source", "DERIVED_FROM"), "artifact": ("artifact", "REFERENCES"),
        "parent": ("dataset", "DERIVED_FROM"),
    }),
    "publication": (("citation", "locator"), {}),
    "task": (("question", "information_value", "readiness", "effort"), {
        "related": (None, "REFERENCES"),
    }),
}


def window(value: dict) -> dict:
    require(isinstance(value, dict) and {"start", "end"} <= value.keys(),
            "Ein Fenster braucht Start und exklusives Ende.")
    start, end = timestamp(value["start"]), timestamp(value["end"])
    require(start < end, "Das Fenster muss chronologisch sein.")
    return {"start": start, "end": end}


class Registry:
    """Local Python API. The calling transport is responsible for authenticating Actor."""

    def __init__(self, path, actor: Actor):
        self.store = Store(path)
        self.actor = actor

    def initialize(self, profile="fixture"):
        require(self.actor.role == "operator", "Nur der Betrieb kann das Register initialisieren.", "forbidden")
        self.store.initialize(profile)

    def get(self, object_id, version=None, kind=None):
        with self.store.connect() as db:
            return self.store.get(db, self.actor, identifier(object_id), version, kind)

    def resolve(self, db, project, zone, value, kind=None):
        require(isinstance(value, dict) and type(value.get("version")) is int and value["version"] > 0,
                "Eine exakte Versionsreferenz ist erforderlich.")
        row = self.store.get(db, self.actor, identifier(value.get("id")), value["version"], kind)
        require(row["project"] == project and row["zone"] <= zone, "Versionsreferenz außerhalb des Bereichs.",
                "not_found")
        require("sha256" not in value or row["sha256"] == value["sha256"],
                "Referenzprüfsumme weicht ab.", "version_conflict")
        return row

    def project(self, title, *, request_id=None, program=None):
        require(self.actor.role in {"researcher", "operator"} and self.actor.projects is None,
                "Diese Rolle kann keine Projekte anlegen.", "forbidden")
        payload = {"title": title, "program": program}

        def apply(db):
            object_id = new_id()
            return self.store.put(db, self.actor, kind="project", project=object_id, zone="A", title=title,
                                  body={"description": words(program, "Beschreibung") if program else ""},
                                  object_id=object_id)

        return self.store.command(self.actor, "project.created", payload, apply, request_id)

    def define(self, project, kind, title, body, *, zone=None, prior=None, request_id=None):
        require(kind in DEFINITIONS and isinstance(body, dict), "Unbekannter Forschungsobjekttyp.")
        default = "B" if kind in {"hypothesis", "protocol", "strategy", "family"} else "A"
        zone = default if zone is None else zone
        require(zone in {"A", "B", "C"} and zone >= default, "Unzulässige Klassifikation.")
        self.actor.allow(project, zone, WRITERS | ({"validator"} if zone == "C" else set()))
        require(zone != "C" or self.actor.role in {"operator", "validator"}, "Zugriff verweigert.", "forbidden")
        required, references = DEFINITIONS[kind]
        require(all(name in body for name in required), f"Pflichtfelder fehlen für {kind}.")

        def apply(db):
            self.store.get(db, self.actor, project, kind="project")
            data = dict(body)
            targets = {}
            for name, (target_kind, relation) in references.items():
                if name in data:
                    target = self.resolve(db, project, zone, data[name], target_kind)
                    targets[name] = (target, relation)
                    data[name] = reference(target)
            self._validate_definition(db, kind, data, zone)
            previous = self.resolve(db, project, zone, prior, kind) if prior else None
            if previous:
                require(previous["owner"] == self.actor.name or self.actor.role == "operator",
                        "Nur der Eigentümer kann eine neue Fassung anlegen.", "forbidden")
            row = self.store.put(db, self.actor, kind=kind, project=project, zone=zone, title=title, body=data,
                                 object_id=previous["id"] if previous else None,
                                 prior=previous["version"] if previous else 0)
            for target, relation in targets.values():
                self.store.edge(db, self.actor, row, relation, target)
            if previous:
                self.store.edge(db, self.actor, row, "SUPERSEDES", previous)
            return row

        payload = {"project": project, "kind": kind, "zone": zone, "title": title, "body": body, "prior": prior}
        event = "dataset.versioned" if kind == "dataset" else f"{kind}.versioned" if prior else f"{kind}.created"
        return self.store.command(self.actor, event, payload, apply, request_id)

    def _validate_definition(self, db, kind, body, zone):
        if kind == "hypothesis":
            for key in DEFINITIONS[kind][0]:
                words(body[key], key)
        if kind in {"protocol", "dataset"}:
            body["window"] = window(body["window"])
        if kind == "protocol":
            for key in ("method", "primary_endpoint", "benchmark"):
                words(body[key], key)
            require(isinstance(body["costs"], dict) and isinstance(body["tolerances"], dict)
                    and body["tolerances"], "Kosten und numerische Toleranzen sind erforderlich.")
            for tolerance in body["tolerances"].values():
                require(isinstance(tolerance, dict) and set(tolerance) == {"absolute", "relative"}
                        and all(finite(v, "Toleranz") >= 0 for v in tolerance.values()), "Ungültige Toleranz.")
        if kind == "dataset":
            require({"source", "artifact"} <= body.keys(), "Datenversion braucht Quelle und Artefakt.")
            require(body["partition"] in ("fixture", "development", "final_holdout", "prospective"),
                    "Unbekannte Datenpartition.")
            body["as_of"] = timestamp(body["as_of"])
            require(body["as_of"] >= body["window"]["end"], "Datenstand liegt vor dem Ende des Datenfensters.")
            if body["partition"] == "final_holdout":
                require(zone == "C" and self.store.profile(db) == "fixture" and body.get("synthetic") is True,
                        "Der lokale Holdout-Pfad unterstützt synthetische Fixtures.", "forbidden")
            if body["partition"] == "fixture":
                require(body.get("synthetic") is True, "Fixture muss als synthetisch gekennzeichnet sein.")
            if body["partition"] in ("development", "prospective"):
                require(body.get("synthetic") is not True, "Synthetische Daten gehören in das Fixture-Profil.")
        if kind == "source":
            words(body["provider"], "Anbieter")
            words(body["license"], "Lizenz")
            body["retrieved_at"] = timestamp(body["retrieved_at"])
        if kind == "task":
            for key in ("information_value", "readiness", "effort"):
                require(0 <= finite(body[key], key) <= 1, "Priorisierungseingaben müssen zwischen 0 und 1 liegen.")

    def register(self, project, hypothesis, protocol, *, previous=None, reason=None, request_id=None):
        with self.store.connect() as db:
            h = self.resolve(db, project, "C", hypothesis, "hypothesis")
            p = self.resolve(db, project, "C", protocol, "protocol")
        zone = max(h["zone"], p["zone"])
        self.actor.allow(project, zone, {"operator", "validator"} if zone == "C" else {"researcher", "operator"})

        def apply(db):
            require(h["body"]["primary_endpoint"] == p["body"]["primary_endpoint"],
                    "Primärer Endpunkt stimmt nicht mit der Hypothese überein.")
            prior = self.resolve(db, project, zone, previous, "registration") if previous else None
            payload = {"hypothesis": reference(h), "protocol": reference(p), "registered_at": None}
            if prior:
                require(prior["body"]["hypothesis"]["id"] == h["id"]
                        and prior["body"]["protocol"]["id"] == p["id"]
                        and (prior["body"]["hypothesis"] != reference(h) or prior["body"]["protocol"] != reference(p)),
                        "Ein Amendment braucht eine neue Fassung derselben Hypothese oder desselben Protokolls.")
                payload["reason"] = words(reason, "Änderungsgrund")
                payload["previous"] = reference(prior)
            at = now()
            payload["registered_at"] = at
            result = self.store.put(db, self.actor, kind="registration", project=project, zone=zone, title=h["title"],
                                    body=payload, at=at)
            self.store.edge(db, self.actor, result, "REGISTERS", h)
            self.store.edge(db, self.actor, result, "REGISTERS", p)
            if prior:
                self.store.edge(db, self.actor, result, "SUPERSEDES", prior)
            return result

        payload = {"project": project, "hypothesis": hypothesis, "protocol": protocol,
                   "previous": previous, "reason": reason}
        return self.store.command(self.actor, "hypothesis.registered", payload, apply, request_id)

    def artifact(self, project, title, data: bytes, *, media="application/octet-stream", zone="A",
                 request_id=None):
        roles = WRITERS if zone in ("A", "B") else {"validator", "operator"}
        self.actor.allow(project, zone, roles)
        self.get(project, kind="project")
        metadata = self.store.stage(zone, data)
        metadata["media"] = words(media, "Medientyp", 120)

        def apply(db):
            return self.store.put(db, self.actor, kind="artifact", project=project, zone=zone, title=title,
                                  body=metadata)

        return self.store.command(self.actor, "artifact.verified",
                                  {"project": project, "title": title, "zone": zone, **metadata}, apply, request_id)

    def artifact_bytes(self, object_id):
        row = self.get(object_id, kind="artifact")
        require(row["zone"] in ("A", "B"), "Geschützte Bytes benötigen einen kontrollierten Zugriff.", "forbidden")
        return self.store.read_blob(row["zone"], row["body"])

    def experiment(self, project, title, purpose, hypothesis, protocol, dataset, *,
                   registration=None, strategy=None, replicated=None, request_id=None):
        require(purpose in {"exploratory", "confirmatory", "replication", "prospective"},
                "Unbekannter Forschungszweck.")
        self.actor.allow(project, "B", WRITERS | {"validator"})

        def apply(db):
            h = self.resolve(db, project, "C", hypothesis, "hypothesis")
            p = self.resolve(db, project, "C", protocol, "protocol")
            d = self.resolve(db, project, "C", dataset, "dataset")
            zone = max(h["zone"], p["zone"], d["zone"])
            self.actor.allow(project, zone, WRITERS | {"validator"})
            require(zone != "C" or self.actor.role in {"validator", "operator"}, "Zugriff verweigert.", "forbidden")
            require(d["body"]["window"] == p["body"]["window"], "Daten- und Protokollfenster weichen ab.")
            r = self.resolve(db, project, zone, registration, "registration") if registration else None
            if purpose != "exploratory":
                require(r, "Vorabregistrierung erforderlich.", "invalid_transition")
            if r:
                require(r["body"]["hypothesis"] == reference(h) and r["body"]["protocol"] == reference(p),
                        "Registrierung gehört zu anderen Fassungen.", "version_conflict")
            if purpose in ("confirmatory", "replication"):
                require(p["body"].get("dataset") == reference(d), "Bestätigendes Design muss die Datenversion binden.")
            if purpose == "confirmatory" and d["body"]["partition"] != "fixture":
                prior_analysis = db.execute("""SELECT 1 FROM attempts a
                    JOIN versions e ON e.id=a.experiment AND e.version=1
                    JOIN versions v ON v.id=a.run_id AND v.version=1
                    JOIN objects o ON o.id=e.id
                    WHERE o.project=? AND json_extract(e.body, '$.hypothesis.id')=?
                      AND json_extract(e.body, '$.dataset.id')=? AND v.recorded_at<?
                    LIMIT 1""", (project, h["id"], d["id"], r["body"]["registered_at"])).fetchone()
                require(prior_analysis is None,
                        "Daten dieser Hypothese wurden vor der Registrierung bereits verwendet.", "invalid_transition")
            if purpose == "prospective":
                require(d["body"]["partition"] == "prospective"
                        and d["body"]["window"]["start"] >= r["body"]["registered_at"],
                        "Prospektive Daten müssen nach der Registrierung liegen.")
            require(d["body"]["partition"] != "final_holdout" or purpose in ("confirmatory", "replication"),
                    "Holdout erfordert eine registrierte Prüfung.")
            s = self.resolve(db, project, zone, strategy, "strategy") if strategy else None
            parent = self.resolve(db, project, zone, replicated, "experiment") if replicated else None
            require(purpose != "replication" or parent, "Replikation braucht ein Ursprungsexperiment.")
            targets = (("hypothesis", "TESTS", h), ("protocol", "FOLLOWS", p), ("dataset", "USES_DATASET", d),
                       ("registration", "REGISTERED_BY", r), ("strategy", "USES_STRATEGY", s),
                       ("replicated", "REPLICATES", parent))
            body = {key: reference(row) for key, _, row in targets if row}
            body.update(purpose=purpose, partition=d["body"]["partition"])
            result = self.store.put(db, self.actor, kind="experiment", project=project, zone=zone, title=title, body=body)
            for _, relation, row in targets:
                if row:
                    self.store.edge(db, self.actor, result, relation, row)
            return result

        payload = dict(project=project, title=title, purpose=purpose, hypothesis=hypothesis, protocol=protocol,
                       dataset=dataset, registration=registration, strategy=strategy, replicated=replicated)
        return self.store.command(self.actor, "experiment.created", payload, apply, request_id)

    def start(self, experiment_id, inputs, *, predecessor=None, request_id=None):
        require(isinstance(inputs, dict) and {"parameters", "seed", "adapter", "environment"} <= inputs.keys()
                and type(inputs["seed"]) is int and isinstance(inputs["parameters"], dict)
                and isinstance(inputs["environment"], dict), "Unvollständiges Laufmanifest.")
        experiment = self.get(experiment_id, kind="experiment")
        project, zone = experiment["project"], experiment["zone"]
        self.actor.allow(project, zone, WRITERS | {"validator"})

        def apply(db):
            design = experiment["body"]
            if "registration" in design:
                registration = self.resolve(db, project, zone, design["registration"], "registration")
                protocol = self.resolve(db, project, zone, design["protocol"], "protocol")["body"]
                require(registration["body"]["registered_at"] <= now() and inputs["adapter"] == protocol["method"],
                        "Ausführung passt nicht zur Vorabregistrierung.", "invalid_transition")
                for key in ("seed", "parameters"):
                    require(key not in protocol or inputs[key] == protocol[key],
                            f"{key} weicht vom eingefrorenen Protokoll ab.", "version_conflict")
            if package := inputs.get("source_package"):
                artifact = self.resolve(db, project, zone, package, "artifact")
                self.store.read_blob(artifact["zone"], artifact["body"])
            if experiment["body"]["partition"] == "final_holdout":
                require(self.actor.role == "validator" and self.store.profile(db) == "fixture",
                        "Geschützter Lauf braucht den autorisierten Fixture-Validator.", "forbidden")
                grant = self.resolve(db, project, zone, inputs.get("holdout_reservation"), "holdout")
                require(grant["body"]["status"] == "reserved" and grant["owner"] == self.actor.name
                        and grant["body"]["experiment"]["id"] == experiment_id, "Holdout-Reservierung erforderlich.")
                require(db.execute("SELECT COUNT(*) FROM links WHERE dest=? AND type='AUTHORIZED_BY'",
                                   (grant["id"],)).fetchone()[0] == 0,
                        "Reservierung wurde bereits einem Lauf zugewiesen.", "invalid_transition")
            else:
                grant = None
            original = self.store.get(db, self.actor, predecessor, kind="run") if predecessor else None
            if original:
                require(original["body"]["experiment"]["id"] == experiment_id
                        and original["body"]["status"] in EXECUTION_STATES, "Ungültiger Vorgängerlauf.")
            identity = {key: experiment["body"][key] for key in ("hypothesis", "protocol", "dataset", "strategy")
                        if key in experiment["body"]}
            fingerprint = digest([identity, {k: inputs[k] for k in ("adapter", "parameters", "seed")}])
            body = {"experiment": reference(experiment), "inputs": inputs, "fingerprint": fingerprint,
                    "partition": experiment["body"]["partition"], "status": "started", "outcome": None,
                    "predecessor": reference(original) if original else None}
            result = self.store.put(db, self.actor, kind="run", project=project, zone=zone,
                                    title=experiment["title"], body=body)
            db.execute("INSERT INTO attempts VALUES (?,?,?,?)", (result["id"], experiment_id, fingerprint, predecessor))
            self.store.edge(db, self.actor, result, "EXECUTES", experiment)
            if original:
                self.store.edge(db, self.actor, result, "REPLAYS", original)
            if grant:
                self.store.edge(db, self.actor, result, "AUTHORIZED_BY", grant)
            return result

        return self.store.command(self.actor, "experiment.started",
                                  {"experiment": experiment_id, "inputs": inputs, "predecessor": predecessor},
                                  apply, request_id)

    def finalize(self, run_id, status, outcome, *, metrics=None, artifacts=None, failures=(), reason=None,
                 request_id=None):
        require(status in EXECUTION_STATES and outcome in OUTCOMES, "Ungültiger Ergebnisstatus.")
        require((status, outcome) in {("failed", "invalid"), ("aborted", "aborted")}
                or (status == "completed" and outcome != "aborted"), "Ausführung und Urteil widersprechen sich.")
        require(all(f in FAILURES for f in failures), "Unbekannter Fehlercode.")
        require(outcome == "supported" or (failures and reason), "Negative Ergebnisse brauchen eine Begründung.")
        metrics = {} if metrics is None else metrics
        artifacts = {} if artifacts is None else artifacts
        require(isinstance(metrics, dict) and isinstance(artifacts, dict), "Metriken und Artefakte müssen Objekte sein.")
        for key, metric in metrics.items():
            identifier(key)
            require(isinstance(metric, dict) and "value" in metric, "Ungültige Metrik.")
            words(metric.get("unit"), "Metrikeinheit", 80)
            if metric["value"] is None:
                words(metric.get("missing"), "Fehlgrund")
            else:
                finite(metric["value"], key)
        started = self.get(run_id, 1, "run")
        project, zone = started["project"], started["zone"]
        self.actor.allow(project, zone, WRITERS | {"validator"})
        require(started["owner"] == self.actor.name or self.actor.role == "operator",
                "Nur der ausführende Akteur kann den Lauf abschließen.", "forbidden")

        def apply(db):
            require(not db.execute("SELECT 1 FROM terminals WHERE run_id=?", (run_id,)).fetchone(),
                    "Lauf ist bereits abgeschlossen.", "invalid_transition")
            targets = {name: self.resolve(db, project, zone, ref, "artifact") for name, ref in artifacts.items()}
            for artifact in targets.values():
                self.store.read_blob(artifact["zone"], artifact["body"])
            body = {**started["body"], "status": status, "outcome": outcome, "metrics": metrics,
                    "artifacts": {key: reference(row) for key, row in targets.items()},
                    "failure_taxonomy": 1, "failures": list(failures), "reason": words(reason, "Begründung") if reason else None}
            result = self.store.put(db, self.actor, kind="run", project=project, zone=zone, title=started["title"],
                                    body=body, object_id=run_id, prior=1)
            db.execute("INSERT INTO terminals VALUES (?,?)", (run_id, result["version"]))
            self.store.edge(db, self.actor, result, "SUPERSEDES", started)
            self.store.edge(db, self.actor, result, "EXECUTES",
                            self.resolve(db, project, zone, started["body"]["experiment"], "experiment"))
            for artifact in targets.values():
                self.store.edge(db, self.actor, result, "PRODUCES", artifact)
            return result

        payload = dict(run=run_id, status=status, outcome=outcome, metrics=metrics, artifacts=artifacts,
                       failures=list(failures), reason=reason)
        return self.store.command(self.actor, f"experiment.{status}", payload, apply, request_id)

    def search(self, project=None, *, text="", kind=None, outcome=None, after=None, before=None, limit=50, offset=0):
        require(isinstance(text, str) and len(text) <= 400 and type(limit) is int and 1 <= limit <= 500
                and type(offset) is int and offset >= 0, "Ungültige Suche.")
        from .core import ROLE_ZONES
        zones = ROLE_ZONES[self.actor.role]
        filters = [f"o.zone IN ({','.join('?' for _ in zones)})",
                   "v.version=(SELECT max(x.version) FROM versions x WHERE x.id=o.id)"]
        params = list(zones)
        if self.actor.projects is not None:
            if not self.actor.projects:
                return []
            filters.append(f"o.project IN ({','.join('?' for _ in self.actor.projects)})")
            params.extend(sorted(self.actor.projects))
        for column, value in (("o.project", project), ("o.kind", kind),
                              ("json_extract(v.body, '$.outcome')", outcome)):
            if value is not None:
                filters.append(f"{column}=?")
                params.append(value)
        for op, value in ((">=", after), ("<", before)):
            if value is not None:
                filters.append(f"v.recorded_at{op}?")
                params.append(timestamp(value))
        if text:
            filters.append("(instr(fold(v.title), ?) > 0 OR instr(fold(v.body), ?) > 0)")
            params.extend((text.casefold(), text.casefold()))
        sql = SELECT + " WHERE " + " AND ".join(filters) + " ORDER BY v.recorded_at DESC, o.id LIMIT ? OFFSET ?"
        with self.store.connect() as db:
            return [unpack(row) for row in db.execute(sql, (*params, limit, offset))]

    def duplicates(self, project, run_id):
        subject = self.get(run_id, kind="run")
        require(subject["project"] == project, "Forschungsobjekt nicht gefunden.", "not_found")
        fingerprint = subject["body"]["fingerprint"]
        with self.store.connect() as db:
            candidates = db.execute(SELECT + """ JOIN attempts a ON a.run_id=o.id
                WHERE o.project=? AND a.fingerprint=? AND o.id<>?
                AND v.version=(SELECT max(x.version) FROM versions x WHERE x.id=o.id)
                ORDER BY v.recorded_at""", (project, fingerprint, run_id))
            return [unpack(row) for row in candidates if self.actor.sees(project, row["zone"])]
