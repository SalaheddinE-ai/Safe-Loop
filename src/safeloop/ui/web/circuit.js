// The safety loop: every check is a contact in series. One open contact cuts the current.
import { g, number, t } from "./text.js";

export const testNames = (source) => [...new Set([...source.matchAll(/^[ \t]*(?:async[ \t]+)?def[ \t]+(test\w*)/gm)].map((m) => m[1]))];
const base = (node) => node.split("::").pop().replace(/\[.*$/s, "");

export function contacts(tests, attempt, unknown = "idle") {
  const v = attempt?.verification, names = testNames(tests);
  const fixed = (syntax, allowed, run) => [
    { id: "syntax", name: t("syntax"), state: syntax, fixed: true, message: syntax === "open" ? v.sanitized_diagnostics : "" },
    { id: "allowed", name: t("allowed"), state: allowed, fixed: true, message: allowed === "open" ? v.sanitized_diagnostics : "" },
    { id: "run", name: t("run"), state: run, fixed: true, message: run === "open" ? v.sanitized_diagnostics : "" }];
  if (!v) return [...fixed(unknown, unknown, unknown), ...names.map((id) => ({ id, name: id, state: unknown }))];
  const details = v.test_details.filter((d) => base(d.node_id) !== "collection");
  const reached = v.syntax_valid && v.static_checks_passed;
  const failed = details.some((d) => d.outcome === "failed" || d.outcome === "error");
  const ran = reached && details.length > 0 && (v.failure_category === "NONE" || failed);
  for (const d of details) if (!names.includes(base(d.node_id))) names.push(base(d.node_id));
  return [
    ...fixed(v.syntax_valid ? "closed" : "open", v.syntax_valid ? (v.static_checks_passed ? "closed" : "open") : "idle",
      reached ? (ran ? "closed" : "open") : "idle"),
    ...names.map((id) => {
      const mine = details.filter((d) => base(d.node_id) === id), bad = mine.filter((d) => d.outcome === "failed" || d.outcome === "error");
      const state = bad.length ? "open" : mine.some((d) => d.outcome === "passed") ? "closed" : "idle";
      return { id, name: id, state, message: bad.map((d) => d.message).join("\n\n") };
    })];
}

const short = (name, n) => (name.length <= n ? name : name.slice(0, Math.ceil(n / 2) - 1) + "…" + name.slice(-(Math.floor(n / 2) - 1)));
const wire = (i, d) => [g("path", { class: "w", "data-w": i, d }), g("path", { class: "pulse", "data-w": i, d })];

function layout(W, n) {
  if (W < 640) { // upright, for narrow screens
    const step = 58, y0 = 118, at = (i) => ({ x: 46, y: y0 + step * i });
    const end = y0 + step * n + 10;
    return { up: true, W, H: end + 46, at, lamp: { x: 46, y: end },
      path: (i) => `M46 ${i ? at(i - 1).y + 22 : 72}V${i < n ? at(i).y - 22 : end - 36}`,
      back: `M84 ${end}H${W - 14}V42H96`, box: () => [14, 12, 92, 60],
      hit: (i) => [8, at(i).y - 27, W - 40, 54], fuse: (i, k) => { const w = (W - 134) / k; return [116 + i * w, 26, w - 10, 32]; } };
  }
  const left = 150, right = W - 126, cols = Math.max(1, Math.min(n, Math.floor((right - left) / 138))), rows = Math.ceil(n / cols);
  const step = (right - left) / cols, y = (r) => 66 + r * 122;
  const at = (i) => ({ x: left + step * ((i % cols) + 0.5), y: y(Math.floor(i / cols)) });
  const lamp = { x: W - 62, y: y(rows - 1) }, bottom = y(rows - 1) + 112;
  return { W, H: bottom + 26, at, lamp, step,
    path(i) {
      const a = i ? at(i - 1) : { x: 96, y: y(0) }, x = i ? a.x + 24 : 118, b = i < n ? at(i) : { x: lamp.x + 24 - 37, y: lamp.y };
      return a.y === b.y ? `M${x} ${a.y}H${b.x - 24}` : `M${x} ${a.y}H${W - 126}V${a.y + 72}H132V${b.y}H${b.x - 24}`;
    },
    back: `M${lamp.x} ${lamp.y + 38}V${bottom}H69V${y(0) + 30}`, box: () => [20, y(0) - 30, 98, 60],
    hit: (i) => [at(i).x - step / 2 + 4, at(i).y - 52, step - 8, 112],
    fuse: (i, k) => { const w = Math.min(200, (W - 260) / k - 20), gap = (W - 200) / k; return [110 + gap * i + (gap - w) / 2, bottom - 18, w, 36]; } };
}

export function drawCircuit(holder, list, { model, selected, pick, state, fuses, lamp }) {
  const W = Math.max(280, Math.round(holder.clientWidth)), signature = [W, model, ...list.map((c) => c.name), fuses.length].join("|");
  let svg = holder.firstElementChild;
  if (!svg || holder.dataset.signature !== signature) {
    const L = layout(W, list.length), n = list.length, box = L.box(), max = L.up ? Math.floor((W - 170) / 7.6) : Math.floor(L.step / 7.7);
    const rect = ([x, y, width, height], c) => g("rect", { x, y, width, height, class: c });
    svg = g("svg", { viewBox: `0 0 ${W} ${L.H}`, width: W, height: L.H, role: "group", "aria-label": t("circuit"), class: L.up ? "up" : "" },
      list.map((_, i) => rect(L.hit(i), "hl")), list.map((_, i) => wire(i, L.path(i))), wire(n, L.path(n)), wire("back", L.back),
      g("g", { class: "source" }, rect(box, ""), g("text", { x: box[0] + box[2] / 2, y: box[1] + 27, class: "b" }, t("model")),
        g("text", { x: box[0] + box[2] / 2, y: box[1] + 45, class: "tiny" }, short(model.split(":")[0], 14), g("title", {}, model))),
      list.map((c, i) => {
        const { x, y } = L.at(i), label = short(c.name.replace(/^test_(?=\w)/, ""), max), u = L.up;
        return g("g", { class: "k", "data-k": c.id, role: "button", tabindex: 0,
          onclick: () => holder.pick(c.id), onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); holder.pick(c.id); } } },
        rect(L.hit(i), "hit"), g("title", {}, c.name),
        u ? [g("circle", { cx: x, cy: y - 20, r: 5 }), g("circle", { cx: x, cy: y + 20, r: 5 }), g("line", { class: "lever", x1: x, y1: y - 20, x2: x, y2: y + 20 })]
          : [g("circle", { cx: x - 24, cy: y, r: 5 }), g("circle", { cx: x + 24, cy: y, r: 5 }), g("line", { class: "lever", x1: x - 24, y1: y, x2: x + 24, y2: y })],
        g("text", { x: u ? 92 : x, y: u ? y - 2 : y + 30, class: c.fixed ? "b" : "m" }, label), g("text", { x: u ? 92 : x, y: u ? y + 17 : y + 49, class: "st" }));
      }),
      g("circle", { cx: L.lamp.x, cy: L.lamp.y, r: 37, class: "ring" }), g("circle", { cx: L.lamp.x, cy: L.lamp.y, r: 29, class: "lamp" }),
      g("text", { x: L.lamp.x, y: L.lamp.y + 5, class: "b lampt" }),
      fuses.map((_, i) => { const [x, y, w, ht] = L.fuse(i, fuses.length); return g("g", { class: "fuse", "data-w": w - 4 }, rect([x, y, w, ht], "case"), rect([x + 2, y + 2, 0, ht - 4], "load"), g("text", { x: x + w / 2, y: y + ht / 2 + 5, class: "b" })); }));
    holder.replaceChildren(svg); holder.dataset.signature = signature;
  }
  holder.pick = pick;
  const cut = list.findIndex((c) => c.state !== "closed"), live = cut < 0 ? list.length : cut, off = state === "wait";
  for (const w of svg.querySelectorAll("[data-w].w,[data-w].pulse"))
    w.classList.toggle("live", w.dataset.w === "back" ? cut < 0 && !off : !off && +w.dataset.w <= live);
  svg.querySelector(".source").classList.toggle("busy", state === "wait");
  svg.querySelectorAll(".hl").forEach((e, i) => e.classList.toggle("sel", list[i].id === selected));
  svg.querySelectorAll(".k").forEach((e, i) => {
    const c = list[i], word = t(c.state);
    e.setAttribute("class", `k ${c.state} ${!off && i < live ? "live" : ""}`);
    e.querySelector(".st").textContent = word;
    e.setAttribute("aria-label", `${c.name}, ${word}`); e.setAttribute("aria-pressed", c.id === selected);
  });
  svg.querySelector(".lamp").classList.toggle("on", lamp === "accepted");
  svg.querySelector(".lampt").textContent = lamp ? t(lamp) : ""; svg.querySelector(".lampt").classList.toggle("on", lamp === "accepted");
  svg.querySelectorAll(".fuse").forEach((e, i) => {
    const f = fuses[i]; e.classList.toggle("blown", !!f.blown);
    e.querySelector(".load").setAttribute("width", Math.max(0, +e.dataset.w * Math.min(1, f.used / f.max || 0)));
    e.querySelector("text").textContent = `${f.name} ${number(f.used, f.digits)} / ${number(f.max, f.digits)}${f.unit ?? ""}`;
  });
}

