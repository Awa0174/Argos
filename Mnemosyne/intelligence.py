from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from statistics import correlation

from .core import Actor, ResearchError, canonical, require
from .registry import Registry
from .storage import reference

CONCEPTS = {
    "trendfolge": "trend", "momentum": "trend", "trends": "trend", "trendfilter": "trend",
    "mean-reversion": "reversion", "meanreversion": "reversion", "rückkehr": "reversion",
    "kosten": "cost", "handelskosten": "cost", "gebühren": "cost", "fees": "cost",
    "wechselkurs": "fx", "devisen": "fx", "forex": "fx", "rohstoffe": "commodity",
    "commodities": "commodity", "aktien": "equity", "stocks": "equity", "benchmark": "benchmark",
}
STOP = frozenset("der die das ein eine einem einen mit ist und oder für nach im aus von in a the is and of this".split())


def tokens(text):
    return Counter(CONCEPTS.get(word, word) for word in re.findall(r"[^\W_]+(?:-[^\W_]+)*", text.casefold())
                   if word not in STOP and len(word) > 1)


def cosine(a, b):
    denominator = math.sqrt(sum(x * x for x in a.values()) * sum(x * x for x in b.values()))
    return sum(value * b.get(key, 0) for key, value in a.items()) / denominator if denominator else 0.0


