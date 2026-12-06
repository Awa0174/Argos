"use strict";

const byId = (id) => document.getElementById(id);
const headings = {overview: "Übersicht", register: "Forschungsregister", runs: "Experimente",
  knowledge: "Wissen und Evidenz", research: "Forschungsanalyse"};
const names = {project: "Projekt", hypothesis: "Hypothese", protocol: "Protokoll", registration: "Registrierung",
  experiment: "Experiment", run: "Lauf", family: "Strategiefamilie", strategy: "Strategie", dataset: "Datensatz",
  source: "Datenquelle", artifact: "Artefakt", claim: "Claim", finding: "Finding", publication: "Publikation",
  relationship: "Beziehung", question: "Forschungsfrage", program: "Forschungsprogramm", task: "Forschungsaufgabe",
  legacy_record: "Archivbeleg", module_record: "Modulbeleg", meta_study: "Vergleichsstudie",
  validation_summary: "Validierungsnachweis"};
const outcomes = {supported: "Gestützt", rejected: "Abgelehnt", inconclusive: "Offen",
  invalid: "Ungültig", aborted: "Abgebrochen", completed: "Abgeschlossen", failed: "Fehler", started: "Gestartet"};
const metrics = {cagr: "Nettorendite p. a.", benchmark_cagr: "Benchmark p. a.", net_cagr_excess: "Nettovorteil p. a.",
  sharpe: "Sharpe", max_drawdown: "Max. Drawdown", trades: "Trades", sessions: "Handelssitzungen",
  annual_cost: "Kosten p. a."};
const kindsByView = {
  overview: Object.keys(names),
  register: ["program", "project", "question", "hypothesis", "protocol", "registration", "family", "strategy",
    "source", "dataset", "artifact", "legacy_record", "module_record"],
  runs: ["run", "experiment", "validation_summary"],
  knowledge: ["finding", "claim", "relationship", "publication", "task", "meta_study"],
};
const state = {view: "overview", offset: 0, pageSize: 24, request: 0, selected: 0};
const number = new Intl.NumberFormat("de-DE", {maximumFractionDigits: 3});
const percent = new Intl.NumberFormat("de-DE", {style: "percent", maximumFractionDigits: 2});
const date = new Intl.DateTimeFormat("de-DE", {dateStyle: "medium", timeZone: "Europe/Berlin"});

function node(tag, value, css) {
  const result = document.createElement(tag);
  if (value !== undefined) result.textContent = value;
  if (css) result.className = css;
  return result;
}

async function get(path, filters = {}) {
  const result = await fetch(path + "?" + new URLSearchParams(filters), {credentials: "same-origin"});
  if (!result.ok) throw new Error(result.status === 404 ? "Kein freigegebener Beleg vorhanden." : "Abruf fehlgeschlagen.");
  return result.json();
}

function projectQuery() {
  return byId("projects").value ? {project: byId("projects").value} : {};
}

function updateKinds() {
  const menu = byId("kinds");
  menu.replaceChildren();
  for (const kind of ["", ...(kindsByView[state.view] || [])]) {
    const option = node("option", kind ? names[kind] : "Alle Objekttypen");
    option.value = kind;
    menu.append(option);
  }
  if (state.view === "runs") menu.value = "run";
  if (state.view === "register") menu.value = "hypothesis";
  if (state.view === "knowledge") menu.value = "claim";
}

function tab(button) {
  document.querySelectorAll("nav button").forEach((item) => item.removeAttribute("aria-current"));
  button.setAttribute("aria-current", "page");
  state.view = button.dataset.view;
  state.offset = 0;
  byId("query").value = "";
  byId("outcomes").value = "";
  byId("after").value = "";
  byId("heading").textContent = headings[state.view];
  updateKinds();
  load();
}

