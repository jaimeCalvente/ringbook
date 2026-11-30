import { api, ApiError } from "./api.js";
import { append, clear, downloadJson, h, when } from "./dom.js";
import { icon } from "./icons.js";

const count = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;

const ACTIONS = {
  "session.signed_in": "Signed in",
  "transcript.viewed": "Opened a transcript",
  "audio.played": "Played a recording",
  "numbers.revealed": "Showed phone numbers",
  "field.changed": "Changed details",
  "booking.created_by_staff": "Booked by hand",
  "call.handled": "Marked handled",
  "call.dismissed": "Dismissed",
  "call.retried": "Retried",
  "privacy.exported": "Exported a caller's data",
  "privacy.deleted": "Deleted a caller's data",
  "retention.purged": "Retention deleted data",
  "demo.sample_calls_loaded": "Loaded sample calls",
  "demo.profile_switched": "Switched demo business",
};

function detailText(detail) {
  return Object.entries(detail).map(([key, value]) => {
    if (key === "number_hash") return `number hash ${String(value).slice(0, 10)}...`;
    return `${key.replace(/_/g, " ")} ${Array.isArray(value) ? value.join(", ") : value}`;
  }).join(", ");
}

export async function renderPrivacy(content, context) {
  const { entries } = await api("/api/audit");
  const phone = h("input", { type: "tel", placeholder: "Phone number, e.g. +49 151 99990311", "aria-label": "Phone number", autocomplete: "off" });
  const audio = h("input", { type: "checkbox" });
  const bookings = h("input", { type: "checkbox" });
  const output = h("div");
  const exportButton = h("button", { type: "button", class: "button" }, icon("download"), "Export as JSON");
  const deleteButton = h("button", { type: "button", class: "button danger" }, icon("trash"), "Delete");
  const dialog = h("dialog");

  function show(text, ok = true) {
    clear(output).append(h("p", { class: `notice${ok ? " ok" : ""}`, role: "status" }, text));
  }

  exportButton.addEventListener("click", async () => {
    try {
      const data = await api("/api/privacy/export", { method: "POST", body: { phone: phone.value, include_audio: audio.checked } });
      downloadJson(`ringbook-export-${data.phone_number.replace("+", "")}.json`, data);
      show(`Exported ${count(data.calls.length, 'call')} and ${count(data.job_board_customers.length, 'job board customer')}. The export is in the audit log.`);
    } catch (error) {
      show(error instanceof ApiError ? error.message : "Export failed.", false);
    }
  });

  deleteButton.addEventListener("click", () => {
    if (!phone.value.trim()) return show("Enter a phone number first.", false);
    const confirm = h("button", { type: "button", class: "button danger" }, "Delete permanently");
    const cancel = h("button", { type: "button", class: "button" }, "Cancel");
    cancel.addEventListener("click", () => dialog.close());
    confirm.addEventListener("click", async () => {
      dialog.close();
      try {
        const { deleted } = await api("/api/privacy/delete", {
          method: "POST", body: { phone: phone.value, include_bookings: bookings.checked, confirm: true },
        });
        show(`Deleted ${count(deleted.calls, 'call')}, ${count(deleted.audio_files, 'recording')}, ${count(deleted.customers, 'customer')} and ${count(deleted.bookings, 'booking')}. The audit log keeps a hash of the number, not the number.`);
        context.refresh();
      } catch (error) {
        show(error instanceof ApiError ? error.message : "Deletion failed.", false);
      }
    });
    clear(dialog).append(
      h("h2", {}, "Delete this caller's data?"),
      h("p", {}, `Everything Ringbook holds for ${phone.value} goes: calls, transcripts, recordings and alerts.`,
        bookings.checked ? " Their job board customer record and bookings go too." : " Job board bookings stay."),
      h("p", {}, "This cannot be undone."),
      h("div", { class: "actions" }, cancel, confirm));
    dialog.showModal();
  });

  append(content, h("div", { class: "page" }, h("div", { class: "page-inner" },
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, "Privacy"),
      h("p", {}, "Requests from callers and the record of who looked at what."))),
    h("div", { class: "card" },
      h("div", { class: "card-head" }, "Export or delete a caller's data"),
      h("p", { class: "hint" }, "Finds every call from this number, and calls where the caller gave it as their contact number."),
      h("div", { class: "form-row" }, phone, exportButton, deleteButton),
      h("div", { class: "check-row" },
        h("label", {}, audio, "Include recordings in the export"),
        h("label", {}, bookings, "Also delete job board bookings")),
      h("p", { class: "hint" }, "Bookings are kept by default: they are the business's own records, for example for invoicing. Tick the box only when there is no reason left to keep them."),
      h("div", { class: "card-body" }, output)),
    h("div", { class: "card" },
      h("div", { class: "card-head" }, "Audit log", h("span", { class: "aside" }, "Call ids, field names and counts only, never transcript text or numbers")),
      h("div", { class: "table-scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, "When"), h("th", {}, "Who"), h("th", {}, "What"), h("th", {}, "Call"), h("th", {}, "Detail"))),
        h("tbody", {}, entries.slice(0, 100).map((entry) => h("tr", {},
          h("td", { class: "nowrap" }, when(entry.at)),
          h("td", {}, entry.actor),
          h("td", { class: "nowrap" }, ACTIONS[entry.action] || entry.action),
          h("td", {}, entry.call_id ? h("a", { href: `/calls/${entry.call_id}`, "data-link": true, class: "code" }, entry.call_id) : ""),
          h("td", { class: "muted" }, detailText(entry.detail)))))))),
    dialog)));
}