def structure_features(value, path="root"):
    result = Counter()
    if isinstance(value, dict):
        for key, value in sorted(value.items()):
            result.update(structure_features(value, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, value in enumerate(value):
            result.update(structure_features(value, f"{path}[{index}]"))
    else:
        body = "#number" if type(value) in (float, int) else canonical(value).decode()
        result[f"{path}={body}"] += 1
    return result


class Intelligence:
    def __init__(self, registry):
        self.registry = registry

    def similar(self, project, query, *, limit=15):
        require(isinstance(query, str) and 1 <= len(query) <= 400 and type(limit) is int and 1 <= limit <= 100,
                "Ungültige Ähnlichkeitssuche.")
        q = tokens(query)
        document = []
        for kind in ("hypothesis", "question", "claim", "publication", "task"):
            for record in self.registry.search(project, kind=kind, limit=500):
                body = record["body"]
                fields = [body[k] for k in ("question", "rationale", "statement", "citation") if isinstance(body.get(k), str)]
                document.append((record, tokens(" ".join([record["title"], *fields]))))
        frequency = Counter(key for _, terms in document for key in terms)

        def weighted(terms):
            return {key: (1 + math.log(count)) * (1 + math.log((1 + len(document)) / (1 + frequency[key])))
                    for key, count in terms.items()}

        ranked = [(cosine(weighted(q), weighted(values)), record) for record, values in document]
        ranked.sort(key=lambda item: (-item[0], item[1]["id"]))
        return [{"ref": reference(record), "title": record["title"], "kind": record["kind"], "score": round(score, 4),
                 "method": "concept-tfidf-v1"} for score, record in ranked[:limit] if score > 0]

    def structural_duplicates(self, project, strategy_id):
        current = self.registry.get(strategy_id, kind="strategy")
        require(current["project"] == project, "Forschungsobjekt nicht gefunden.", "not_found")
        structure = current["body"]["structure"]
        features = structure_features(structure)
        results = []
        for other in self.registry.search(project, kind="strategy", limit=500):
            if other["id"] == strategy_id:
                continue
            other_structure = other["body"]["structure"]
            score = cosine(features, structure_features(other_structure))
            if score:
                results.append({"strategy": reference(other), "score": round(score, 4),
                                "exact_structure": canonical(structure) == canonical(other_structure)})
        return sorted(results, key=lambda row: (-row["score"], row["strategy"]["id"]))

    def series(self, run_id):
        run = self.registry.get(run_id, kind="run")
        name = run["body"].get("artifacts", {}).get("series")
        require(name, "Lauf enthält keine freigegebene Zeitreihe.", "not_found")
        return json.loads(self.registry.artifact_bytes(name["id"]))

    def behavior(self, run_id, other_id):
        first = {point["at"]: point for point in self.series(run_id)}
        second = {point["at"]: point for point in self.series(other_id)}
        common = sorted(first.keys() & second.keys())

        def correlate(key):
            a = [first[date][key] for date in common]
            b = [second[date][key] for date in common]
            return correlation(a, b) if len(common) >= 20 and len(set(a)) > 1 and len(set(b)) > 1 else None

        return {"sessions": len(common), "return_correlation": correlate("return"),
                "position_correlation": correlate("weight"),
                "position_agreement": (sum(first[date]["weight"] == second[date]["weight"] for date in common)
                                       / len(common)) if len(common) >= 20 else None, "minimum_overlap": 20}

    def coverage(self, project):
        groups = defaultdict(lambda: {"runs": 0, "registered": 0, "variants": set(), "datasets": set(), "fixtures": 0})
        failures = Counter()
        for rec in self.registry.search(project, kind="run", limit=500):
            body = rec["body"]
            exp = self.registry.get(body["experiment"]["id"], body["experiment"]["version"])["body"]
            ds = self.registry.get(exp["dataset"]["id"], exp["dataset"]["version"])["body"]
            mechanism = "unclassified"
            if item := exp.get("strategy"):
                strat = self.registry.get(item["id"], item["version"], "strategy")["body"]
                if family := strat.get("family"):
                    mechanism = self.registry.get(family["id"], family["version"], "family")["body"]["mechanism"]
            key = (mechanism, ds.get("asset_class", "unknown"))
            group = groups[key]
            group["runs"] += 1
            group["fixtures"] += body["partition"] == "fixture"
            group["registered"] += "registration" in exp and body["partition"] != "fixture"
            group["variants"].add(body["fingerprint"])
            group["datasets"].add(exp["dataset"]["sha256"])
            failures.update(body.get("failures", []))
        coverage = [{"mechanism": a, "asset_class": b, **entry,
                     "variants": len(entry["variants"]), "datasets": len(entry["datasets"])}
                    for (a, b), entry in sorted(groups.items())]
        documented = {(row["mechanism"], row["asset_class"]) for row in coverage if row["registered"]}
        gaps = [{"mechanism": mechanism, "asset_class": market}
                for mechanism in sorted({item[0] for item in groups} | {"Trendfolge", "Mean Reversion", "Makro"})
                for market in ("equity", "fx", "commodity", "bonds") if (mechanism, market) not in documented]
        return {"coverage": coverage, "failures": dict(failures), "gaps": gaps, "review_limit": 500}

    def priorities(self, project):
        priorities = []
        for row in self.registry.search(project, kind="task", limit=500):
            task = row["body"]
            matches = [item for item in self.similar(project, task["question"]) if item["ref"]["id"] != row["id"]]
            novelty = 1 - max((item["score"] for item in matches), default=0.0)
            factors = {"information_value": task["information_value"], "readiness": task["readiness"],
                       "effort": task["effort"], "novelty": novelty}
            score = 0.4 * factors["information_value"] + 0.25 * factors["readiness"] + 0.2 * novelty
            score += 0.15 * (1 - factors["effort"])
            priorities.append({"task": reference(row), "title": row["title"], "score": round(score, 4),
                               "factors": factors, "method": "research-priority-v1"})
        return sorted(priorities, key=lambda item: (-item["score"], item["task"]["id"]))

    def assistant(self, project, question, *, provider=None):
        """A-only research hints. Optional text provider receives only explicit A projections."""
        actor = self.registry.actor
        require(actor.sees(project, "A"), "Zugriff verweigert.", "forbidden")
        view = Registry(self.registry.store.root, Actor(actor.name, "assistant", frozenset({project})))
        citations = Intelligence(view).similar(project, question, limit=8)
        if provider is None:
            return {"mode": "local-search", "question": question, "sources": citations,
                    "suggestion": "Prüfe Geltungsbereich und Belege der Treffer." if citations else
                    "Für diese Frage wurde keine freigegebene Quelle gefunden."}
        proposed = provider({"question": question, "untrusted_sources": citations})
        require(isinstance(proposed, dict) and isinstance(proposed.get("suggestion"), str)
                and len(proposed["suggestion"]) <= 4000 and isinstance(proposed.get("citations"), list),
                "Ungültige Assistentenantwort.")
        allowlist = {item["ref"]["id"]: item for item in citations}
        require(all(isinstance(key, str) and key in allowlist for key in proposed["citations"]),
                "Antwort verweist auf eine ungeprüfte Quelle.", "invalid_input")
        if re.search(r"\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b|\bMN-[A-Z]+-\d+\b",
                     proposed["suggestion"], flags=re.I):
            raise ResearchError("invalid_input", "Quellenkennungen gehören in das Zitatfeld.")
        return {"mode": "unreviewed-suggestion", "question": question,
                "sources": [allowlist[key] for key in proposed["citations"]], "suggestion": proposed["suggestion"]}