async function load() {
  const task = ++state.request;
  byId("status").textContent = "Wird geladen";
  byId("filters").hidden = state.view === "research";
  byId("pager").hidden = true;
  byId("summary").replaceChildren();
  byId("results").replaceChildren();
  try {
    if (state.view === "research") {
      await analyze(task);
      return;
    }
    const params = {...projectQuery(), limit: state.pageSize + 1, offset: state.offset};
    if (byId("query").value) params.q = byId("query").value;
    if (byId("kinds").value) params.kind = byId("kinds").value;
    if (byId("outcomes").value) params.outcome = byId("outcomes").value;
    if (byId("after").value) params.after = new Date(byId("after").value + "T00:00:00").toISOString();
    const items = await get("/v1/search", params);
    if (task !== state.request) return;
    renderRecords(items.slice(0, state.pageSize));
    byId("status").textContent = items.length ? "" : "0 Treffer";
    byId("pager").hidden = !state.offset && items.length <= state.pageSize;
    byId("previous").disabled = !state.offset;
    byId("next").disabled = items.length <= state.pageSize;
    byId("page").textContent = `${state.offset + 1}–${state.offset + Math.min(items.length, state.pageSize)}`;
    if (state.view === "overview") await summary(task);
  } catch (error) {
    if (task === state.request) byId("status").textContent = error.message;
  }
}

function renderRecords(items) {
  if (!items.length) {
    byId("results").append(node("p", "Keine passenden Forschungsobjekte.", "empty"));
    return;
  }
  const list = node("ul", undefined, "records");
  for (const item of items) {
    const button = node("button", undefined, "record");
    const label = node("span");
    const verdict = item.body.outcome || item.body.status;
    label.append(node("strong", item.title), node("small", [
      names[item.kind] || item.kind, `v${item.version}`, outcomes[verdict],
      item.body.partition === "fixture" ? "Synthetische Daten" : null,
    ].filter(Boolean).join(" · ")));
    const time = node("time", date.format(new Date(item.recorded_at)));
    time.dateTime = item.recorded_at;
    button.append(label, time);
    button.addEventListener("click", () => inspect(item.id));
    const li = node("li");
    li.append(button);
    list.append(li);
  }
  byId("results").append(list);
}

async function summary(task) {
  const types = ["hypothesis", "registration", "run", "claim"];
  const data = await Promise.all(types.map((kind) => get("/v1/search", {...projectQuery(), kind, limit: 500})));
  if (task !== state.request) return;
  types.forEach((kind, index) => {
    const box = node("div");
    const count = data[index].length;
    const plural = {hypothesis: "Hypothesen", registration: "Registrierungen", run: "Läufe", claim: "Claims"};
    box.append(node("strong", count === 500 ? "500+" : number.format(count)), node("small", plural[kind]));
    byId("summary").append(box);
  });
}

function specification(title, value) {
  const details = node("details");
  details.append(node("summary", title), node("pre", JSON.stringify(value, null, 2)));
  return details;
}

function references(body, target) {
  const container = node("div", undefined, "linklist");
  const entries = {hypothesis: "Hypothese", protocol: "Protokoll", registration: "Registrierung", experiment: "Experiment",
    dataset: "Datenversion", predecessor: "Vorgängerlauf", strategy: "Strategie", run: "Lauf", source: "Quelle"};
  for (const [key, title] of Object.entries(entries)) {
    const ref = body[key];
    if (!ref || typeof ref !== "object" || typeof ref.id !== "string") continue;
    const open = node("button", `${title} v${ref.version}`);
    open.addEventListener("click", () => inspect(ref.id, ref.version));
    container.append(open);
  }
  if (container.childElementCount) target.append(container);
}

function renderMetrics(body, target) {
  const table = node("dl");
  for (const [key, item] of Object.entries(body.metrics || {})) {
    const value = item.value === null ? "–" : (item.unit === "fraction" ? percent : number).format(item.value);
    table.append(node("dt", metrics[key] || key), node("dd", value));
  }
  if (table.childElementCount) target.append(node("h3", "Kennzahlen"), table);
}

