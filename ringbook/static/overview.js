import { append, h, parts } from "./dom.js";

const OUTCOMES = [["booked", "booked"], ["needs_staff", "needed staff"], ["ignored", "ignored"], ["failed", "failed"]];

function figures(counts) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return h("div", { class: "figures" },
    h("div", { class: "figure" }, h("b", {}, String(total)), h("span", {}, total === 1 ? "call" : "calls")),
    OUTCOMES.map(([state, text]) => h("div", { class: "figure" }, h("b", {}, String(counts[state] || 0)), h("span", {}, text))));
}

export async function renderOverview(content, context) {
  const overview = context.overview;
  const most = Math.max(1, ...overview.days.map((d) => OUTCOMES.reduce((sum, [s]) => sum + (d[s] || 0), 0)));
  const bars = h("div", { class: "bars", role: "img", "aria-label": "Calls per day for the last seven days, by outcome" },
    overview.days.map((d) => {
      const total = OUTCOMES.reduce((sum, [s]) => sum + (d[s] || 0), 0);
      const bar = h("div", { class: "bar" });
      for (const [state] of OUTCOMES) {
        if (!d[state]) continue;
        const piece = h("i", { class: state, title: `${d[state]} ${state.replace("_", " ")}` });
        piece.style.height = `${(d[state] / most) * 86}%`;
        bar.append(piece);
      }
      if (total) bar.append(h("b", {}, String(total)));
      return bar;
    }));
  const labels = h("div", { class: "bar-labels" }, overview.days.map((d) => {
    const p = parts(d.date);
    return h("span", {}, `${p.weekday} ${p.d}`);
  }));
  append(content, h("div", { class: "page" }, h("div", { class: "page-inner" },
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, "Overview"),
      h("p", {}, `${overview.business_name}, ${overview.business_kind}. Calls by the day they came in.`))),
    h("div", { class: "cols" },
      h("div", { class: "card" }, h("div", { class: "card-head" }, "Today"), figures(overview.today)),
      h("div", { class: "card" }, h("div", { class: "card-head" }, "Last 7 days"), figures(overview.last_7_days))),
    h("div", { class: "card" },
      h("div", { class: "card-head" }, "Calls per day", h("span", { class: "aside" }, `${overview.open_alerts} waiting in the inbox`)),
      bars, labels,
      h("div", { class: "legend" }, h("span", { class: "booked" }, "Booked"), h("span", { class: "needs_staff" }, "Needed staff"),
        h("span", { class: "ignored" }, "Ignored"), h("span", { class: "failed" }, "Failed"))))));
}
