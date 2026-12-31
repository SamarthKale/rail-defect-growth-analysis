"use strict";
const $ = s => document.querySelector(s), NS = "http://www.w3.org/2000/svg";
let rep = null, sel = null, bench = null;

/* text always goes in as text, so nothing in a loaded file can run as code */
function el(tag, attrs = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) k === "on" ? Object.entries(v).forEach(([n, f]) => e.addEventListener(n, f)) : v != null && e.setAttribute(k, v);
  e.append(...kids.filter(k => k != null)); return e;
}
function sv(tag, attrs = {}, text) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text != null) e.textContent = text; return e;
}
const chart = (w, h, label) => sv("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": label });
const pc = v => Math.round(v * 100) + "%", day = d => new Date(d + "T00:00").toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

async function api(path, body) {
  const r = await fetch(path, body ? { method: "POST", headers: { "X-Local-App": "1", "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const d = await r.json().catch(() => ({ error: "The software has stopped. Start it again and reload this page." }));
  if (!r.ok) throw Error(d.error); return d;
}
function say(text, bad) { const n = $("#notice"); n.textContent = text; n.className = bad ? "bad" : ""; }
function base() {
  say(rep.kind === "demo" ? "Simulated track with made-up flaws, for testing the program. Not a real railway line." : "Your recordings. Priority is not calibrated on real rail yet, and the usual USFD rules always apply first.");
}
const guard = f => async (...a) => { try { await f(...a); } catch (e) { say(e.message === "Failed to fetch" ? "The software has stopped. Start it again and reload this page." : e.message, true); } };

/* ---- recorded defects: always every one, exactly as recorded ---- */
async function drawDefects() {
  const d = await api("/api/defects"), now = d.rows.filter(r => r.state === "now").length, W = { now: "Defect level now", lower: "Was a defect, lower now", gone: "Was a defect, not recorded now" };
  $("#level").value = d.level;
  $("#dh").textContent = `${now} defects on the newest run, all shown`;
  $("#dl").textContent = `The testers recorded ${d.echoes.toLocaleString("en-IN")} echoes over ${d.dates.length} runs. ${d.high} reached ${d.level}% of screen height, and every one is in this table, as recorded. The normal USFD rules apply to them today.` + (d.rows.length > now ? ` ${d.rows.length - now} more were at that level on an earlier run but not now, so check whether they were repaired or missed.` : "");
  $("#dtable").replaceChildren(el("table", {}, el("thead", {}, el("tr", {}, ...["Place", "Rail", "Probe", "Depth", ...d.dates.map(day), "State"].map(t => el("th", {}, t)))),
    el("tbody", {}, ...d.rows.map(r => el("tr", { class: r.state }, el("td", {}, el("b", {}, "km " + r.km)), el("td", {}, r.rail), el("td", {}, r.probe), el("td", {}, r.depth + " mm"), ...r.echo.map(e => el("td", { class: e != null && e >= d.level ? "hot" : null }, e == null ? "–" : e + "%")), el("td", { class: "state" }, W[r.state]))))));
}

/* ---- spots ---- */
async function refresh(keep) {
  rep = await api("/api/report?length=" + $("#length").value); base();
  $("#csv").href = "/api/list.csv?length=" + $("#length").value;
  const n = rep.spots.filter(s => s.status === "Growing").length;
  $("#headline").textContent = `${rep.spots.length} spots to re-check, ${n} with a growing echo`;
  $("#sub").textContent = `${rep.km} km, ${rep.runs.length} runs, ${rep.followed.toLocaleString("en-IN")} echoes followed. ${rep.at_action} more are already at the ${rep.action_pct}% defect level and are on the Recorded defects screen.` + (rep.hidden ? ` ${rep.hidden} marked harmless and left out.` : "");
  drawTrack(); drawList(); drawLineup(); await drawDefects();
  const shown = visible(), pick = keep && shown.find(s => s.id === sel) || shown[0];
  if (keep && sel != null && !shown.find(s => s.id === sel)) { sel = null; }
  pick ? await open(pick.id) : $("#detail").replaceChildren(el("p", {}, "No spots match. Change “Show” to see others."));
}
const visible = () => rep.spots.filter(s => !$("#show").value || s.status === $("#show").value);

function drawTrack() {
  const t = $("#track"), at = m => (m - rep.start) / (rep.end - rep.start) * 100; t.replaceChildren(el("div", { class: "r" }));
  for (const s of visible()) t.append(el("button", { class: s.priority + (s.id === sel ? " sel" : ""), style: `left:${at(s.m)}%`, title: `km ${s.km}, ${s.priority.toLowerCase()} priority`, "aria-label": `Spot at km ${s.km}`, on: { click: guard(() => open(s.id)) } }));
  for (let i = 0; i <= 5; i++) { const m = rep.start + (rep.end - rep.start) * i / 5; t.append(el("span", { style: `left:${i * 20}%` }, "km " + (m / 1000).toFixed(0))); }
}
function bars(s) {
  const b = el("span", { class: "bars " + s.status, role: "img", "aria-label": "Echo on each run: " + s.echo.map((e, i) => !s.covered[i] ? "not tested" : e == null ? "nothing recorded" : e + "%").join(", ") });
  s.echo.forEach((e, i) => b.append(el("i", { class: !s.covered[i] ? "gap" : e == null ? "none" : null, style: `--h:${Math.max(5, e || 0)}` }))); return b;
}
function drawList() {
  const rows = visible().map(s => el("tr", { class: s.id === sel ? "sel" : null, "data-id": s.id, on: { click: guard(() => open(s.id)) } },
    el("td", {}, String(s.rank)), el("td", {}, el("button", { class: "km" }, el("b", {}, "km " + s.km)), el("br"), el("small", {}, s.rail + " rail")),
    el("td", {}, s.probe, el("br"), el("small", {}, s.depth + " mm deep")), el("td", {}, bars(s)),
    el("td", { class: s.status + " st" }, s.status), el("td", { class: "pr " + s.priority }, s.priority, s.mark ? el("span", { class: "mk" }, s.mark.mark) : null),
    el("td", { class: "p" }), el("td", { class: "p" }), el("td", { class: "p" })));
  $("#list tbody").replaceChildren(...(rows.length ? rows : [el("tr", {}, el("td", { colspan: 6, class: "empty" }, "No spots match."))]));
}
async function open(id) {
  const d = await api("/api/spot?id=" + id); sel = id;
  document.querySelectorAll("#list tbody tr").forEach(r => r.classList.toggle("sel", +r.dataset.id === id)); drawTrack();
  const mark = m => guard(async () => { await api("/api/mark", { id, mark: d.mark && d.mark.mark === m ? "" : m }); await refresh(true); });
  $("#detail").replaceChildren(
    el("h3", {}, `km ${d.km}, ${d.rail.toLowerCase()} rail`), el("p", { class: "why" }, d.why + (d.left ? ` At this pace it could reach the ${rep.action_pct}% defect level ${d.left[0] < 1 ? "within the next " + d.left[1] : "after " + d.left[0] + " to " + d.left[1] + " more"} GMT.` : "")),
    el("h4", {}, "Echo height against traffic carried"), growth(d), el("h4", {}, "The same 12 metres of rail on every run"), strips(d),
    el("h4", {}, "Result of the hand check"), el("div", { class: "marks" }, ...["Flaw", "Harmless", "Could not check"].map(m => el("button", { class: d.mark && d.mark.mark === m ? "on" : null, "aria-pressed": String(!!(d.mark && d.mark.mark === m)), on: { click: mark(m) } }, m))),
    el("p", { class: "fine" }, "Harmless spots leave the list and return only if the echo gets clearly stronger."));
}
function growth(d) {
  const W = 516, H = 220, L = 44, B = 30, g0 = d.gmt[0], g1 = d.gmt.at(-1) + 2 * rep.gap, X = g => L + (g - g0) / (g1 - g0) * (W - L - 12), Y = p => 12 + (100 - p) / 100 * (H - B - 12), s = chart(W, H, "Echo height on each run");
  for (const p of [0, 50, 100]) { s.append(sv("line", { x1: L, x2: W - 12, y1: Y(p), y2: Y(p), stroke: "#D5DADE" }), sv("text", { x: L - 8, y: Y(p) + 5, "text-anchor": "end", "font-size": 13 }, p + "%")); }
  s.append(sv("line", { x1: L, x2: W - 12, y1: Y(rep.action_pct), y2: Y(rep.action_pct), stroke: "#000", "stroke-width": 2, "stroke-dasharray": "2 6", "stroke-linecap": "round" }), sv("text", { x: L + 6, y: Y(rep.action_pct) - 7, "font-size": 13, "font-weight": 600 }, "Defect level"));
  if (d.fit) s.append(sv("path", { d: "M" + d.fit.filter(([, p], i) => !i || d.fit[i - 1][1] < 100).map(([g, p]) => `${X(g).toFixed(1)} ${Y(p).toFixed(1)}`).join("L"), fill: "none", stroke: "#C5101B", "stroke-width": 4, "stroke-dasharray": "1 9", "stroke-linecap": "round" }));
  s.append(sv("rect", { x: X(d.next_gmt) - 1, y: 12, width: 2, height: H - B - 12, fill: "#AEB6BD" }), sv("text", { x: X(d.next_gmt) - 6, y: H - B - 8, "text-anchor": "end", "font-size": 13 }, "Next run"));
  d.gmt.forEach((g, i) => {
    s.append(sv("text", { x: X(g), y: H - 8, "text-anchor": i ? "middle" : "start", "font-size": 13 }, g + (i ? "" : " GMT")));
    if (d.echo[i] != null) s.append(sv("circle", { cx: X(g), cy: Y(d.echo[i]), r: 8, fill: d.status === "Growing" ? "#C5101B" : "#6C757D", stroke: "#fff", "stroke-width": 2 }), sv("text", { x: X(g), y: Y(d.echo[i]) - 14, "text-anchor": "middle", "font-size": 15, "font-weight": 700, stroke: "#fff", "stroke-width": 5, "paint-order": "stroke" }, d.echo[i] + "%"));
    else s.append(sv("circle", { cx: X(g) + (i ? 0 : 7), cy: Y(0) - 8, r: 6, fill: "#fff", stroke: "#6C757D", "stroke-width": 2, "stroke-dasharray": d.covered[i] ? "none" : "2 3" }));
  });
  const none = d.echo.some((e, i) => e == null && d.covered[i]), gap = d.covered.includes(false);
  if (none || gap) s.append(sv("text", { x: L + 6, y: 28, "font-size": 13 }, [none && "Open circle: too weak to record", gap && "dotted: not tested"].filter(Boolean).join(", ")));
  return s;
}
function strips(d) {
  const h = 50, W = 516, L = 92, H = d.strips.length * (h + 6) + 20, X = x => L + (x + 6) / 12 * (W - L - 4), s = chart(W, H, "Echoes recorded near this spot on each run");
  d.strips.forEach((r, i) => {
    const y = i * (h + 6), Y = z => y + 6 + Math.min(z, 48) / 48 * (h - 12);
    s.append(sv("rect", { x: L, y, width: W - L - 4, height: h, fill: r.covered ? "#E4E8EB" : "#fff", stroke: r.covered ? "none" : "#AEB6BD", "stroke-dasharray": "3 4" }), sv("rect", { x: L, y, width: W - L - 4, height: 4, fill: "#AEB6BD" }),
      sv("text", { x: 0, y: y + h / 2 + 5, "font-size": 13, "font-weight": 550 }, day(r.date)));
    r.welds.filter(w => Math.abs(w) < 5.8).forEach(w => s.append(sv("rect", { x: X(w) - 3, y, width: 6, height: h, fill: "#AEB6BD" })));
    if (!r.covered) s.append(sv("text", { x: L + 12, y: y + h / 2 + 5, "font-size": 13 }, "Not tested"));
    r.echoes.forEach(e => s.append(sv("ellipse", { cx: X(e.dx), cy: Y(e.depth), rx: 4 + e.pct / 9, ry: 3 + e.pct / 16, fill: e.this ? "#C5101B" : "#6C757D", opacity: e.this ? 1 : .7 })));
  });
  [-6, 0, 6].forEach(x => s.append(sv("text", { x: X(x), y: H - 4, "font-size": 13, "text-anchor": x < 0 ? "start" : x ? "end" : "middle" }, x ? (x > 0 ? "+6 m" : "−6 m") : "km " + d.km))); return s;
}

/* ---- line-up ---- */
function drawLineup() {
  const l = rep.lineup, W = 1080, H = 300, n = l.before.length, mx = Math.max(...l.before, ...l.after), s = chart(W, H, "Distance between the same welds on different runs"), X = i => 50 + i * (W - 60) / n, bw = (W - 60) / n;
  $("#lh").textContent = l.p95_after == null ? "Too few welds to check the line-up" : `Runs line up to within ${l.p95_after} m for 95% of welds. Before, it was ${l.p95_before} m.`;
  l.before.forEach((v, i) => { const a = v / mx * 220, b = l.after[i] / mx * 220; s.append(sv("rect", { x: X(i) + 2, y: 250 - a, width: bw / 2 - 2, height: a, fill: "#AEB6BD" }), sv("rect", { x: X(i) + bw / 2, y: 250 - b, width: bw / 2 - 2, height: b, fill: "#000" })); });
  s.append(sv("rect", { x: 50, y: 250, width: W - 60, height: 3, fill: "#000" }));
  for (let m = 0; m <= 6; m++) s.append(sv("text", { x: 50 + m / 6 * (W - 60), y: 274, "font-size": 15, "text-anchor": m === 6 ? "end" : m ? "middle" : "start" }, m === 6 ? "6 m or more" : m + " m"));
  s.append(sv("rect", { x: 620, y: 20, width: 18, height: 18, fill: "#AEB6BD" }), sv("text", { x: 646, y: 35, "font-size": 17 }, "Before lining up"), sv("rect", { x: 620, y: 48, width: 18, height: 18, fill: "#000" }), sv("text", { x: 646, y: 63, "font-size": 17 }, "After lining up"), sv("text", { x: 50, y: 296, "font-size": 15 }, "Distance between the same weld on two runs"));
  $("#lchart").replaceChildren(s);
  $("#lruns").replaceChildren(el("table", {}, el("thead", {}, el("tr", {}, ...["Run date", "Traffic so far", "Echoes", "Welds", "Reads higher or lower"].map(t => el("th", {}, t)))), el("tbody", {}, ...rep.runs.map((r, i) => el("tr", {}, el("td", {}, day(r.date)), el("td", {}, r.gmt + " GMT"), el("td", {}, r.echoes.toLocaleString("en-IN")), el("td", {}, String(r.welds)), el("td", {}, i === rep.runs.length - 1 ? "Newest run, used as the reference" : `${r.gain > 0 ? "+" : ""}${r.gain} dB, corrected`))))));
}

/* ---- accuracy ---- */
async function accuracy() {
  if (!bench) {
    bench = await api("benchmark.json");
    $("#cond").replaceChildren(...bench.conditions.map((c, i) => el("option", { value: i }, c.name)));
    $("#alen").replaceChildren(...bench.lengths.map((n, i) => el("option", { value: i }, n + " spots per 200 km"))); $("#alen").value = 1;
    $("#al").textContent = `Tested on ${bench.worlds} different simulated sections of ${bench.km} km for each condition, where the true flaws are known. “Worsening” means a flaw that will reach the action level before the next run. These are not field results.`;
  }
  const c = bench.conditions[$("#cond").value], k = +$("#alen").value, N = Object.keys(c.caught), W = 1080, s = chart(W, 236, "Share of worsening flaws caught by each kind of list");
  const v = c.caught["Comparing all runs"][k], o = Math.max(c.caught[N[0]][k], c.caught[N[1]][k]);
  $("#ah").textContent = `Comparing all runs caught ${pc(v)} of worsening flaws. The better simple list caught ${pc(o)}.`;
  N.forEach((n, i) => { const y = 12 + i * 72, w = c.caught[n][k] * (W - 420); s.append(sv("text", { x: 0, y: y + 34, "font-size": 20, "font-weight": i === 2 ? 750 : 500 }, n), sv("rect", { x: 250, y, width: W - 420, height: 50, fill: "#F3F5F6" }), sv("rect", { x: 250, y, width: Math.max(w, 2), height: 50, fill: i === 2 ? "#C5101B" : "#6C757D" }), sv("text", { x: 262 + w, y: y + 35, "font-size": 26, "font-weight": 750 }, pc(c.caught[n][k]))); });
  $("#achart").replaceChildren(s, el("p", { class: "lead" }, `About 1 in ${Math.max(1, Math.round(1 / Math.max(c.real_in_list[k], .001)))} spots on this list was a worsening flaw. ${pc(1 - v)} of worsening flaws were still missed, so the list only adds checks and never replaces one.`));
  $("#atable").replaceChildren(el("table", {}, el("thead", {}, el("tr", {}, ...["Condition", ...N, "Runs line up within"].map(t => el("th", {}, t)))), el("tbody", {}, ...bench.conditions.map(q => el("tr", {}, el("td", {}, q.name), ...N.map((n, i) => el("td", { class: i === 2 ? "best" : null }, pc(q.caught[n][k]))), el("td", {}, q.lined_up_p95_m.toFixed(2) + " m"))))));
}

/* ---- moving between screens ---- */
const route = guard(async () => {
  const id = ["defects", "spots", "lineup", "accuracy", "recordings"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "defects";
  document.querySelectorAll("section").forEach(s => s.classList.toggle("on", s.id === "s-" + id));
  document.querySelectorAll("nav a").forEach(a => a.hash === "#" + id ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  if (id === "accuracy") await accuracy(); window.scrollTo(0, 0);
});
addEventListener("hashchange", route);
$("#length").onchange = guard(() => refresh(true));
$("#show").onchange = guard(async () => { drawTrack(); drawList(); const f = visible()[0]; f ? await open(f.id) : $("#detail").replaceChildren(el("p", {}, "No spots match. Change “Show” to see others.")); });
$("#cond").onchange = $("#alen").onchange = guard(accuracy);
document.querySelectorAll(".printer").forEach(b => b.onclick = () => print());
$("#track").onclick = guard(async e => { const b = $("#track").getBoundingClientRect(), m = rep.start + (e.clientX - b.left) / b.width * (rep.end - rep.start), s = visible().reduce((a, c) => !a || Math.abs(c.m - m) < Math.abs(a.m - m) ? c : a, null); if (s) await open(s.id); });
$("#level").onchange = guard(async e => { try { await api("/api/level", { percent: +e.target.value }); } finally { e.target.value = rep.action_pct; } await refresh(true); });
$("#demo").onclick = guard(async () => { await api("/api/demo", {}); sel = null; await refresh(); location.hash = "defects"; });
$("#files").onchange = guard(async e => {
  const f = [...e.target.files]; e.target.value = ""; if (!f.length) return; say(`Reading ${f.length} file${f.length > 1 ? "s" : ""}…`);
  await api("/api/load", { files: await Promise.all(f.map(async x => ({ name: x.name, text: await x.text() }))) }); sel = null; await refresh(); location.hash = "spots";
});
guard(async () => { await refresh(); await route(); })();