export function selector(count, current, pick) { // rotary switch, one position per attempt
  const step = count > 1 ? Math.min(50, 270 / (count - 1)) : 0, angle = (i) => (i - (count - 1) / 2) * step;
  const needle = g("g", { class: "needle" }, g("rect", { x: 74, y: 47, width: 12, height: 74, rx: 3 }));
  needle.style.transform = `rotate(${angle(current)}deg)`;
  const move = (i) => pick(Math.max(0, Math.min(count - 1, i)));
  return g("svg", { viewBox: "0 0 160 156", class: "knob", role: "radiogroup", "aria-label": t("attempt"),
    onkeydown: (e) => { const d = { ArrowRight: 1, ArrowUp: 1, ArrowLeft: -1, ArrowDown: -1 }[e.key]; if (d) { e.preventDefault(); move(current + d); } } },
  g("circle", { cx: 80, cy: 84, r: 42 }), needle,
  Array.from({ length: count }, (_, i) => {
    const a = (angle(i) * Math.PI) / 180, x = 80 + 64 * Math.sin(a), y = 84 - 64 * Math.cos(a);
    return g("g", { class: "pos", role: "radio", "aria-checked": i === current, "aria-label": `${t("attempt")} ${i + 1}`, tabindex: i === current ? 0 : -1, onclick: () => pick(i) },
      g("circle", { cx: x, cy: y, r: 14 }), g("text", { x, y: y + 5 }, i + 1));
  }));
}
