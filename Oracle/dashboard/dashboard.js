"use strict";

const views = new Map([
  ["overview", "Übersicht"],
  ["events", "Ereignisse"],
  ["research", "Forschung"],
  ["graph", "Beziehungen"],
  ["operations", "Daten & Betrieb"],
]);

const eventTypes = new Map([
  ["rate_hike", "Zinserhöhung"],
  ["rate_cut", "Zinssenkung"],
  ["rate_hold", "Zins unverändert"],
  ["liquidity", "Liquidität"],
]);

const statuses = new Map([
  ["verified", ["Verifiziert", "good"]],
  ["candidate", ["Offen", "warn"]],
  ["disputed", ["Widerspruch", "warn"]],
  ["rejected", ["Abgelehnt", "bad"]],
  ["confirmed", ["Bestätigt", "good"]],
  ["inferred", ["Vermutet", "warn"]],
  ["refuted", ["Widerlegt", "bad"]],
  ["supported", ["Gestützt", "good"]],
  ["not_supported", ["Nicht gestützt", "bad"]],
  ["inconclusive", ["Offen", "warn"]],
  ["blocked", ["Blockiert", "warn"]],
  ["passed", ["Bestanden", "good"]],
  ["failed", ["Durchgefallen", "bad"]],
  ["not_run", ["Ausstehend", "neutral"]],
  ["ok", ["Erfolgreich", "good"]],
  ["unchanged", ["Unverändert", "good"]],
  ["error", ["Fehler", "bad"]],
  ["pending", ["Abruf ausstehend", "neutral"]],
  ["partial", ["Teilweise erfasst", "warn"]],
  ["unconfigured", ["Einrichtung offen", "warn"]],
  ["skipped", ["Übersprungen", "warn"]],
  ["warning", ["Warnung", "warn"]],
  ["info", ["Info", "neutral"]],
]);

const checkNames = new Map([
  ["point_in_time", "Historische Verfügbarkeit"],
  ["minimum_sample", "Stichprobe"],
  ["event_study", "Ereignisstudie"],
  ["placebo", "Placebo"],
  ["overlap_control", "Überlappungen"],
  ["backtest", "Backtest"],
  ["walk_forward", "Walk-forward"],
  ["double_cost", "Doppelte Kosten"],
  ["benchmark", "Benchmark"],
  ["random_timing", "Zufallstermine"],
  ["multiple_testing", "Mehrfachtests"],
  ["deflated_sharpe", "Deflated Sharpe Ratio"],
]);

const modes = new Map([
  ["fixture", "Testdaten"],
  ["development", "Entwicklungsfenster"],
  ["prospective", "Schattenbetrieb"],
]);

const berlin = "Europe/Berlin";
const germanNumber = new Intl.NumberFormat("de-DE");
const germanCurrency = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" });
const displayDate = new Intl.DateTimeFormat("de-DE", { timeZone: berlin, dateStyle: "medium", timeStyle: "short" });
const berlinDay = new Intl.DateTimeFormat("en-CA", { timeZone: berlin, year: "numeric", month: "2-digit", day: "2-digit" });
const chartDate = new Intl.DateTimeFormat("de-DE", { timeZone: "UTC", day: "2-digit", month: "2-digit" });
const dayLength = 24 * 60 * 60 * 1000;

const byId = (id) => document.getElementById(id);
let state = {};
let loaded = false;
let view = "overview";

function node(tag, className = "", text = "") {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text) element.textContent = text;
  return element;
}

function string(value, fallback = "—") {
  return typeof value === "string" && value.trim() ? value : fallback;
}

function items(value) {
  return Array.isArray(value) ? value.filter((item) => item && typeof item === "object") : [];
}

function label(map, value) {
  return map.get(value) ?? string(value).replaceAll("_", " ");
}

