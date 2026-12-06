import { api, ApiError } from "./api.js";
import { append, clear, downloadJson, h, when } from "./dom.js";
import { icon } from "./icons.js";
import { plural, t } from "./i18n.js";

// "session.signed_in" is shown as ui.audit.session_signed_in; an action without a text is shown as it is.
function action(name) {
  const key = `ui.audit.${name.replace(/\./g, "_")}`;
  const text = t(key);
  return text === key ? name : text;
}

function detailText(detail) {
  return Object.entries(detail).map(([key, value]) => {
    if (key === "number_hash") return t("ui.audit.number_hash", { hash: String(value).slice(0, 10) });
    const name = t(`ui.audit_key.${key}`);
    return `${name === `ui.audit_key.${key}` ? key.replace(/_/g, " ") : name} ${Array.isArray(value) ? value.join(", ") : value}`;
  }).join(", ");
}

export async function renderPrivacy(content, context) {
  const { entries } = await api("/api/audit");
  const phone = h("input", {
    type: "tel", placeholder: t("ui.privacy_page.phone_placeholder"), "aria-label": t("ui.privacy_page.phone"),
    autocomplete: "off",
  });
  const audio = h("input", { type: "checkbox" });
  const bookings = h("input", { type: "checkbox" });
  const output = h("div");
  const exportButton = h("button", { type: "button", class: "button" }, icon("download"), t("ui.privacy_page.export"));
  const deleteButton = h("button", { type: "button", class: "button danger" }, icon("trash"), t("ui.privacy_page.delete"));
  const dialog = h("dialog");

  function show(text, ok = true) {
    clear(output).append(h("p", { class: `notice${ok ? " ok" : ""}`, role: "status" }, text));
  }

  exportButton.addEventListener("click", async () => {
    try {
      const data = await api("/api/privacy/export", { method: "POST", body: { phone: phone.value, include_audio: audio.checked } });
      downloadJson(`ringbook-export-${data.phone_number.replace("+", "")}.json`, data);
      show(t("ui.privacy_page.exported", {
        calls: plural("ui.count.call", data.calls.length),
        customers: plural("ui.count.job_customer", data.job_board_customers.length),
      }));
    } catch (error) {
      show(error instanceof ApiError ? error.message : t("ui.privacy_page.export_failed"), false);
    }
  });

  deleteButton.addEventListener("click", () => {
    if (!phone.value.trim()) return show(t("ui.privacy_page.phone_first"), false);
    const confirm = h("button", { type: "button", class: "button danger" }, t("ui.privacy_page.delete_permanently"));
    const cancel = h("button", { type: "button", class: "button" }, t("ui.privacy_page.cancel"));
    cancel.addEventListener("click", () => dialog.close());
    confirm.addEventListener("click", async () => {
      dialog.close();
      try {
        const { deleted } = await api("/api/privacy/delete", {
          method: "POST", body: { phone: phone.value, include_bookings: bookings.checked, confirm: true },
        });
        show(t("ui.privacy_page.deleted", {
          calls: plural("ui.count.call", deleted.calls),
          recordings: plural("ui.count.recording", deleted.audio_files),
          customers: plural("ui.count.customer", deleted.customers),
          bookings: plural("ui.count.booking", deleted.bookings),
        }));
        context.refresh();
      } catch (error) {
        show(error instanceof ApiError ? error.message : t("ui.privacy_page.delete_failed"), false);
      }
    });
    clear(dialog).append(
      h("h2", {}, t("ui.privacy_page.confirm_title")),
      h("p", {}, t("ui.privacy_page.confirm_body", { phone: phone.value }),
        " ", bookings.checked ? t("ui.privacy_page.confirm_with_bookings") : t("ui.privacy_page.confirm_keep_bookings")),
      h("p", {}, t("ui.privacy_page.irreversible")),
      h("div", { class: "actions" }, cancel, confirm));
    dialog.showModal();
  });

  append(content, h("div", { class: "page" }, h("div", { class: "page-inner" },
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, t("ui.privacy_page.title")),
      h("p", {}, t("ui.privacy_page.intro")))),
    h("div", { class: "card" },
      h("div", { class: "card-head" }, t("ui.privacy_page.card")),
      h("p", { class: "hint" }, t("ui.privacy_page.hint")),
      h("div", { class: "form-row" }, phone, exportButton, deleteButton),
      h("div", { class: "check-row" },
        h("label", {}, audio, t("ui.privacy_page.include_audio")),
        h("label", {}, bookings, t("ui.privacy_page.delete_bookings"))),
      h("p", { class: "hint" }, t("ui.privacy_page.bookings_hint")),
      h("div", { class: "card-body" }, output)),
    h("div", { class: "card" },
      h("div", { class: "card-head" }, t("ui.privacy_page.audit"), h("span", { class: "aside" }, t("ui.privacy_page.audit_note"))),
      h("div", { class: "table-scroll" }, h("table", {},
        h("thead", {}, h("tr", {}, h("th", {}, t("ui.audit.when")), h("th", {}, t("ui.audit.who")),
          h("th", {}, t("ui.audit.what")), h("th", {}, t("ui.audit.call")), h("th", {}, t("ui.audit.detail")))),
        h("tbody", {}, entries.slice(0, 100).map((entry) => h("tr", {},
          h("td", { class: "nowrap" }, when(entry.at)),
          h("td", {}, entry.actor),
          h("td", { class: "nowrap" }, action(entry.action)),
          h("td", {}, entry.call_id ? h("a", { href: `/calls/${entry.call_id}`, "data-link": true, class: "code" }, entry.call_id) : ""),
          h("td", { class: "muted" }, detailText(entry.detail)))))))),
    dialog)));
}
