// Inbox and Calls: a list of calls on the left and the selected call on the right.

import { api } from "./api.js";
import { renderDetail } from "./detail.js";
import { append, avatar, clear, h, kbd, maskDisplay, shortWhen, windowText } from "./dom.js";
import { icon } from "./icons.js";
import { t } from "./i18n.js";

const TABS = {
  inbox: ["open", "handled", "all"],
  calls: ["all", "booked", "needs_staff", "ignored", "failed"],
};

const narrow = () => window.matchMedia("(max-width: 860px)").matches;

function tabText(mode, key) {
  return mode === "inbox" ? t(`ui.tab.inbox.${key}`) : key === "all" ? t("ui.tab.calls.all") : t(`ui.state.${key}`);
}

async function loadRows(mode, tab, reveal) {
  if (mode === "inbox" && tab === "open") {
    const { items } = await api("/api/inbox");
    return items;
  }
  const query = new URLSearchParams();
  if (mode === "calls" && tab !== "all") query.set("state", tab);
  if (mode === "inbox" && tab === "handled") query.set("state", "needs_staff");
  if (reveal) query.set("reveal", "true");
  const { calls } = await api(`/api/calls?${query}`);
  return mode === "inbox" && tab === "handled" ? calls.filter((c) => c.resolution) : calls;
}

// The reason, short enough for one line of the list. `info` is one entry of call.reason_info.
export function shortReason(info) {
  if (!info) return t("ui.row.needs_staff");
  const p = info.params;
  switch (info.kind) {
    case "no_type": return t("ui.short.no_type");
    case "for_staff": return t("ui.short.for_staff", { type: p.type });
    case "follow_up": return t("ui.short.follow_up", { type: p.type });
    case "rejected": {
      const key = `ui.short_why.${info.kinds.why}`;
      const text = t(key);
      return t("ui.short.rejected", { field: p.field, why: text === key ? p.why : text });
    }
    case "confirm.none": case "confirm.quote_missing": case "confirm.turns": case "confirm.hedge":
      return t("ui.short.not_confirmed");
    default: return info.text;
  }
}

function summary(call) {
  const first = call.reason_info?.[0];
  if (call.state === "needs_staff" && !call.resolution && call.escalation) {
    const taken = call.escalation.taken_by;
    return h("span", { class: `dot escalated${taken ? " taken" : ""}` },
      taken ? t("ui.row.on_call_taken", { name: taken }) : t("ui.row.on_call"));
  }
  if (call.state === "needs_staff" && !call.resolution) {
    return h("span", { class: "dot needs_staff" }, shortReason(first));
  }
  if (call.state === "needs_staff") {
    return h("span", { class: "dot handled" }, `${t(`ui.resolution.${call.resolution}`)}: ${shortReason(first)}`);
  }
  if (call.state === "booked") {
    return h("span", { class: "dot booked" }, call.appointment
      ? t("ui.row.booked_for", { when: windowText(call.appointment) }) : t("ui.state.booked"));
  }
  if (call.state === "ignored") return h("span", { class: "dot ignored" }, call.reasons[0] || t("ui.state.ignored"));
  if (call.state === "failed") return h("span", { class: "dot failed" }, call.reasons[0] || t("ui.row.processing_failed"));
  return h("span", { class: "dot processing" }, t("ui.row.processing"));
}

