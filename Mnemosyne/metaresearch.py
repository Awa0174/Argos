from __future__ import annotations

import random
from statistics import mean

from .core import digest, finite, identifier, require, words
from .storage import reference

MEASURES = ("duplicate_attempts", "reproductions_attempted", "reproductions_successful",
            "elapsed_minutes", "independent_confirmations")


class MetaResearch:
    def __init__(self, registry):
        self.registry, self.store, self.actor = registry, registry.store, registry.actor

    def register(self, project, title, *, units, seed, budget_minutes, data_policy, primary, request_id):
        self.actor.allow(project, "B", {"researcher", "operator"})
        require(isinstance(units, list) and 4 <= len(units) <= 300 and len(units) % 2 == 0,
                "Gerade Anzahl zwischen 4 und 300 unabhängigen Einheiten erforderlich.")
        units = [identifier(item) for item in units]
        require(len(set(units)) == len(units) and type(seed) is int and primary in MEASURES,
                "Einheiten, Seed oder Endpunkt ungültig.")
        budget = finite(budget_minutes, "Zeitbudget")
        require(budget > 0, "Positives Zeitbudget erforderlich.")
        ordered = sorted(units, key=lambda unit: (digest([seed, unit]), unit))
        groups = {item: "mnemosyne" if index % 2 else "baseline" for index, item in enumerate(ordered)}
        design = {"groups": groups, "seed": seed, "budget_minutes": budget, "primary": primary,
                  "data_policy": words(data_policy, "Identischer Datenzugang"), "method": "balanced-randomized-v1",
                  "information_flow": "register shared context and possible contamination per observation"}

        def apply(db):
            self.store.get(db, self.actor, project, kind="project")
            return self.store.put(db, self.actor, kind="meta_study", project=project, zone="B", title=title, body=design)

        return self.store.command(self.actor, "meta_study.registered", {"project": project, "title": title, **design},
                                  apply, request_id)

    def observe(self, study_id, unit, metrics, *, contamination, request_id):
        study = self.registry.get(study_id, kind="meta_study")
        project = study["project"]
        self.actor.allow(project, "B", {"researcher", "operator"})
        require(study["owner"] == self.actor.name or self.actor.role == "operator",
                "Nur die Studienleitung erfasst Beobachtungen.", "forbidden")
        require(unit in study["body"]["groups"] and set(metrics) == set(MEASURES), "Ungültige Beobachtung.")
        require(contamination in ("none_reported", "suspected", "confirmed", "unknown"), "Planabweichung fehlt.")
        for key, value in metrics.items():
            require(finite(value, key) >= 0 and (key == "elapsed_minutes" or type(value) is int),
                    "Ungültiger Messwert.")
        require(metrics["elapsed_minutes"] <= study["body"]["budget_minutes"]
                and metrics["reproductions_successful"] <= metrics["reproductions_attempted"],
                "Messung passt nicht zum registrierten Budget oder Nenner.")

        def apply(db):
            previous = db.execute("""SELECT 1 FROM objects o JOIN versions v ON v.id=o.id
                WHERE o.kind='meta_observation' AND json_extract(v.body, '$.study.id')=?
                  AND json_extract(v.body, '$.unit')=?""", (study_id, unit)).fetchone()
            require(not previous, "Für diese Einheit existiert bereits eine Beobachtung.", "version_conflict")
            result = self.store.put(db, self.actor, kind="meta_observation", project=project, zone="B", title=unit,
                                    body={"study": reference(study), "unit": unit, "metrics": metrics,
                                          "contamination": contamination})
            self.store.edge(db, self.actor, result, "PART_OF", study)
            return result

        return self.store.command(self.actor, "meta_study.observed", dict(study=study_id, unit=unit,
                                  metrics=metrics, contamination=contamination), apply, request_id)

    def analyze(self, study_id):
        study = self.registry.get(study_id, kind="meta_study")
        body = study["body"]
        with self.store.connect() as db:
            data = [self.store.get(db, self.actor, row["src"])["body"] for row in
                    db.execute("SELECT src FROM links WHERE dest=? AND type='PART_OF' ORDER BY src", (study_id,))]
        validated = [row for row in data if row["contamination"] == "none_reported"]
        groups = {arm: [r["metrics"] for r in validated if body["groups"][r["unit"]] == arm]
                  for arm in ("baseline", "mnemosyne")}
        enough = all(len(rows) >= 2 for rows in groups.values())
        endpoint = body["primary"]
        values = {arm: [row[endpoint] for row in rows] for arm, rows in groups.items()}
        rng = random.Random(body["seed"])
        interval = None
        if enough:
            a, b = values["baseline"], values["mnemosyne"]
            boot = sorted(mean(rng.choices(b, k=len(b))) - mean(rng.choices(a, k=len(a))) for _ in range(2000))
            interval = {"estimate": mean(b) - mean(a), "lower": boot[49], "upper": boot[1949],
                        "method": "descriptive-bootstrap-95"}
        return {"study": reference(study), "assigned": len(body["groups"]), "observed": len(data),
                "undetermined_or_contaminated": len(data) - len(validated),
                "primary": endpoint, "groups": {arm: len(rows) for arm, rows in groups.items()},
                "difference": interval,
                "status": "descriptive" if enough and len(validated) == len(body["groups"]) else "incomplete"}
