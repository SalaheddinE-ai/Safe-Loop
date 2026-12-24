import { contacts, drawCircuit, selector, testNames } from "./circuit.js";
import { compareView } from "./compare.js";
import { h, lines, number, switchLanguage, t } from "./text.js";

const $ = (id) => document.getElementById(id);
const s = { list: [], total: 0, stats: {}, filter: "", id: null, task: null, attempts: [], at: 0, contact: null, view: "loop", chosen: [], follow: true, stopping: false };
let draft = { user_request: "", test_strategy: "from solution import add\n\n\ndef test_add():\n    assert add(1, 2) == 3\n", requirements: "", maximum_attempts: 3, timeout_seconds: 600, maximum_cost: 1, model: "" };
let token = "", stream = null, replay = null;
try { token = sessionStorage.getItem("safeloop-token") ?? ""; } catch { /* storage refused */ }

/* ---- API ---- */
class ApiError extends Error { constructor(status, message, retry) { super(message); this.status = status; this.retry = retry; } }
async function call(path, options = {}) {
  let r;
  try {
    r = await fetch(`/api/v1${path}`, { ...options, headers: { ...(token && { Authorization: `Bearer ${token}` }), ...(options.body && { "Content-Type": "application/json" }) } });
  } catch (e) { if (e.name === "AbortError") throw e; throw new ApiError(0, t("down")); }
  if (r.status === 401) { await askToken(!!token); return call(path, options); }
  if (options.raw && r.ok) return r;
  const body = await r.json().catch(() => ({}));
  if (!r.ok && path !== "/health") {
    const details = body.error?.details?.map?.((d) => d.msg).join(". ");
    const retry = +(r.headers.get("Retry-After") ?? 5);
    throw new ApiError(r.status, r.status === 429 && r.headers.has("Retry-After") ? t("limit", retry) : details || body.error?.message || `HTTP ${r.status}`, retry);
  }
  return body;
}
let asking = null;
function askToken(refused) {
  asking ??= new Promise((done) => {
    const input = h("input", { id: "token", type: "password", autocomplete: "off", required: true });
    const form = h("form", { onsubmit: (e) => { e.preventDefault(); token = input.value.trim(); try { sessionStorage.setItem("safeloop-token", token); } catch { /* storage refused */ } $("ask").close(); asking = null; done(); } },
      h("label", { for: "token" }, t("token")), h("p", {}, t("tokenWhy")), refused && h("p", { class: "bad", role: "alert" }, t("tokenBad")), input, h("button", { class: "act strong" }, t("enter")));
    $("ask").oncancel = (e) => e.preventDefault();
    $("ask").replaceChildren(form); $("ask").showModal();
  });
  return asking;
}
const alarms = {};
function alarm(source, message) { alarms[source] = message; const all = Object.values(alarms).filter(Boolean); $("alarm").hidden = !all.length; $("alarm").textContent = all.join(" "); }
async function guard(work) { // run something that talks to the API; say so when it fails, and retry when that can help
  try { await work(); alarm("api", ""); } catch (e) {
    if (e.name === "AbortError") return;
    if (!(e instanceof ApiError)) throw e;
    alarm("api", e.message);
    if (e.status === 0 || e.status === 429) setTimeout(() => guard(work), 1000 * (e.retry ?? 4));
  }
}