export async function renderSplit(content, context, mode, selectedId) {
  const params = new URLSearchParams(location.search);
  const tabs = TABS[mode];
  let tab = tabs.includes(params.get("tab")) ? params.get("tab") : tabs[0];
  let reveal = false;
  const today = context.overview.days.at(-1).date;

  const rowsEl = h("div", { class: "rows", role: "list" });
  const tabsEl = h("div", {
    class: "tabs", role: "tablist", "aria-label": mode === "inbox" ? t("ui.split.inbox_views") : t("ui.split.filter_calls"),
  });
  const detail = h("section", { class: "detail", "aria-label": t("ui.split.call") });
  const split = h("div", { class: `split${selectedId ? " has-detail" : ""}` });
  let rows = [];

  const showNumbers = mode === "calls"
    ? h("button", { type: "button", class: "button small", title: t("ui.split.numbers_audited") },
      icon("eye"), h("span", { class: "label" }, t("ui.split.show_numbers")))
    : null;

  function href(id) {
    const query = tab !== tabs[0] ? `?tab=${tab}` : "";
    return `/${mode}/${encodeURIComponent(id)}${query}`;
  }

  function drawTabs() {
    clear(tabsEl);
    for (const key of tabs) {
      const count = mode === "inbox" && key === "open" ? context.overview.open_alerts : null;
      const button = h("button", { type: "button", class: "tab", role: "tab", "aria-selected": String(key === tab) },
        tabText(mode, key), count ? h("span", { class: "n" }, String(count)) : null);
      button.addEventListener("click", async () => {
        tab = key;
        history.replaceState({}, "", `/${mode}${tab !== tabs[0] ? `?tab=${tab}` : ""}`);
        await drawList();
        if (!narrow() && rows.length) select(rows[0].id, { replace: true });
        else if (!rows.length) showEmpty();
      });
      tabsEl.append(button);
    }
  }

  async function drawList() {
    rows = await loadRows(mode, tab, reveal);
    drawTabs();
    clear(rowsEl);
    if (!rows.length) {
      rowsEl.append(h("p", { class: "empty-list" }, mode === "inbox" && tab === "open"
        ? t("ui.split.nothing_waiting") : t("ui.split.no_calls_here")));
      return;
    }
    for (const call of rows) {
      const name = call.name || (reveal && call.caller_display) || maskDisplay(call.caller);
      const row = h("a", {
        href: href(call.id),
        "data-link": true,
        class: `row${(mode === "inbox" && tab !== "open" && call.state !== "needs_staff") || call.resolution ? " done" : ""}`,
        "data-id": call.id,
        role: "listitem",
        "aria-current": call.id === selectedId ? "true" : false,
      },
      avatar(call.name, call.caller || call.id),
      h("b", {}, name),
      h("time", {}, shortWhen(call.started_at, today)),
      h("p", {}, summary(call)));
      rowsEl.append(row);
    }
  }

  function markSelected(id) {
    for (const row of rowsEl.querySelectorAll(".row")) {
      row.setAttribute("aria-current", row.dataset.id === id ? "true" : "false");
    }
  }

  function showEmpty() {
    clear(detail);
    detail.append(h("div", { class: "detail-body" }, h("p", { class: "muted" },
      mode === "inbox" ? t("ui.split.inbox_empty") : t("ui.split.calls_empty"))));
  }

  async function select(id, { replace = false } = {}) {
    selectedId = id;
    const path = href(id);
    if (replace) history.replaceState({}, "", path);
    else history.pushState({}, "", path);
    split.classList.add("has-detail");
    markSelected(id);
    await renderDetail(detail, context, id, {
      mode,
      back: () => {
        split.classList.remove("has-detail");
        history.pushState({}, "", `/${mode}${tab !== tabs[0] ? `?tab=${tab}` : ""}`);
      },
      changed: async () => {
        await context.refresh();
      },
    });
  }

  rowsEl.addEventListener("click", (event) => {
    const row = event.target.closest(".row");
    if (!row || event.metaKey || event.ctrlKey) return;
    event.preventDefault();
    event.stopPropagation();
    select(row.dataset.id);
  });

  if (showNumbers) {
    showNumbers.addEventListener("click", async () => {
      reveal = !reveal;
      clear(showNumbers);
      append(showNumbers, icon("eye"), h("span", { class: "label" }, reveal ? t("ui.split.hide_numbers") : t("ui.split.show_numbers")));
      await drawList();
      markSelected(selectedId);
    });
  }

  // J and K move through the list, Enter opens the row that has focus.
  function onKey(event) {
    if (event.target.closest("input, select, textarea, [contenteditable]") || event.metaKey || event.ctrlKey || event.altKey) return;
    const key = event.key.toLowerCase();
    if (key !== "j" && key !== "k") return;
    const all = [...rowsEl.querySelectorAll(".row")];
    if (!all.length) return;
    const current = all.indexOf(document.activeElement.closest?.(".row"));
    const start = current >= 0 ? current : all.findIndex((r) => r.getAttribute("aria-current") === "true");
    const next = Math.min(all.length - 1, Math.max(0, (start < 0 ? -1 : start) + (key === "j" ? 1 : -1)));
    all[next].focus();
    event.preventDefault();
  }
  document.addEventListener("keydown", onKey);
  context.setCleanup(() => document.removeEventListener("keydown", onKey));

  const list = h("section", { class: "list", "aria-label": mode === "inbox" ? t("ui.nav.inbox") : t("ui.nav.calls") },
    h("div", { class: "list-head" },
      h("h1", {}, mode === "inbox" ? t("ui.nav.inbox") : t("ui.nav.calls")),
      showNumbers,
      h("span", { class: "keys", title: t("ui.split.keys_help") },
        kbd("J"), kbd("K"), kbd("Enter"))),
    tabsEl,
    rowsEl);
  append(split, list, detail);
  content.append(split);

  await drawList();
  if (selectedId) await select(selectedId, { replace: true });
  else if (!narrow() && rows.length) await select(rows[0].id, { replace: true });
  else showEmpty();
}
