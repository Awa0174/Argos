"""Read-only, self-contained view of a published Chronos run."""

import json


_STYLE = """
* { box-sizing: border-box }
body { margin: 0; background: #101419; color: #e2e8ef; font: 16px system-ui, sans-serif }
main { max-width: 1150px; margin: auto; padding: 28px clamp(16px, 4vw, 48px) 48px }
header, section { border-bottom: 1px solid #29343f; padding: 18px 0 }
h1 { margin: 0; font-size: clamp(2rem, 5vw, 3.4rem); letter-spacing: -.04em }
h2 { font-size: 1.15rem; margin: 0 0 12px }
p { margin: 8px 0; color: #adbcca }
a, a:visited { color: #a4d5fb }
a:focus-visible, select:focus-visible { outline: 3px solid #a4d5fb; outline-offset: 3px }
label { margin-right: 8px }
select { background: #18212a; color: inherit; border: 1px solid #526779; padding: 6px }
.table { overflow: auto }
table { width: 100%; border-collapse: collapse }
th, td { padding: 8px; border-bottom: 1px solid #29343f; text-align: left; vertical-align: top }
dl { display: grid; grid-template-columns: minmax(110px, 1fr) 3fr; gap: 7px; overflow-wrap: anywhere }
dt { color: #adbcca } dd { margin: 0 }
#timeline { display: flex; gap: 2px; min-height: 20px; margin: 12px 0 }
#timeline span { flex: 1; background: #36434f; min-width: 2px }
#timeline .low { background: #859eb3 } #timeline .medium { background: #abd2ec }
#timeline .high { background: #cf9a72 } #timeline .selected { outline: 2px solid white; z-index: 1 }
"""

_SCRIPT = """
"use strict";
const data = JSON.parse(document.getElementById("chronos-data").textContent);
const byId = id => document.getElementById(id);
const text = (id, value) => byId(id).textContent = value ?? "—";
const percent = value => typeof value === "number" ? (value * 100).toFixed(2) + " %" : "—";
const stateName = value => ({
  LOW_VOLATILITY: "Niedrige Volatilität", MEDIUM_VOLATILITY: "Mittlere Volatilität",
  HIGH_VOLATILITY: "Hohe Volatilität", UNKNOWN: "Unbekannt", UNCERTAIN: "Unsicher",
  UP: "Aufwärts", DOWN: "Abwärts", SIDEWAYS: "Seitwärts"
})[value] ?? value ?? "—";
text("scope", data.partition === "fixture" ? "Synthetische Daten · Forschungsdemo" : "Explorative Forschung");
text("run", data.run_ref?.id);
text("status", data.status);
text("outcome", data.outcome);
const result = data.study_result ?? {};
const states = Array.isArray(result.states) ? result.states : [];
const stateSelector = byId("sessions");
const timeline = byId("timeline");
for (const state of states) {
  const option = document.createElement("option");
  option.textContent = state.session_id;
  stateSelector.append(option);
}
const bars = states.slice(-90).map(state => {
  const node = document.createElement("span");
  const label = state.volatility_state ?? "";
  node.className = label.split("_")[0].toLowerCase();
  node.title = state.session_id + ": " + stateName(label);
  timeline.append(node);
  return node;
});
const models = new Map((result.models ?? []).map(model => [model.model_id, model]));
function selectState() {
  const state = states[stateSelector.selectedIndex] ?? {};
  const model = models.get(state.model_id) ?? {};
  text("volatility-regime", stateName(state.volatility_state));
  text("trend", stateName(state.trend_state));
  text("volatility", percent(state.volatility));
  text("range", model.low_threshold == null ? "—" : percent(model.low_threshold) + " bis " + percent(model.high_threshold));
  text("reason", state.reason);
  text("cutoff", state.information_cutoff);
  text("tradable", state.tradable_from);
  text("model", state.model_id);
  bars.forEach((node, i) => node.classList.toggle("selected", i === stateSelector.selectedIndex - states.length + bars.length));
}
stateSelector.selectedIndex = states.length - 1;
stateSelector.disabled = !states.length;
stateSelector.addEventListener("change", selectState);
selectState();

function row(target, values) {
  const tr = document.createElement("tr");
  for (const value of values) {
    const td = document.createElement("td");
    td.textContent = value ?? "—";
    tr.append(td);
  }
  byId(target).append(tr);
}
for (const [arm, metrics] of Object.entries(result.arms ?? {})) {
  row("arms", [arm, metrics.observations, percent(metrics.net_return ?? metrics.net_total_return),
    percent(metrics.mean_exposure ?? metrics.exposure), metrics.turnover?.toFixed?.(3)]);
}
for (const check of data.validation ?? []) {
  row("validation", [check.test, check.status, check.reason]);
}
text("effect", percent(result.primary?.mean_daily_delta ?? result.primary?.mean_daily_effect));
"""


def render_dashboard(run):
    """Render a portable HTML artifact with the evidence embedded as inert JSON."""
    data = {field: run.get(field) for field in ("partition", "run_ref", "status", "outcome", "validation")}
    study = run.get("study_result") or {}
    data["study_result"] = {field: study.get(field) for field in ("states", "models", "arms", "primary")}
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    return f"""<!doctype html>
<html lang="de">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chronos | CHR-001</title><style>{_STYLE}</style></head>
<body><main>
  <header><h1>Chronos</h1><p id="scope"></p><a href="bericht.md">Wissenschaftlicher Bericht</a></header>
  <section aria-labelledby="study"><h2 id="study">CHR-001 · Volatilitätsregime</h2>
    <dl><dt>Lauf</dt><dd id="run"></dd><dt>Ausführung</dt><dd id="status"></dd>
    <dt>Ergebnisstatus</dt><dd id="outcome"></dd><dt>Täglicher Nettoeffekt</dt><dd id="effect"></dd></dl>
    <div class="table"><table><thead><tr><th>Arm</th><th>Sitzungen</th><th>Nettorendite</th>
      <th>Exposition</th><th>Turnover</th></tr></thead><tbody id="arms"></tbody></table></div>
  </section>
  <section aria-labelledby="inspector"><h2 id="inspector">Regime-Inspector</h2>
    <label for="sessions">Handelssitzung</label><select id="sessions"></select>
    <div id="timeline" aria-hidden="true"></div>
    <dl aria-live="polite"><dt>Volatilitätsregime</dt><dd id="volatility-regime"></dd>
      <dt>Trend</dt><dd id="trend"></dd><dt>Volatilität</dt><dd id="volatility"></dd>
      <dt>Trainingsschwellen</dt><dd id="range"></dd><dt>Grund</dt><dd id="reason"></dd>
      <dt>Informationsstand</dt><dd id="cutoff"></dd><dt>Simulierte Ausführung ab</dt><dd id="tradable"></dd>
      <dt>Modellversion</dt><dd id="model"></dd></dl>
  </section>
  <section aria-labelledby="aegis"><h2 id="aegis">Aegis-Prüfbelege</h2>
    <div class="table"><table><thead><tr><th>Prüfung</th><th>Status</th><th>Grund</th></tr></thead>
      <tbody id="validation"></tbody></table></div>
  </section>
</main><script id="chronos-data" type="application/json">{payload}</script><script>{_SCRIPT}</script></body></html>
"""