function date(value) {
  if (typeof value !== "string" || !value) return null;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

function time(value) {
  const parsed = date(value);
  const element = node("time", "table-date", parsed ? displayDate.format(parsed) : "—");
  if (parsed) element.dateTime = parsed.toISOString();
  return element;
}

function ordered(records, field) {
  return [...records].sort((a, b) => (date(b[field])?.getTime() ?? -Infinity) - (date(a[field])?.getTime() ?? -Infinity));
}

function badge(value) {
  const [text, tone] = statuses.get(string(value).toLowerCase()) ?? [string(value, "Unbekannt"), "neutral"];
  const element = node("span", "badge", text);
  element.dataset.tone = tone;
  return element;
}

function withSecondary(primary, secondary) {
  const element = node("span", "", string(primary));
  if (secondary) element.append(node("small", "table-secondary", string(secondary)));
  return element;
}

function empty(target, text) {
  target.replaceChildren(node("p", "empty", text));
}

function table(id, accessibleName, columns, rows, emptyText) {
  const target = byId(id);
  if (!rows.length) {
    empty(target, emptyText);
    return;
  }
  const scroll = node("div", "table-scroll");
  scroll.tabIndex = 0;
  scroll.setAttribute("role", "region");
  scroll.setAttribute("aria-label", accessibleName);
  const element = node("table");
  const header = element.createTHead().insertRow();
  for (const column of columns) {
    const heading = node("th", "", column);
    heading.scope = "col";
    header.append(heading);
  }
  const body = element.createTBody();
  for (const row of rows) {
    const tr = body.insertRow();
    row.forEach((value, index) => {
      const cell = tr.insertCell();
      if (index === 0) cell.className = "table-main";
      cell.append(value instanceof Node ? value : string(value));
    });
  }
  scroll.append(element);
  target.replaceChildren(scroll);
}

function setOptions(id, data, allLabel, format) {
  const select = byId(id);
  const current = select.value;
  const values = [...new Set(data.filter((value) => typeof value === "string" && value))]
    .sort((a, b) => format(a).localeCompare(format(b), "de"));
  select.replaceChildren(new Option(allLabel, ""), ...values.map((value) => new Option(format(value), value)));
  select.value = values.includes(current) ? current : "";
}

function metrics() {
  const result = [
    ["Ereignisse", "events"],
    ["Datenquellen", "sources"],
    ["Hypothesen", "hypotheses"],
    ["Prüfergebnisse", "results"],
  ].map(([title, key]) => {
    const card = node("div", "metric");
    const value = node("dd", "", loaded ? germanNumber.format(items(state[key]).length) : "—");
    if (key === "events") value.dataset.accent = "";
    card.append(node("dt", "", title), value);
    return card;
  });
  byId("metrics").replaceChildren(...result);
}

function dayKey(timestamp) {
  const parts = new Map(berlinDay.formatToParts(timestamp).map(({ type, value }) => [type, value]));
  return [parts.get("year"), parts.get("month"), parts.get("day")].join("-");
}

function activity(events) {
  const target = byId("activity-bars");
  const total = byId("activity-count");
  if (!loaded) {
    total.textContent = "";
    empty(target, "Der Datenstand ist noch offen.");
    return;
  }
  const today = new Date(dayKey(date(state.generated_at) ?? new Date()) + "T00:00:00Z");
  const daily = new Map();
  for (const item of events) {
    const timestamp = date(item.available_at);
    if (!timestamp) continue;
    const key = dayKey(timestamp);
    daily.set(key, (daily.get(key) ?? 0) + 1);
  }
  const counts = Array.from({ length: 7 }, (_, index) => {
    const currentDay = new Date(today.getTime() - (6 - index) * dayLength);
    return [currentDay, daily.get(currentDay.toISOString().slice(0, 10)) ?? 0];
  });
  total.textContent = germanNumber.format(counts.reduce((sum, entry) => sum + entry[1], 0));
  const high = Math.max(1, ...counts.map((entry) => entry[1]));
  const list = node("ol", "chart");
  for (const [currentDay, count] of counts) {
    const column = node("li", "chart-column");
    const displayed = chartDate.format(currentDay);
    column.setAttribute("aria-label", displayed + " – " + germanNumber.format(count) + " Ereignisse");
    const track = node("div", "chart-track");
    track.setAttribute("aria-hidden", "true");
    const bar = node("div", "chart-bar");
    bar.style.setProperty("--bar-height", (100 * count / high) + "%");
    if (currentDay.getTime() === today.getTime()) bar.dataset.today = "";
    track.append(bar);
    column.append(node("span", "chart-count", germanNumber.format(count)), track, node("span", "chart-label", displayed));
    list.append(column);
  }
  target.replaceChildren(list);
}

function eventFeed(events) {
  const target = byId("event-feed");
  if (!events.length) {
    empty(target, "Keine Ereignisse im Datenstand.");
    return;
  }
  const list = node("ul", "feed");
  for (const event of events.slice(0, 6)) {
    const row = node("li", "feed-item");
    const main = node("div");
    const title = node("p", "feed-title", string(event.title));
    const description = node("p", "feed-time");
    description.append(label(eventTypes, event.event_type) + " · ", time(event.available_at));
    main.append(title, description);
    row.append(main, badge(event.status));
    list.append(row);
  }
  target.replaceChildren(list);
}

function renderEvents() {
  const search = byId("event-search").value.trim().toLocaleLowerCase("de");
  const type = byId("event-type").value;
  const status = byId("event-status").value;
  const period = Number(byId("event-period").value);
  const now = (date(state.generated_at) ?? new Date()).getTime();
  const events = ordered(items(state.events), "available_at");
  const filtered = events.filter((event) => {
    const haystack = [event.title, event.event_id, label(eventTypes, event.event_type)].map((value) => string(value, "")).join(" ").toLocaleLowerCase("de");
    const available = date(event.available_at)?.getTime();
    return (!search || haystack.includes(search))
      && (!type || event.event_type === type)
      && (!status || event.status === status)
      && (!period || (available >= now - period * dayLength && available <= now));
  });
  byId("event-count").textContent = germanNumber.format(filtered.length) + " von " + germanNumber.format(events.length) + " Ereignissen";
  table("event-table", "Ereignisse", ["Meldung", "Typ", "Status", "Verfügbar (Berlin)"], filtered.map((event) => [
    withSecondary(event.title, event.event_id),
    label(eventTypes, event.event_type),
    badge(event.status),
    time(event.available_at),
  ]), events.length ? "Keine Ereignisse für diese Filter." : "Keine Ereignisse im Datenstand.");
}

function validationResults() {
  const target = byId("validation-results");
  const results = ordered(items(state.results), "completed_at");
  if (!results.length) {
    empty(target, "Keine Prüfergebnisse vorhanden.");
    return;
  }
  const opened = new Set([...target.querySelectorAll("details[open]")].map((element) => element.dataset.key));
  const list = node("ul", "result-list");
  for (const result of results) {
    const row = node("li", "result-item");
    const details = node("details");
    const summary = node("summary");
    const heading = node("span", "result-heading");
    const mode = label(modes, result.mode);
    const identifier = string(result.hypothesis_id, string(result.request_id));
    const metadata = node("span", "result-metadata");
    metadata.append(mode + " · ", time(result.completed_at));
    heading.append(node("span", "result-id", identifier), badge(result.outcome), metadata);
    summary.append(heading);
    details.append(summary);
    const body = node("div", "result-details");
    if (result.request_id && result.request_id !== identifier) {
      body.append(node("p", "result-metadata", "Auftrag " + string(result.request_id)));
    }
    if (Array.isArray(result.reasons)) {
      const reasons = node("ul", "run-reasons");
      for (const reason of result.reasons) reasons.append(node("li", "", string(reason)));
      if (reasons.childElementCount) body.append(reasons);
    }
    if (result.checks && typeof result.checks === "object") {
      const checks = node("dl", "run-checks");
      for (const [key, value] of Object.entries(result.checks)) {
        const definition = node("dd");
        definition.append(badge(value));
        checks.append(node("dt", "", label(checkNames, key)), definition);
      }
      if (checks.childElementCount) body.append(checks);
    }
    details.dataset.key = [result.request_id, result.completed_at, result.result_version].join("|");
    details.open = opened.has(details.dataset.key);
    details.append(body);
    row.append(details);
    list.append(row);
  }
  target.replaceChildren(list);
}

function renderResearch() {
  const hypotheses = ordered(items(state.hypotheses), "registered_at");
  table("hypothesis-table", "Hypothesenregister", ["Forschungsfrage", "Familie", "Registriert (Berlin)", "Status"], hypotheses.map((item) => [
    withSecondary(item.question, item.hypothesis_id),
    string(item.family_id),
    time(item.registered_at),
    node("span", "badge", item.locked ? "Gesperrt" : "Registriert"),
  ]), "Keine Hypothesen registriert.");
  validationResults();
}

function renderRelationships() {
  const relationships = items(state.relationships);
  const selected = byId("relationship-status").value;
  const entities = new Map(items(state.entities).map((item) => [item.entity_id, item.label]));
  table("relationship-table", "Wirtschaftliche Beziehungen", ["Ausgangsentität", "Beziehung", "Zielentität", "Status"], relationships
    .filter((item) => !selected || item.status === selected)
    .map((item) => [
      string(entities.get(item.subject_id), string(item.subject_id)),
      string(item.relation_type).replaceAll("_", " "),
      string(entities.get(item.object_id), string(item.object_id)),
      badge(item.status),
    ]), relationships.length ? "Keine Beziehungen für diesen Belegstatus." : "Keine Beziehungen erfasst.");
}

function renderBudget() {
  const target = byId("cost-budget");
  const budget = state.costs;
  if (!budget || !Number.isFinite(budget.committed_cents) || !Number.isFinite(budget.limit_cents)) {
    target.replaceChildren(node("p", "budget-month", "Keine Kosteninformationen vorhanden."));
    return;
  }
  const center = node("p", "budget-amount", germanCurrency.format(budget.committed_cents / 100));
  center.append(node("small", "budget-limit", " von " + germanCurrency.format(budget.limit_cents / 100)));
  const monthly = node("p", "budget-month", string(budget.billing_month, "Aktueller Monat"));
  const progress = node("progress");
  progress.max = budget.limit_cents > 0 ? budget.limit_cents : 1;
  progress.value = budget.committed_cents;
  progress.setAttribute("aria-label", "Gebundenes Monatsbudget");
  if (budget.committed_cents > budget.limit_cents) progress.dataset.exceeded = "";
  target.replaceChildren(monthly, center, progress);
}

function renderOperations() {
  const sources = ordered(items(state.sources), "fetched_at");
  table("source-table", "Datenquellen", ["Quelle", "Abrufstatus", "Letzter Abruf (Berlin)"], sources.map((source) => [
    withSecondary(source.name, source.source_id),
    badge(source.status),
    time(source.fetched_at),
  ]), "Keine Datenquellen registriert.");
  renderBudget();
  const shadowCount = state.health?.shadow_observations;
  byId("shadow-count").textContent = Number.isInteger(shadowCount)
    ? germanNumber.format(shadowCount) + " Beobachtungen im Schattenbetrieb" : "";
  const reports = ordered(items(state.reports), "generated_at");
  table("report-table", "Berichte", ["Bericht", "Zeitraum ab", "Neue Ereignisse", "Neue Hypothesen", "Erstellt (Berlin)"], reports.map((report) => [
    report.kind === "weekly" ? "Wochenbericht" : "Tagesbericht",
    string(report.period_start),
    germanNumber.format(report.events),
    germanNumber.format(report.hypotheses),
    time(report.generated_at),
  ]), "Keine Berichte vorhanden.");
  const logs = ordered(items(state.logs), "recorded_at");
  table("system-logs", "Systemprotokoll", ["Eintrag", "Stufe", "Zeit (Berlin)"], logs.map((log) => [
    withSecondary(log.message, log.component),
    badge(log.level),
    time(log.recorded_at),
  ]), "Keine Systemmeldungen vorhanden.");
}

function render() {
  const events = ordered(items(state.events), "available_at");
  const relationships = items(state.relationships);
  setOptions("event-type", events.map((item) => item.event_type), "Alle Typen", (value) => label(eventTypes, value));
  setOptions("event-status", events.map((item) => item.status), "Alle Status", (value) => badge(value).textContent);
  setOptions("relationship-status", relationships.map((item) => item.status), "Alle Status", (value) => badge(value).textContent);
  metrics();
  activity(events);
  eventFeed(events);
  renderEvents();
  renderResearch();
  renderRelationships();
  renderOperations();
}

function navigate(focus = false) {
  const requested = location.hash.slice(1);
  if (requested === "content") return;
  view = views.has(requested) ? requested : "overview";
  for (const [key] of views) byId("view-" + key).hidden = key !== view;
  for (const link of document.querySelectorAll("[data-view]")) {
    if (link.dataset.view === view) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  byId("page-title").textContent = views.get(view);
  document.title = views.get(view) + " | Oracle";
  if (focus) {
    byId("page-title").focus();
    window.scrollTo(0, 0);
  }
}

function databaseStatus(text, tone) {
  byId("database-status").textContent = text;
  byId("database-dot").dataset.state = tone;
}

function warning(text) {
  const element = byId("warning");
  element.textContent = text;
  element.hidden = !text;
}

async function refresh() {
  const button = byId("refresh");
  if (button.disabled) return;
  button.disabled = true;
  const request = new AbortController();
  const timeout = setTimeout(() => request.abort(), 15000);
  try {
    const response = await fetch("/api/state", { cache: "no-store", signal: request.signal });
    if (!response.ok) throw new Error("Oracle state unavailable");
    const next = await response.json();
    if (!next || typeof next !== "object" || Array.isArray(next)) throw new Error("Invalid Oracle state");
    state = next;
    loaded = true;
    const timestamp = date(state.generated_at);
    byId("data-timestamp").textContent = timestamp ? "Datenstand " + displayDate.format(timestamp) + " (Berlin)" : "Datenstand geladen";
    const mode = byId("data-mode");
    mode.hidden = typeof state.demo !== "boolean";
    mode.textContent = state.demo ? "Testdaten" : "Oracle-Daten";
    mode.dataset.demo = String(state.demo);
    if (state.health?.db === true) {
      databaseStatus("Datenbank verfügbar", "ok");
    } else if (state.health?.db === false) {
      databaseStatus("Datenbank nicht verfügbar", "error");
    } else {
      databaseStatus("Datenbankstatus unbekannt", "unknown");
    }
    warning(state.health?.db === false ? "Oracle meldet eine nicht verfügbare Datenbank." : "");
    render();
  } catch {
    databaseStatus("Oracle nicht erreichbar", "error");
    if (!loaded) byId("data-timestamp").textContent = "Kein Datenstand verfügbar";
    warning(loaded ? "Aktualisierung fehlgeschlagen. Der zuletzt geladene Datenstand wird angezeigt." : "Oracle-Daten konnten nicht geladen werden.");
  } finally {
    clearTimeout(timeout);
    button.disabled = false;
  }
}

byId("refresh").addEventListener("click", refresh);
byId("event-filters").addEventListener("submit", (event) => event.preventDefault());
byId("event-filters").addEventListener("input", renderEvents);
byId("event-filters").addEventListener("reset", () => requestAnimationFrame(renderEvents));
byId("relationship-status").addEventListener("change", renderRelationships);
window.addEventListener("hashchange", () => navigate(true));
navigate();
render();
refresh();
