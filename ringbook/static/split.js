// Inbox and Calls: a list of calls on the left and the selected call on the right.

import { api } from "./api.js";
import { renderDetail } from "./detail.js";
import { append, avatar, clear, h, kbd, label, maskDisplay, shortWhen, windowText } from "./dom.js";
import { icon } from "./icons.js";

const STATE_TEXT = { booked: "Booked", needs_staff: "Needs staff", ignored: "Ignored", failed: "Failed" };

const TABS = {
  inbox: [
    { key: "open", text: "Needs staff" },
    { key: "handled", text: "Handled" },
    { key: "all", text: "All calls" },
  ],
  calls: [
    { key: "all", text: "All" },
    { key: "booked", text: "Booked" },
    { key: "needs_staff", text: "Needs staff" },
    { key: "ignored", text: "Ignored" },
    { key: "failed", text: "Failed" },
  ],
};

const narrow = () => window.matchMedia("(max-width: 860px)").matches;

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

const WHY = {
  "the quoted words are not in the transcript": "not found in the call",
  "the model gave no quote for this value": "not quoted from the call",
};

// The reason, short enough for one line of the list.
export function shortReason(reason) {
  if (!reason) return "Needs staff";
  let match = /^(.+) call, for staff to handle/.exec(reason);
  if (match) return match[1] === "Call that fits no call type" ? "Call that fits no type" : `${match[1]}, for staff`;
  match = /^(.+) rejected: (.+)$/.exec(reason);
  if (match) return `${match[1]}: ${WHY[match[2]] || match[2]}`;
  if (reason.startsWith("Booking not explicitly confirmed")) return "Not confirmed on the call";
  return reason.replace(" (this business does not book from calls)", "").replace(/ \(and \d+ more\)$/, "");
}

function summary(call) {
  if (call.state === "needs_staff" && !call.resolution) {
    return h("span", { class: "dot needs_staff" }, shortReason(call.reasons[0]));
  }
  if (call.state === "needs_staff") return h("span", { class: "dot handled" }, `${label(call.resolution)}: ${shortReason(call.reasons[0])}`);
  if (call.state === "booked") {
    return h("span", { class: "dot booked" }, call.appointment ? `Booked for ${windowText(call.appointment)}` : "Booked");
  }
  if (call.state === "ignored") return h("span", { class: "dot ignored" }, call.reasons[0] || "Ignored");
  if (call.state === "failed") return h("span", { class: "dot failed" }, call.reasons[0] || "Processing failed");
  return h("span", { class: "dot processing" }, STATE_TEXT[call.state] || "Processing");
}

export async function renderSplit(content, context, mode, selectedId) {
  const params = new URLSearchParams(location.search);
  const tabs = TABS[mode];
  let tab = tabs.some((t) => t.key === params.get("tab")) ? params.get("tab") : tabs[0].key;
  let reveal = false;
  const today = context.overview.days.at(-1).date;

  const rowsEl = h("div", { class: "rows", role: "list" });
  const tabsEl = h("div", { class: "tabs", role: "tablist", "aria-label": mode === "inbox" ? "Inbox views" : "Filter calls" });
  const detail = h("section", { class: "detail", "aria-label": "Call" });
  const split = h("div", { class: `split${selectedId ? " has-detail" : ""}` });
  let rows = [];

  const showNumbers = mode === "calls"
    ? h("button", { type: "button", class: "button small", title: "Showing numbers is recorded in the audit log" },
      icon("eye"), h("span", { class: "label" }, "Show numbers"))
    : null;

  function href(id) {
    const query = tab !== tabs[0].key ? `?tab=${tab}` : "";
    return `/${mode}/${encodeURIComponent(id)}${query}`;
  }

  function drawTabs() {
    clear(tabsEl);
    for (const t of tabs) {
      const count = mode === "inbox" && t.key === "open" ? context.overview.open_alerts : null;
      const button = h("button", { type: "button", class: "tab", role: "tab", "aria-selected": String(t.key === tab) },
        t.text, count ? h("span", { class: "n" }, String(count)) : null);
      button.addEventListener("click", async () => {
        tab = t.key;
        history.replaceState({}, "", `/${mode}${tab !== tabs[0].key ? `?tab=${tab}` : ""}`);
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
        ? "Nothing is waiting for staff." : "No calls here yet."));
      return;
    }
    for (const call of rows) {
      const name = call.name || maskDisplay(call.caller);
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
      mode === "inbox" ? "Nothing is waiting for staff. New calls that need a person appear here." : "No calls yet.")));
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
        history.pushState({}, "", `/${mode}${tab !== tabs[0].key ? `?tab=${tab}` : ""}`);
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
      append(showNumbers, icon("eye"), h("span", { class: "label" }, reveal ? "Hide numbers" : "Show numbers"));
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

  const list = h("section", { class: "list", "aria-label": mode === "inbox" ? "Inbox" : "Calls" },
    h("div", { class: "list-head" },
      h("h1", {}, mode === "inbox" ? "Inbox" : "Calls"),
      showNumbers,
      h("span", { class: "keys", title: "J and K move through the list, Enter opens a call" },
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
