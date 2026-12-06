from __future__ import annotations

import dataclasses
import io
import math
import platform
import zipfile
from pathlib import Path

from .core import ResearchError, canonical, identifier, require, sha256, source_bytes
from .storage import reference

ADAPTER = "argos.sma.daily.v1"
PRESET = ("validierung.py", "laufzettel.py", "backtest_mit_risiko.py", "erster_backtest.py", "risiko.py",
          "auftragsbuch.py", "Mnemosyne/pilot.py")
WINDOW = {"start": "2021-01-04T00:00:00Z", "end": "2022-08-13T00:00:00Z"}
ENDPOINT = "net_cagr_excess"
METRICS = {"net_cagr_excess": "fraction", "cagr": "fraction", "benchmark_cagr": "fraction",
           "sharpe": "ratio", "max_drawdown": "fraction", "trades": "count", "sessions": "count",
           "annual_cost": "fraction"}


def source_package():
    root = Path(__file__).resolve().parent.parent
    files = {path: source_bytes(root / path) for path in PRESET}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for path, data in files.items():
            archive.writestr(zipfile.ZipInfo(path), data)
    return out.getvalue(), {path: sha256(data) for path, data in files.items()}


def environment():
    import numpy as np
    import pandas as pd

    return {"python": platform.python_version(), "system": platform.system(), "machine": platform.machine(),
            "pandas": pd.__version__, "numpy": np.__version__}


def create_pilot(registry, *, key="sma200-v1", sma=200):
    import pandas as pd
    from backtest_mit_risiko import demo_daten
    from laufzettel import tabelle_als_text
    from validierung import KostenModell

    identifier(key)
    require(len(key) <= 100 and type(sma) is int and 2 <= sma < 300, "Ungültige SMA-Pilotparameter.")
    project = registry.project("Argos · SMA-Tagespilot", program="Synthetischer End-to-End-Test",
                               request_id=f"{key}:project")["id"]
    seed = 7
    days = pd.bdate_range("2021-01-04", "2022-08-12")
    frame = demo_daten(["FIXTURE"], str(days[0].date()), tage=len(days), seed=seed)["FIXTURE"].loc[days]
    raw = registry.artifact(project, "Synthetische Tageskurse", tabelle_als_text(frame), media="text/csv",
                            request_id=f"{key}:prices")
    source = registry.define(project, "source", "Argos Fixture-Generator",
                             {"provider": "Argos", "license": "synthetic-project-fixture",
                              "retrieved_at": WINDOW["end"], "generator": "backtest_mit_risiko.demo_daten"},
                             request_id=f"{key}:source")
    dataset = registry.define(project, "dataset", "FIXTURE · Tageskurse", {
        "source": reference(source), "artifact": reference(raw), "partition": "fixture",
        "window": WINDOW, "as_of": WINDOW["end"], "transform": "OHLC CSV 17g v1", "synthetic": True,
        "calendar": "synthetic weekdays", "asset_class": "synthetic",
    }, request_id=f"{key}:dataset")
    family = registry.define(project, "family", "Trend", {"mechanism": "Trendfolge"}, request_id=f"{key}:family")
    strategy = registry.define(project, "strategy", f"SMA {sma}", {
        "structure": {"op": "greater_than", "left": "close", "right": {"op": "sma", "input": "close", "period": sma}},
        "family": reference(family),
    }, request_id=f"{key}:strategy")
    hypothesis = registry.define(project, "hypothesis", f"SMA {sma} gegenüber Buy-and-hold", {
        "question": "Übertrifft der untersuchte Trendfilter die gehaltene Benchmark nach Kosten?",
        "rationale": "Der Filter reduziert Exposure in fallenden Phasen.",
        "null": "Der Nettovorteil liegt unter einem Prozentpunkt pro Jahr.",
        "alternative": "Der Nettovorteil erreicht mindestens einen Prozentpunkt pro Jahr.",
        "scope": "FIXTURE · synthetische Tageskurse 2021–2022",
        "primary_endpoint": ENDPOINT, "rejection_criteria": "net_cagr_excess < 0.01",
        "confounders": ["synthetischer Kursverlauf"], "limitations": ["keine Marktevidenz"],
    }, request_id=f"{key}:hypothesis")
    protocol = registry.define(project, "protocol", f"SMA {sma} · Protokoll", {
        "method": ADAPTER, "window": WINDOW, "dataset": reference(dataset), "primary_endpoint": ENDPOINT,
        "benchmark": "argos.buy_and_hold.v1", "costs": dataclasses.asdict(KostenModell()),
        "parameters": {"sma": sma}, "seed": seed, "minimum_effect": 0.01, "execution": "next_open",
        "statistical_method": "fixture threshold comparison",
        "tolerances": {name: {"absolute": 0.0 if unit == "count" else 1e-10,
                              "relative": 0.0 if unit == "count" else 1e-8}
                       for name, unit in METRICS.items()},
    }, request_id=f"{key}:protocol")
    registration = registry.register(project, reference(hypothesis), reference(protocol),
                                     request_id=f"{key}:register")
    experiment = registry.experiment(project, hypothesis["title"], "confirmatory", reference(hypothesis),
                                     reference(protocol), reference(dataset), registration=reference(registration),
                                     strategy=reference(strategy), request_id=f"{key}:experiment")
    source_zip, code = source_package()
    code_artifact = registry.artifact(project, "Argos · Quellstand", source_zip, media="application/zip", zone="B",
                                      request_id=f"{key}:code:{sha256(source_zip)[:16]}")
    inputs = {"parameters": {"sma": sma}, "seed": seed, "adapter": ADAPTER, "environment": environment(),
              "code": code, "source_package": reference(code_artifact)}
    return experiment, inputs