/* ---- tasks ---- */
const over = (task) => !["PENDING", "RUNNING"].includes(task.status);
const nameOf = (title) => title.match(/([A-Za-z_]\w*)\(/)?.[1] ?? (title.length > 30 ? title.slice(0, 29) + "…" : title);
async function loadList(more = false) {
  const query = new URLSearchParams({ limit: 20, offset: more ? s.list.length : 0, ...(s.filter && { status: s.filter }) });
  const [page, stats] = await Promise.all([call(`/tasks?${query}`), call("/stats")]);
  s.list = more ? [...s.list, ...page.items] : page.items; s.total = page.total; s.stats = stats.by_status;
  drawRail();
}
function drawRail() {
  const all = Object.values(s.stats).reduce((a, b) => a + b, 0);
  $("filter").setAttribute("aria-label", t("show"));
  $("filter").replaceChildren(h("option", { value: "" }, `${t("all")} (${all})`), ...Object.entries(s.stats).map(([k, n]) => h("option", { value: k, selected: k === s.filter }, `${t(k)} (${n})`)));
  $("rail").setAttribute("aria-label", t("tasks"));
  $("rail").replaceChildren(...s.list.map((x) => h("a", { href: `#/task/${x.task_id}`, title: x.title, "aria-current": x.task_id === s.id && s.view !== "new" ? "true" : null },
    h("span", { class: `dot ${x.status === "SUCCESS" ? "ok" : over(x) ? "bad" : "busy"}`, role: "img", "aria-label": t(x.status) }), nameOf(x.title))),
  ...(s.list.length < s.total ? [h("button", { onclick: () => guard(() => loadList(true)) }, t("older"))] : []), ...(s.list.length ? [] : [h("span", { class: "empty" }, t("none"))]));
  $("rail").querySelector("[aria-current]")?.scrollIntoView({ block: "nearest", inline: "nearest" });
}
async function loadTask(id) {
  const [task, page] = await Promise.all([call(`/tasks/${id}`), call(`/tasks/${id}/attempts?include_code=true`)]);
  if (id !== s.id) return;
  s.task = task;
  s.attempts = page.items.map((x) => {
    const mine = x.artifact && (!x.verification || x.verification.artifact_id === x.artifact.artifact_id); // else: the code of an earlier attempt
    return { ...x, code: mine ? x.artifact.source_code : null };
  });
  if (over(task)) s.stopping = false;
  const last = positions() - 1;
  if (s.follow || s.at > last) { if (s.at !== last) s.contact = null; s.at = Math.max(0, last); }
  draw();
}
const positions = () => s.attempts.length + (s.task && !over(s.task) && s.attempts.length < s.task.spec.maximum_attempts ? 1 : 0);
async function listen(id) { // the event stream says when something changed; the data is then read again
  stream?.abort(); const mine = (stream = new AbortController());
  while (s.id === id && !mine.signal.aborted && !over(s.task)) {
    try {
      const reader = (await call(`/tasks/${id}/events`, { raw: true, signal: mine.signal })).body.pipeThrough(new TextDecoderStream()).getReader();
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        if (value.includes("event:")) await loadTask(id);
        if (over(s.task)) break;
      }
      alarm("api", "");
    } catch (e) {
      if (e.name === "AbortError") return;
      alarm("api", e instanceof ApiError ? e.message : t("down"));
    }
    if (!over(s.task) && !mine.signal.aborted) { await new Promise((r) => setTimeout(r, 3000)); await guard(() => loadTask(id)); }
  }
  if (!mine.signal.aborted) guard(loadList);
}

/* ---- the page follows the address: #/new, #/task/<id>, #/task/<id>/compare ---- */
async function route() {
  clearInterval(replay);
  const [, page, id, view] = location.hash.split("/");
  if (page === "task" && id) {
    if (id !== s.id) {
      Object.assign(s, { id, task: null, attempts: [], at: 0, contact: null, follow: true, chosen: [], stopping: false });
      s.view = view === "compare" ? "compare" : "loop"; $("main").replaceChildren(); drawRail();
      await guard(async () => { try { await loadTask(id); } catch (e) { if (e.status === 404) { s.id = null; $("main").replaceChildren(h("p", { class: "req" }, t("gone"))); return; } throw e; } if (s.id === id) listen(id); });
    } else { s.view = view === "compare" ? "compare" : "loop"; drawRail(); draw(); }
  } else if (page === "new" || !s.list.length) { stream?.abort(); Object.assign(s, { view: "new", id: null }); drawRail(); drawNew(); }
  else location.replace(`#/task/${s.list[0].task_id}`);
}

