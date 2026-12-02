import { append, h, weekdayDay } from "./dom.js";
import { plural, t } from "./i18n.js";

const OUTCOMES = ["booked", "needs_staff", "ignored", "failed"];

function figures(counts) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0);
  return h("div", { class: "figures" },
    h("div", { class: "figure" }, h("b", {}, String(total)), h("span", {}, plural("ui.overview.calls", total))),
    OUTCOMES.map((state) => h("div", { class: "figure" }, h("b", {}, String(counts[state] || 0)),
      h("span", {}, t(`ui.overview.outcome.${state}`)))));
}

export async function renderOverview(content, context) {
  const overview = context.overview;
  const most = Math.max(1, ...overview.days.map((d) => OUTCOMES.reduce((sum, s) => sum + (d[s] || 0), 0)));
  const bars = h("div", { class: "bars", role: "img", "aria-label": t("ui.overview.bars_label") },
    overview.days.map((d) => {
      const total = OUTCOMES.reduce((sum, s) => sum + (d[s] || 0), 0);
      const bar = h("div", { class: "bar" });
      for (const state of OUTCOMES) {
        if (!d[state]) continue;
        const piece = h("i", { class: state, title: `${d[state]} ${t(`ui.overview.outcome.${state}`)}` });
        piece.style.height = `${(d[state] / most) * 86}%`;
        bar.append(piece);
      }
      if (total) bar.append(h("b", {}, String(total)));
      return bar;
    }));
  const labels = h("div", { class: "bar-labels" }, overview.days.map((d) => h("span", {}, weekdayDay(d.date))));
  append(content, h("div", { class: "page" }, h("div", { class: "page-inner" },
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, t("ui.overview.title")),
      h("p", {}, t("ui.overview.intro", { name: overview.business_name, kind: overview.business_kind })))),
    h("div", { class: "cols" },
      h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.overview.today")), figures(overview.today)),
      h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.overview.week")), figures(overview.last_7_days))),
    h("div", { class: "card" },
      h("div", { class: "card-head" }, t("ui.overview.per_day"),
        h("span", { class: "aside" }, t("ui.overview.waiting", { n: overview.open_alerts }))),
      bars, labels,
      h("div", { class: "legend" }, OUTCOMES.map((state) => h("span", { class: state }, t(`ui.overview.legend.${state}`))))))));
}