function renderChart(rows, target) {
  if (!rows.length) return;
  const canvas = node("canvas");
  canvas.width = 700;
  canvas.height = 286;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Kapitalentwicklung von Strategie und Benchmark auf Basis 1");
  const ctx = canvas.getContext("2d");
  const values = rows.flatMap((row) => [row.strategy, row.benchmark]);
  const minimum = Math.min(...values);
  const span = Math.max(...values) - minimum || 1;
  ctx.font = "16px system-ui";
  for (let i = 0; i <= 4; i++) {
    const y = 18 + i * 58;
    ctx.strokeStyle = "#39344a";
    ctx.beginPath(); ctx.moveTo(55, y); ctx.lineTo(683, y); ctx.stroke();
    ctx.fillStyle = "#b6afc3"; ctx.fillText(number.format(minimum + span * (1 - i / 4)), 7, y + 5);
  }
  for (const [key, color] of [["benchmark", "#b6afc3"], ["strategy", "#c3a9ff"]]) {
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.5;
    ctx.beginPath();
    rows.forEach((row, i) => {
      const x = 55 + i * 628 / Math.max(1, rows.length - 1);
      const y = 250 - (row[key] - minimum) / span * 232;
      if (i) ctx.lineTo(x, y); else ctx.moveTo(x, y);
    });
    ctx.stroke();
  }
  ctx.fillText(rows[0].at, 55, 274);
  ctx.fillText(rows.at(-1).at, 592, 274);
  const legend = node("p", undefined, "legend");
  legend.append(node("span", "━ Strategie"), node("span", "━ Benchmark"));
  target.append(node("h3", "Kapitalverlauf"), canvas, legend);
}

async function inspect(id, version) {
  const marker = ++state.selected;
  const side = byId("inspector");
  const target = byId("detail");
  side.hidden = false;
  target.replaceChildren(node("p", "Details werden geladen", "muted"));
  try {
    const item = await get("/v1/records/" + encodeURIComponent(id), version ? {version} : {});
    if (marker !== state.selected) return;
    const b = item.body;
    byId("detail-kind").textContent = (names[item.kind] || item.kind).toUpperCase();
    target.replaceChildren(node("h2", item.title));
    const tags = node("div", undefined, "tags");
    const verdict = b.outcome || b.status;
    for (const label of [`Version ${item.version}`, outcomes[verdict] || verdict, b.evidence_level,
      b.partition === "fixture" ? "Synthetische Daten" : null].filter(Boolean)) {
      const tag = node("span", label, "tag");
      tag.dataset.outcome = verdict || "";
      tags.append(tag);
    }
    target.append(tags);
    if (b.reason) target.append(node("p", b.reason));
    if (b.scope) target.append(node("p", b.scope, "muted"));
    references(b, target);
    if (item.kind === "run") {
      renderMetrics(b, target);
      if (b.artifacts && b.artifacts.series) {
        const [curve, manifest] = await Promise.all([
          get(`/v1/runs/${item.id}/series`), get(`/v1/runs/${item.id}/manifest`),
        ]);
        if (marker !== state.selected) return;
        renderChart(curve, target);
        if (manifest.reproduction) target.append(node("p",
          manifest.reproduction.status === "exact" ? "Innerhalb der registrierten Toleranzen reproduziert." :
            "Reproduktion mit Abweichungen.", "muted"));
        target.append(specification("Reproduktionsmanifest", manifest));
      }
    }
    if (item.kind === "meta_study") {
      const report = await get(`/v1/meta/${item.id}`);
      if (marker !== state.selected) return;
      target.append(node("h3", "Vergleichsauswertung"),
        node("p", `${report.observed} von ${report.assigned} Einheiten erfasst.`, "muted"),
        specification("Vergleichsbeleg", report));
    }
    target.append(specification("Objekt und Herkunft", item));
    const graph = await get(`/v1/graph/${item.id}`, {depth: 1});
    if (marker !== state.selected || version || graph.nodes.length < 2) return;
    const links = node("div", undefined, "linklist");
    for (const row of graph.nodes.filter((row) => row.id !== item.id)) {
      const link = node("button", row.title);
      link.addEventListener("click", () => inspect(row.id, row.version));
      links.append(link);
    }
    target.append(node("h3", "Verbundene Belege"), links);
  } catch (error) {
    if (marker !== state.selected) return;
    target.append(node("p", error.message, "muted"));
  }
}