def metric_value(value, unit):
    return {"value": float(value), "unit": unit} if math.isfinite(value) else {
        "value": None, "unit": unit, "missing": "undefined_in_current_sample",
    }


def calculate(registry, run):
    import pandas as pd
    from laufzettel import _lese_genau
    from validierung import KostenModell, halten_strategie, kennzahlen, simuliere, sma_strategie

    run_body = run["body"]
    experiment = registry.get(run_body["experiment"]["id"], run_body["experiment"]["version"])["body"]
    protocol = registry.get(experiment["protocol"]["id"], experiment["protocol"]["version"])["body"]
    dataset = registry.get(experiment["dataset"]["id"], experiment["dataset"]["version"])["body"]
    inputs = run_body["inputs"]
    require(run_body["partition"] == "fixture" and inputs["adapter"] == ADAPTER and protocol["method"] == ADAPTER,
            "Dieser Adapter führt den registrierten SMA-Fixturepfad aus.", "unavailable")
    require(inputs["parameters"] == protocol["parameters"] and inputs["seed"] == protocol["seed"],
            "Parameter oder Seed weichen vom Protokoll ab.", "version_conflict")
    require(inputs["environment"] == environment() and inputs["code"] == source_package()[1],
            "Der ursprüngliche Code- oder Umgebungsstand wird benötigt.", "missing_provenance")
    code_package = registry.artifact_bytes(inputs["source_package"]["id"])
    require(sha256(code_package) == sha256(source_package()[0]), "Quellpaket stimmt nicht überein.",
            "integrity_error")

    frame = _lese_genau(registry.artifact_bytes(dataset["artifact"]["id"]))
    frame.index = pd.to_datetime(frame.index, utc=True)
    data_window = dataset["window"]
    require(frame.index.is_unique and frame.index.is_monotonic_increasing
            and frame.index.min() >= pd.Timestamp(data_window["start"])
            and frame.index.max() < pd.Timestamp(data_window["end"]), "Kursdaten liegen außerhalb der Partition.")
    data = {"FIXTURE": frame}
    costs = KostenModell(**protocol["costs"])
    test = simuliere(data, sma_strategie(data, inputs["parameters"]), costs)
    base = simuliere(data, halten_strategie(data), costs)
    stats, baseline = kennzahlen(test.renditen), kennzahlen(base.renditen)
    raw = {"net_cagr_excess": stats["CAGR"] - baseline["CAGR"], "cagr": stats["CAGR"],
           "benchmark_cagr": baseline["CAGR"], "sharpe": stats["Sharpe"], "max_drawdown": stats["MaxDD"],
           "trades": test.trades, "sessions": stats["Tage"], "annual_cost": test.kosten_pro_jahr}
    measures = {key: metric_value(value, METRICS[key]) for key, value in raw.items()}
    series = [{"at": day.date().isoformat(), "strategy": float(test_equity), "benchmark": float(base_equity),
               "return": float(gain), "weight": float(weight)}
              for day, test_equity, base_equity, gain, weight in zip(
                  frame.index, (1 + test.renditen).cumprod(), (1 + base.renditen).cumprod(),
                  test.renditen, test.gewichte["FIXTURE"])]
    return measures, series, float(protocol["minimum_effect"])


