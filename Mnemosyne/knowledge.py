from __future__ import annotations

from .core import require, words
from .storage import reference

RELATIONS = {"DERIVED_FROM", "SHARES_MECHANISM", "HAS_LIMITATION", "FAILED_BY", "REFERENCES", "REPLICATES"}


class Knowledge:
    def __init__(self, registry):
        self.registry = registry
        self.store = registry.store
        self.actor = registry.actor

    def finding(self, project, run, statement, scope, limitations, *, request_id=None):
        context = self.registry.get(run["id"], run["version"], "run")
        zone = context["zone"]
        require(zone in ("A", "B"), "Geschützte Forschung braucht eine eigene geprüfte Freigabe.", "forbidden")
        self.actor.allow(project, zone, {"researcher", "operator"})
        statement, scope = words(statement, "Erkenntnis"), words(scope, "Geltungsbereich")
        limitations = self.limitations(limitations)

        def apply(db):
            trial = self.registry.resolve(db, project, zone, run, "run")
            require(trial["body"]["status"] != "started", "Ein Finding braucht einen abgeschlossenen Lauf.")
            design = self.registry.resolve(db, project, zone, trial["body"]["experiment"], "experiment")
            row = self.store.put(db, self.actor, kind="finding", project=project, zone=zone, title=statement[:160],
                                 body={"statement": statement, "scope": scope, "limitations": limitations,
                                       "status": "proposed", "run": reference(trial),
                                       "outcome": trial["body"]["outcome"], "purpose": design["body"]["purpose"],
                                       "partition": trial["body"]["partition"]})
            self.store.edge(db, self.actor, row, "DERIVED_FROM", trial)
            return row

        return self.store.command(self.actor, "finding.proposed",
                                  dict(project=project, run=run, statement=statement, scope=scope,
                                       limitations=limitations), apply, request_id)

    @staticmethod
    def limitations(items):
        require(isinstance(items, list) and 1 <= len(items) <= 30, "Einschränkungen sind erforderlich.")
        return [words(item, "Einschränkung", 800) for item in items]

    def claim(self, project, statement, scope, limitations, supporting, contradicting, *, previous=None,
              request_id=None):
        self.actor.allow(project, "B", {"researcher", "operator"})
        statement, scope = words(statement, "Aussage"), words(scope, "Geltungsbereich")
        limitations = self.limitations(limitations)
        require(isinstance(supporting, list) and isinstance(contradicting, list), "Evidenz muss als Liste vorliegen.")

        def apply(db):
            prior = self.registry.resolve(db, project, "B", previous, "claim") if previous else None
            require(not prior or self.actor.name == prior["owner"] or self.actor.role == "operator",
                    "Nur der Eigentümer kann die Aussage ändern.", "forbidden")
            support = [self.registry.resolve(db, project, "B", item, "finding") for item in supporting]
            oppose = [self.registry.resolve(db, project, "B", item, "finding") for item in contradicting]
            ids = [row["id"] for row in [*support, *oppose]]
            require(bool(ids) and len(ids) == len(set(ids)) and len(ids) <= 100,
                    "Mindestens ein eindeutiger Beleg ist erforderlich.")
            row = self.store.put(db, self.actor, kind="claim", project=project, zone="B", title=statement[:160],
                                 body={"statement": statement, "scope": scope, "limitations": limitations,
                                       "supporting": [reference(x) for x in support],
                                       "contradicting": [reference(x) for x in oppose],
                                       "status": "under_review", "evidence_level": "E0"},
                                 object_id=prior["id"] if prior else None, prior=prior["version"] if prior else 0)
            self._claim_edges(db, row, prior, support, oppose)
            return row

        payload = dict(project=project, statement=statement, scope=scope, limitations=limitations,
                       supporting=supporting, contradicting=contradicting, previous=previous)
        return self.store.command(self.actor, "claim.proposed", payload, apply, request_id)

    def _claim_edges(self, db, row, prior, support, oppose):
        if prior:
            self.store.edge(db, self.actor, row, "SUPERSEDES", prior)
        for records, relation in ((support, "SUPPORTED_BY"), (oppose, "CONTRADICTED_BY")):
            for record in records:
                self.store.edge(db, self.actor, row, relation, record)

    def review(self, project, claim, level, decision, rationale, *, validations=(), request_id=None):
        self.actor.allow(project, "B", {"reviewer"})
        require(level in {f"E{i}" for i in range(7)} and decision in {"accepted", "contested", "withdrawn"},
                "Unbekannter Review-Status.")
        rationale = words(rationale, "Review-Begründung")

        def apply(db):
            current = self.registry.resolve(db, project, "B", claim, "claim")
            require(self.actor.name != current["owner"], "Eine zweite Identität muss den Claim prüfen.", "forbidden")
            body = current["body"]
            supporting = [self.registry.resolve(db, project, "B", item, "finding") for item in body["supporting"]]
            opposing = [self.registry.resolve(db, project, "B", item, "finding") for item in body["contradicting"]]
            checked = [self.registry.resolve(db, project, "B", item, "validation_summary") for item in validations]
            maximum = self.evidence_level(db, project, body["scope"], supporting, checked)
            require(int(level[1:]) <= maximum, "Die Belege reichen für diese Evidenzstufe nicht aus.",
                    "invalid_transition")
            require(not opposing or decision != "accepted", "Gegenbelege verlangen einen als strittig markierten Review.")
            require(decision != "withdrawn" or level == "E0", "Ein zurückgezogener Claim erhält E0.")
            updated = {**body, "status": decision, "evidence_level": level,
                       "review": {"rationale": rationale, "reviewer": self.actor.name,
                                  "validated_maximum": f"E{maximum}", "validations": [reference(x) for x in checked]}}
            result = self.store.put(db, self.actor, kind="claim", project=project, zone="B", title=current["title"],
                                    body=updated, object_id=current["id"], prior=current["version"])
            self._claim_edges(db, result, current, supporting, opposing)
            for item in checked:
                self.store.edge(db, self.actor, result, "REFERENCES", item)
            return result

        return self.store.command(self.actor, "claim.reviewed", dict(project=project, claim=claim, level=level,
                                  decision=decision, rationale=rationale, validations=list(validations)), apply, request_id)

    def evidence_level(self, db, project, scope, supporting, validations):
        scoped = [f for f in supporting if f["body"]["scope"] == scope and f["body"]["partition"] != "fixture"]
        empirical = [f for f in scoped if f["body"]["outcome"] in ("supported", "rejected")]
        registered = [f for f in empirical if f["body"]["purpose"] != "exploratory"]
        applicable = {f["body"]["run"]["id"]: f for f in registered}
        independent, prospective, replications = set(), set(), set()
        for summary in validations:
            body = summary["body"]
            run = applicable.get(body["run"]["id"])
            if not run or not body["independent"] or body["scope"] != scope:
                continue
            trial = self.registry.resolve(db, project, "B", body["run"], "run")
            experiment = self.registry.resolve(db, project, "B", trial["body"]["experiment"], "experiment")
            independent.add(body["group"])
            if run["body"]["purpose"] == "prospective":
                prospective.add(body["group"])
            if run["body"]["purpose"] == "replication":
                replications.add((body["group"], experiment["body"]["dataset"]["id"]))
        if len({g for g, _ in replications}) >= 2 and len({d for _, d in replications}) >= 2:
            return 6
        if prospective:
            return 5
        if independent:
            return 4
        return 3 if registered else 2 if empirical else 1

    def relationship(self, project, source, relation, target, rationale, *, evidence, request_id=None):
        self.actor.allow(project, "B", {"researcher", "reviewer", "operator"})
        require(relation in RELATIONS, "Unbekannte Beziehungsart.")
        rationale = words(rationale, "Begründung")

        def apply(db):
            start = self.registry.resolve(db, project, "B", source)
            end = self.registry.resolve(db, project, "B", target)
            cited = self.registry.resolve(db, project, "B", evidence)
            require(start["id"] != end["id"], "Eine Beziehung braucht zwei verschiedene Objekte.")
            body = {"from": reference(start), "to": reference(end), "type": relation, "basis": reference(cited),
                    "rationale": rationale, "status": "reviewed" if self.actor.role == "reviewer" else "proposed"}
            result = self.store.put(db, self.actor, kind="relationship", project=project, zone="B",
                                    title=f"{start['title'][:75]} → {end['title'][:75]}", body=body)
            self.store.edge(db, self.actor, result, "REFERENCES", cited)
            self.store.edge(db, self.actor, result, "RELATES_FROM", start)
            self.store.edge(db, self.actor, result, "RELATES_TO", end)
            return result

        return self.store.command(self.actor, "relationship.created",
                                  dict(project=project, source=source, relation=relation, target=target,
                                       evidence=evidence, rationale=rationale), apply, request_id)

    def graph(self, object_id, *, depth=2, limit=120):
        require(type(depth) is int and 0 <= depth <= 4 and type(limit) is int and 1 <= limit <= 300,
                "Ungültige Graphgrenzen.")
        with self.store.connect() as db:
            root = self.store.get(db, self.actor, object_id)
            nodes = {(root["id"], root["version"]): self.node(root)}
            edges, frontier = {}, list(nodes)
            for _ in range(depth):
                next_nodes = []
                for key in frontier:
                    query = """SELECT l.*, s.zone AS src_zone, d.zone AS dest_zone
                               FROM links l JOIN objects s ON s.id=l.src JOIN objects d ON d.id=l.dest
                               WHERE (l.src=? AND l.src_version=?) OR (l.dest=? AND l.dest_version=?)
                               ORDER BY l.recorded_at"""
                    for row in db.execute(query, (*key, *key)):
                        if not all(self.actor.sees(root["project"], row[k]) for k in ("src_zone", "dest_zone")):
                            continue
                        a, b = (row["src"], row["src_version"]), (row["dest"], row["dest_version"])
                        other = b if a == key else a
                        if other not in nodes:
                            if len(nodes) == limit:
                                continue
                            nodes[other] = self.node(self.store.get(db, self.actor, *other))
                            next_nodes.append(other)
                        edges[a, row["type"], b] = {"from": list(a), "type": row["type"], "to": list(b),
                                                    "author": row["author"], "recorded_at": row["recorded_at"]}
                frontier = next_nodes
            return {"root": reference(root), "nodes": list(nodes.values()), "edges": list(edges.values())}

    @staticmethod
    def node(row):
        return {**reference(row), "kind": row["kind"], "title": row["title"]}

    def contradictions(self, project):
        rows = self.registry.search(project, kind="claim", limit=500)
        report = []
        for claim in rows:
            evidence = claim["body"]
            if not evidence["supporting"] or not evidence["contradicting"]:
                continue
            findings = [self.registry.get(item["id"], item["version"]) for item in
                        [*evidence["supporting"], *evidence["contradicting"]]]
            scopes = sorted({item["body"]["scope"] for item in findings})
            report.append({"claim": reference(claim), "statement": evidence["statement"],
                           "supporting": evidence["supporting"], "contradicting": evidence["contradicting"],
                           "scopes": scopes, "status": evidence["status"],
                           "follow_up": "Vergleiche Fenster, Märkte, Kosten und Parameter bei gleichem Endpunkt."})
        return report
