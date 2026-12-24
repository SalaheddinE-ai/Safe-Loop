// The light table: each attempt is a sheet printed in its own ink. Kept code prints black, changes keep their colour.
import { contacts } from "./circuit.js";
import { h, lines, t } from "./text.js";

const codeOf = (a) => (a.code ?? "").trimEnd().split("\n");
let spread = 0;

function align(sheets) { // one row per distinct line, one cell per sheet
  let rows = codeOf(sheets[0]).map((l) => [l]);
  for (let k = 1; k < sheets.length; k++) {
    const mine = codeOf(sheets[k]), at = rows.flatMap((r, i) => (r[k - 1] == null ? [] : [i])), out = [];
    let p = 0;
    for (const [i, j] of lines(at.map((x) => rows[x][k - 1]), mine)) {
      if (i !== null) { while (p <= at[i]) out.push(rows[p++]); if (j !== null) out.at(-1)[k] = mine[j]; }
      else { const r = []; r[k] = mine[j]; out.push(r); }
    }
    rows = out.concat(rows.slice(p));
  }
  return rows;
}

export function compareView(attempts, tests, chosen, choose) {
  const sheets = chosen.map((i) => attempts[i]), rows = align(sheets);
  const same = rows.every((r) => sheets.every((_, k) => r[k] != null));
  const glass = h("div", { class: "glass", tabindex: 0, role: "group", "aria-label": t("compare") },
    sheets.map((_, k) => h("div", { class: `sheet i${k + 1}` }, rows.map((r) => h("div", {}, r[k] ?? "")))));
  const range = h("input", { type: "range", min: 0, max: 100, value: spread, id: "spread", disabled: sheets.length < 2, oninput: (e) => { spread = +e.target.value; place(); } });
  function place() {
    const all = [...glass.children], w = Math.max(...all.map((e) => e.offsetWidth));
    all.forEach((e, k) => { e.style.left = `${(k * w * spread) / 100}px`; });
  }
  let drag = null;
  glass.addEventListener("pointerdown", (e) => { if (e.pointerType === "mouse" && e.target !== glass) { drag = [e.clientX, spread]; glass.setPointerCapture(e.pointerId); } });
  glass.addEventListener("pointermove", (e) => { if (drag) { spread = Math.max(0, Math.min(100, drag[1] + (e.clientX - drag[0]) / 5)); range.value = spread; place(); } });
  for (const x of ["pointerup", "pointercancel"]) glass.addEventListener(x, () => { drag = null; });
  const marks = sheets.map((a) => contacts(tests, a));
  const view = h("section", { class: "table" },
    h("div", { class: "side" },
      h("p", { class: "verdict" }, t(sheets.length < 2 ? "oneSheet" : same ? "allBlack" : "colours")),
      h("fieldset", { class: "inks" }, h("legend", {}, t("sheets")), attempts.map((_, i) => {
        const k = chosen.indexOf(i);
        return h("button", { class: k < 0 ? "" : `i${k + 1}`, "aria-pressed": k >= 0, onclick: () => {
          const next = k < 0 ? [...chosen, i].slice(-3) : chosen.filter((x) => x !== i);
          if (next.length) choose(next.sort((a, b) => a - b));
        } }, `${t("attempt")} ${i + 1}`);
      })),
      h("label", { for: "spread" }, t("spread")), range,
      h("h2", {}, t("perAttempt")),
      h("ul", { class: "holes" }, marks[0].map((c, i) => h("li", {}, h("span", {}, c.name), marks.map((m, k) => {
        const state = m.find((x) => x.id === c.id)?.state ?? "idle";
        return h("i", { class: `i${k + 1} ${state}`, role: "img", "aria-label": `${t("attempt")} ${chosen[k] + 1}: ${t(state)}`, title: `${t("attempt")} ${chosen[k] + 1}: ${t(state)}` }, { closed: "✓", open: "×", idle: "–" }[state]);
      }))))),
    glass);
  requestAnimationFrame(place);
  return view;
}