def execute(registry, experiment, inputs, *, request_id, predecessor=None, expected=None):
    initial = registry.start(experiment["id"], inputs, predecessor=predecessor, request_id=request_id)
    run = registry.get(initial["id"], kind="run")
    if run["body"]["status"] != "started":
        return run
    try:
        metrics, series, threshold = calculate(registry, run)
        outcome = "supported" if metrics[ENDPOINT]["value"] >= threshold else "rejected"
        report = {"schema": "mnemosyne.run/v1", "run": reference(initial), "experiment": reference(experiment),
                  "inputs": inputs, "metrics": metrics, "outcome": outcome, "threshold": threshold,
                  "classification": "synthetic-fixture"}
        if expected is not None:
            protocol_ref = experiment["body"]["protocol"]
            limits = registry.get(protocol_ref["id"], protocol_ref["version"])["body"]["tolerances"]
            comparison = compare(expected["body"]["metrics"], metrics, limits)
            report["reproduction"] = {"original": reference(expected), "comparison": comparison,
                                      "status": "exact" if all(comparison.values()) else "mismatch"}
        scope = {"zone": run["zone"], "media": "application/json"}
        curve = registry.artifact(run["project"], "Strategie und Benchmark", canonical(series),
                                  request_id=f"{run['id']}:series", **scope)
        manifest = registry.artifact(run["project"], "Reproduktionsmanifest", canonical(report),
                                     request_id=f"{run['id']}:manifest", **scope)
    except KeyboardInterrupt:
        registry.finalize(run["id"], "aborted", "aborted", failures=["TECH-03"], reason="Ausführung unterbrochen.",
                          request_id=f"{run['id']}:terminal")
        raise
    except Exception as error:
        latest = registry.get(run["id"], kind="run")
        if latest["body"]["status"] != "started":
            return latest
        registry.finalize(run["id"], "failed", "invalid", failures=["TECH-01"],
                          reason=f"Ausführung fehlgeschlagen ({type(error).__name__}).",
                          request_id=f"{run['id']}:failed")
        raise
    return registry.finalize(run["id"], "completed", outcome, metrics=metrics,
                             artifacts={"manifest": reference(manifest), "series": reference(curve)},
                             failures=["ECON-03"] if outcome == "rejected" else [],
                             reason="Schwelle für den Nettovorteil verfehlt." if outcome == "rejected" else None,
                             request_id=f"{run['id']}:terminal")


def compare(original, actual, limits):
    result = {}
    for key, tolerance in limits.items():
        old, new = original.get(key), actual.get(key)
        if not old or not new or old["unit"] != new["unit"] or old["value"] is None or new["value"] is None:
            result[key] = False
            continue
        delta = abs(new["value"] - old["value"])
        result[key] = delta <= tolerance["absolute"] + tolerance["relative"] * abs(old["value"])
    return result


def pilot(registry, *, key="sma200-v1", sma=200):
    trial, inputs = create_pilot(registry, key=key, sma=sma)
    return execute(registry, trial, inputs, request_id=f"{key}:run")


def replay(registry, run_id, *, request_id):
    previous = registry.get(run_id, kind="run")
    require(previous["body"]["status"] == "completed", "Replay braucht einen abgeschlossenen Lauf.")
    experiment = registry.get(previous["body"]["experiment"]["id"], kind="experiment")
    inputs = previous["body"]["inputs"]
    if inputs["environment"] != environment() or inputs["code"] != source_package()[1]:
        raise ResearchError("missing_provenance", "Replay braucht die archivierte Softwareumgebung.")
    return execute(registry, experiment, inputs, predecessor=run_id, expected=previous, request_id=request_id)