/* ---- the circuit ---- */
function fusesOf(task, used) {
  const x = task.spec, why = task.termination_reason, spent = over(task) ? task.duration : Math.max(0, (Date.now() - new Date(task.created_at)) / 1000);
  return [{ name: t("attempts"), used, max: x.maximum_attempts, blown: why === "MAX_ATTEMPTS_REACHED" && s.at === s.attempts.length - 1 },
    { name: t("time"), used: Math.min(spent, x.timeout_seconds), max: x.timeout_seconds, unit: " s", blown: why === "DEADLINE" },
    ...(task.total_cost_usd > 0 || why === "COST_LIMIT" ? [{ name: t("budget"), used: task.total_cost_usd, max: x.maximum_cost, unit: " $", digits: 4, blown: why === "COST_LIMIT" }] : [])];
}
function draw() {
  if (s.view === "new" || !s.task) return;
  if (s.view === "compare" && s.attempts.filter((a) => a.code).length > 1) return drawCompare();
  const { task } = s, a = s.attempts[s.at], pending = !a && !over(task), list = contacts(task.spec.test_strategy, a, pending ? "wait" : "idle");
  if (!list.some((c) => c.id === s.contact)) s.contact = (list.find((c) => c.state === "open") ?? list.find((c) => !c.fixed) ?? list[0]).id;
  if (!$("circuit")) $("main").replaceChildren(h("p", { class: "req", id: "req" }), h("div", { id: "circuit" }), h("section", { class: "bench", id: "bench" }));
  $("req").textContent = task.spec.user_request;
  const lamp = pending ? "running" : a?.attempt.outcome === "SUCCESS" ? "accepted" : "cut";
  const show = () => drawCircuit($("circuit"), list, { model: task.model.split("/").slice(1).join("/") || task.model, selected: s.contact, state: pending ? "wait" : "", lamp, fuses: fusesOf(task, a ? s.at + 1 : pending ? s.at + 1 : 0), pick: (id) => { s.contact = id; draw(); $("circuit").querySelector(`[data-k="${CSS.escape(id)}"]`)?.focus({ preventScroll: true }); } });
  s.redraw = show; show();
  const knobHadFocus = $("bench").querySelector(".knob")?.contains(document.activeElement), codeAt = $("bench").querySelector(".code");
  const keep = codeAt && +codeAt.dataset.at === s.at ? codeAt.scrollTop : null;
  $("bench").replaceChildren(switches(task), codePlate(task, a, pending), whyPlate(task, a, list.find((c) => c.id === s.contact)));
  const code = $("bench").querySelector(".code"), changed = code?.querySelector(".new,.old");
  if (code) code.scrollTop = keep ?? (changed ? changed.offsetTop - 50 : 0);
  if (knobHadFocus) $("bench").querySelector('.pos[tabindex="0"]')?.focus({ preventScroll: true });
  const said = `${nameOf(task.title)}, ${t("attempt")} ${s.at + 1}: ${t(lamp)}`;
  if ($("live").textContent !== said) $("live").textContent = said;
}
function turn(i) { s.at = i; s.follow = i === positions() - 1; const open = contacts(s.task.spec.test_strategy, s.attempts[i]).find((c) => c.state === "open"); if (open) s.contact = open.id; draw(); }
function switches(task) {
  const n = positions();
  return h("div", { class: "switches" }, n > 0 && [h("span", { class: "b" }, t("attempt")), selector(n, s.at, (i) => { clearInterval(replay); turn(i); })],
    !over(task) && h("button", { class: "estop", disabled: s.stopping, onclick: stop }, h("span", {}, s.stopping ? t("stopping") : t("stop"))),
    over(task) && n > 1 && h("button", { class: "act", onclick: () => { clearInterval(replay); turn(0); replay = setInterval(() => (s.at < n - 1 ? turn(s.at + 1) : clearInterval(replay)), 1400); } }, t("replay")),
    s.attempts.filter((a) => a.code).length > 1 && h("a", { class: "act", href: `#/task/${task.task_id}/compare` }, t("compare")),
    over(task) && h("button", { class: "act", onclick: () => { const x = task.spec; draft = { ...x, requirements: x.requirements.join("\n"), model: x.model_preferences[0] ?? "" }; location.hash = "#/new"; } }, t("redo")));
}
async function stop() {
  s.stopping = true; draw();
  await guard(async () => { try { await call(`/tasks/${s.id}/cancel`, { method: "POST" }); } catch (e) { s.stopping = false; if (e.status !== 409) throw e; await loadTask(s.id); } });
}
function codePlate(task, a, pending) {
  if (pending) return h("div", { class: "plate" }, h("p", { class: "note b" }, task.status === "PENDING" ? t("queued") : t("writing", s.at + 1)), task.status !== "PENDING" && h("p", { class: "note" }, t("writingMore")));
  if (!a?.code) return h("div", { class: "plate" }, h("p", { class: "note b" }, a ? t("noCode") : `${t("end")} ${t(task.termination_reason)}`));
  const now = a.code.trimEnd().split("\n"); let before = s.at - 1;
  while (before >= 0 && !s.attempts[before].code) before--;
  const old = before < 0 ? null : s.attempts[before].code.trimEnd().split("\n");
  const pairs = old ? lines(old, now) : now.map((_, j) => [j, j]), added = pairs.filter(([i]) => i === null).length, removed = pairs.filter(([, j]) => j === null).length;
  return h("div", { class: "plate" },
    h("h2", {}, t("codeOf", s.at + 1), h("span", {}, !old ? t("first") : added === 1 ? t("changed1") : added ? t("changed", added) : removed ? t("removedOnly") : "")),
    old && !added && !removed && h("p", { class: "same" }, t("same", before + 1)),
    h("pre", { class: "code", tabindex: 0, "aria-label": t("codeOf", s.at + 1), "data-at": s.at }, pairs.map(([i, j]) => h("div", { class: j === null ? "old" : i === null ? "new" : "" }, (j === null ? old[i] : now[j]) || " "))),
    h("button", { class: "link", onclick: () => { const url = URL.createObjectURL(new Blob([a.code], { type: "text/x-python" })); h("a", { href: url, download: `solution_attempt${s.at + 1}.py` }).click(); URL.revokeObjectURL(url); } }, t("download")));
}
function sourceOf(source, id) {
  const all = source.split("\n"), from = all.findIndex((l) => new RegExp(`^\\s*(async\\s+)?def\\s+${id}\\b`).test(l));
  if (from < 0) return "";
  const deep = all[from].search(/\S/); let to = from + 1;
  while (to < all.length && (!all[to].trim() || all[to].search(/\S/) > deep)) to++;
  return all.slice(from, to).join("\n").trimEnd();
}
function gap(message, source) { // what the test got and what it expected, when the message says it plainly
  const first = message.split("\n")[0].replace(/^AssertionError: /, "");
  if (/DID NOT RAISE/.test(first)) return [t("noError"), first.match(/'([\w.]+)'/)?.[1] ?? t("error")];
  const m = first.match(/^assert (.+?) == (.+)$/);
  if (!m || first.includes("...") || / == .* == /.test(first)) return null;
  return /assert\s+[\d'"[({-][^()]*==\s*\w+\(/.test(source) ? [m[2], m[1]] : [m[1], m[2]];
}
function whyPlate(task, a, c) {
  const out = [], source = c.fixed ? "" : sourceOf(task.spec.test_strategy, c.id);
  if (c.state === "idle") out.push(h("p", {}, t("notReached")));
  else if (c.state === "closed") out.push(h("p", {}, c.id === "syntax" ? t("syntaxOk") : c.id === "allowed" ? t("allowedOk") : c.id === "run" ? t("runOk", number(a.verification.execution_duration, 1)) : t("passes")));
  else if (c.state === "open") {
    const seen = !c.fixed && gap(c.message, source);
    if (c.id === "allowed") out.push(h("p", {}, t("allowedBad")));
    if (seen) out.push(h("dl", { class: "gap" }, h("dt", {}, t("got")), h("dd", { class: "bad" }, seen[0]), h("dt", {}, t("expected")), h("dd", { class: "good" }, seen[1])), c.message.includes("\n") && h("details", {}, h("summary", {}, t("fullMessage")), h("pre", {}, c.message)));
    else if (c.message) out.push(h("h3", {}, t("error")), h("pre", {}, c.message));
  }
  if (source) out.push(h("h3", {}, t("theTest")), h("pre", {}, source));
  if (over(task) && s.at >= s.attempts.length - 1) out.push(h("p", {}, h("b", {}, t("end")), " ", t(task.termination_reason), task.status === "SUCCESS" && ` ${t("notProof")}`));
  return h("div", { class: "plate" }, h("h2", {}, c.name, h("span", { class: c.state === "open" ? "bad" : c.state === "closed" ? "good" : "" }, t(c.state))), h("div", { class: "why", tabindex: 0, role: "group", "aria-label": c.name }, out));
}
function drawCompare() {
  const kept = s.attempts.map((a, i) => ({ ...a, number: i })).filter((a) => a.code);
  s.chosen = s.chosen.filter((i) => s.attempts[i]?.code);
  if (!s.chosen.length) s.chosen = kept.slice(-3).map((a) => a.number);
  s.redraw = null;
  $("main").replaceChildren(h("p", { class: "bar" }, h("a", { class: "act", href: `#/task/${s.id}` }, t("back"))), compareView(s.attempts, s.task.spec.test_strategy, s.chosen, (x) => { const from = [...document.querySelectorAll(".inks button")].indexOf(document.activeElement); s.chosen = x; drawCompare(); document.querySelectorAll(".inks button")[from]?.focus(); }));
}

/* ---- a new task: writing a test adds a contact ---- */
function drawNew() {
  const field = (id, key, tag = "input", more = {}) => h("div", { class: "field" }, h("label", { for: id }, t(key)), h(tag, { id, value: tag === "input" ? draft[id] : null, oninput: (e) => { draft[id] = e.target.value; show(); }, ...more }));
  const message = h("p", { id: "message", class: "bad", role: "alert" }), send = h("button", { class: "act strong" }, t("go"));
  const form = h("form", { class: "bench", novalidate: true, onsubmit: (e) => { e.preventDefault(); submit(message, send); } },
    h("div", { class: "switches left" }, field("maximum_attempts", "maxAttempts", "input", { type: "number", min: 1, max: 10 }), field("timeout_seconds", "maxTime", "input", { type: "number", min: 1, max: 3600 }), send, message),
    h("div", { class: "plate" }, field("test_strategy", "tests", "textarea", { class: "m", spellcheck: "false", "aria-describedby": "hint" }), h("p", { class: "note", id: "hint" }, t("testsHint"))),
    h("div", { class: "plate" }, field("user_request", "need", "textarea", { rows: 6 }), field("requirements", "requirements", "textarea", { rows: 3 }), h("div", { class: "pair" }, field("maximum_cost", "maxCost", "input", { type: "number", min: 0, max: 100, step: "any" }), field("model", "modelKey"))));
  $("main").replaceChildren(h("div", { id: "circuit" }), form);
  for (const id of ["test_strategy", "user_request", "requirements"]) $(id).value = draft[id];
  function show() {
    drawCircuit($("circuit"), contacts(draft.test_strategy, null, "wait"), { model: draft.model || "auto", selected: null, state: "wait", lamp: "", pick: (id) => { const at = draft.test_strategy.indexOf(`def ${id}`), box = $("test_strategy"); box.focus(); if (at >= 0) box.setSelectionRange(at, at + 4 + id.length); },
      fuses: [{ name: t("attempts"), used: 0, max: +draft.maximum_attempts || 0 }, { name: t("time"), used: 0, max: +draft.timeout_seconds || 0, unit: " s" }] });
    $("circuit").querySelector(".source").classList.remove("busy");
  }
  s.redraw = show; show();
}
async function submit(message, send) {
  message.textContent = draft.user_request.trim().length < 10 ? t("needShort") : testNames(draft.test_strategy).length ? "" : t("needTests");
  if (message.textContent) return $(draft.user_request.trim().length < 10 ? "user_request" : "test_strategy").focus();
  send.disabled = true;
  try {
    const { task_id } = await call("/tasks", { method: "POST", body: JSON.stringify({ user_request: draft.user_request, test_strategy: draft.test_strategy, requirements: draft.requirements.split("\n").filter((x) => x.trim()), constraints: draft.constraints ?? [],
      maximum_attempts: +draft.maximum_attempts, timeout_seconds: +draft.timeout_seconds, maximum_cost: +draft.maximum_cost, model_preferences: draft.model.trim() ? [draft.model.trim()] : [] }) });
    s.filter = ""; location.hash = `#/task/${task_id}`; await guard(loadList);
  } catch (e) { if (!(e instanceof ApiError)) throw e; message.textContent = e.message; } finally { send.disabled = false; }
}

/* ---- start ---- */
function frame() { $("new").textContent = t("wire"); $("lang").textContent = t("other"); $("lang").setAttribute("aria-label", t("otherLabel")); $("lang").lang = document.documentElement.lang === "fr" ? "en" : "fr"; }
async function health() {
  try { const x = await call("/health"); alarm("sandbox", x.sandbox?.ok === false ? t("noSandbox", x.sandbox.detail) : ""); } catch { /* the other calls already report a dead API */ }
}
$("new").onclick = () => { location.hash = "#/new"; };
$("filter").onchange = (e) => { s.filter = e.target.value; guard(loadList); };
$("lang").onclick = () => { switchLanguage(); frame(); drawRail(); const c = $("circuit"); if (c) c.dataset.signature = ""; if (s.view === "new") drawNew(); else draw(); health(); };
addEventListener("hashchange", route);
new ResizeObserver(() => s.redraw?.()).observe($("main"));
setInterval(() => { if (s.view === "loop" && s.task && !over(s.task) && $("circuit")) s.redraw?.(); }, 1000);
setInterval(health, 30000);
frame(); health();
guard(async () => { await loadList(); await route(); });