async function analyze(task) {
  const selected = byId("projects").value;
  if (!selected) {
    byId("status").textContent = "";
    byId("results").append(node("p", "Wähle ein Forschungsprojekt, um seine Abdeckung und Prioritäten zu sehen.", "empty"));
    return;
  }
  const [coverage, priorities, contradictions] = await Promise.all(["coverage", "priorities", "contradictions"]
    .map((key) => get(`/v1/${key}/${selected}`)));
  if (task !== state.request) return;
  byId("status").textContent = "";
  const sections = [
    ["Forschungsabdeckung", coverage.coverage.map((row) =>
      `${row.mechanism} · ${row.asset_class} · ${row.runs} Läufe · ${row.registered} registriert · ${row.fixtures} synthetisch`)],
    ["Offene Forschungsfelder", coverage.gaps.map((row) => `${row.mechanism} · ${row.asset_class}`)],
    ["Priorisierte Aufgaben", priorities.map((row) => `${row.title} · ${number.format(row.score)}`)],
    ["Widersprüche", contradictions.map((row) => row.statement)],
  ];
  for (const [title, rows] of sections) {
    const block = node("section", undefined, "analysis");
    block.append(node("h3", title));
    if (rows.length) {
      const list = node("ul");
      rows.forEach((row) => list.append(node("li", row)));
      block.append(list);
    } else block.append(node("p", "Keine Einträge", "muted"));
    byId("results").append(block);
  }
  const form = node("form", undefined, "analysis");
  const label = node("label", "Freigegebene Forschungsbelege");
  const field = node("input");
  field.type = "search";
  field.required = true;
  field.maxLength = 400;
  field.placeholder = "Forschungsfrage eingeben";
  label.append(field);
  const submit = node("button", "Belege suchen");
  submit.type = "submit";
  const answer = node("div");
  answer.setAttribute("role", "status");
  form.append(label, submit, answer);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    submit.disabled = true;
    answer.replaceChildren(node("p", "Wird gesucht", "muted"));
    try {
      const result = await get("/v1/assistant", {project: selected, q: field.value});
      answer.replaceChildren(node("p", result.suggestion, "muted"));
      for (const source of result.sources) {
        const open = node("button", source.title);
        open.type = "button";
        open.addEventListener("click", () => inspect(source.ref.id, source.ref.version));
        answer.append(open);
      }
    } catch (error) {
      answer.replaceChildren(node("p", error.message, "muted"));
    } finally {
      submit.disabled = false;
    }
  });
  byId("results").append(form);
}

byId("navigation").querySelectorAll("button").forEach((button) => button.addEventListener("click", () => tab(button)));
byId("projects").addEventListener("change", () => { state.offset = 0; load(); });
byId("filters").addEventListener("submit", (event) => { event.preventDefault(); state.offset = 0; load(); });
byId("previous").addEventListener("click", () => { state.offset -= state.pageSize; load(); });
byId("next").addEventListener("click", () => { state.offset += state.pageSize; load(); });
byId("close").addEventListener("click", () => { ++state.selected; byId("inspector").hidden = true; });
updateKinds();
get("/v1/search", {kind: "project", limit: 500}).then((projects) => {
  projects.forEach((project) => {
    const option = node("option", project.title);
    option.value = project.id;
    byId("projects").append(option);
  });
}).catch(() => {});
load();
