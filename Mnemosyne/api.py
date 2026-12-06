from __future__ import annotations

import inspect

from .core import ResearchError, require
from .integration import Aegis, module_record
from .intelligence import Intelligence
from .knowledge import Knowledge
from .metaresearch import MetaResearch
from .operations import audit


def dispatch(registry, name, arguments):
    """Version 1 command dispatcher. Callers authenticate before constructing the registry."""
    knowledge = Knowledge(registry)
    intelligence = Intelligence(registry)
    meta = MetaResearch(registry)
    commands = {
        "create_project": registry.project, "define": registry.define, "get": registry.get,
        "register": registry.register, "create_experiment": registry.experiment, "start_run": registry.start,
        "finalize_run": registry.finalize, "search": registry.search, "check_exact_duplicates": registry.duplicates,
        "propose_finding": knowledge.finding, "propose_claim": knowledge.claim, "review_claim": knowledge.review,
        "relate": knowledge.relationship, "graph": knowledge.graph, "contradictions": knowledge.contradictions,
        "similar": intelligence.similar, "structural_duplicates": intelligence.structural_duplicates,
        "behavior": intelligence.behavior, "coverage": intelligence.coverage, "priorities": intelligence.priorities,
        "register_meta_study": meta.register, "observe_meta_study": meta.observe, "analyze_meta_study": meta.analyze,
    }
    if name == "assistant":
        def assistant(project, question):
            return intelligence.assistant(project, question)
        function = assistant
    elif name == "ingest_module":
        def module(project, module, record, *, namespace="fixture"):
            return module_record(registry, project, module, record, namespace=namespace)
        function = module
    elif name in {"store_validation", "publish_validation_summary", "reserve_holdout", "list_trials", "get_approval"}:
        aegis = Aegis(registry)
        function = {"store_validation": aegis.record, "publish_validation_summary": aegis.publish_summary,
                    "reserve_holdout": aegis.reserve_holdout, "list_trials": aegis.list_trials,
                    "get_approval": aegis.approval}[name]
    elif name == "audit":
        def read_audit(*, limit=100):
            return audit(registry, limit=limit)
        function = read_audit
    else:
        function = commands.get(name)
    require(function is not None, "Unbekannte Aktion.", "not_found")
    require(isinstance(arguments, dict), "Aktion braucht ein JSON-Objekt.")
    try:
        inspect.signature(function).bind(**arguments)
    except TypeError as error:
        raise ResearchError("invalid_input", "Argumente passen nicht zum Vertrag.") from error
    return function(**arguments)
