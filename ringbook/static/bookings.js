import { api } from "./api.js";
import { append, avatar, h, windowText } from "./dom.js";
import { plural, t } from "./i18n.js";

function slot(booking) {
  return windowText({
    date: booking.starts_at.slice(0, 10),
    start: booking.starts_at.slice(11, 16) || null,
    end: booking.ends_at ? booking.ends_at.slice(11, 16) : null,
  });
}

export async function renderBookings(content) {
  const { bookings, destination, destination_kind: kind, field_labels: names } = await api("/api/bookings");
  const body = bookings.length
    ? h("div", { class: "table-scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, t("ui.bookings.when")), h("th", {}, t("ui.bookings.customer")),
        h("th", {}, t("ui.bookings.details")), h("th", {}, t("ui.bookings.note")), h("th", {}, ""))),
      h("tbody", {}, bookings.map((booking) => h("tr", {},
        h("td", { class: "nowrap" }, slot(booking)),
        h("td", {}, h("div", { class: "who-cell" },
          avatar(booking.customer_name, booking.customer_phone || booking.customer_name, "avatar small"),
          h("div", {}, booking.customer_name,
            h("span", { class: "sub" }, booking.customer_phone_display || booking.customer_phone || ""),
            booking.customer_address ? h("span", { class: "sub" }, booking.customer_address) : null))),
        h("td", {}, Object.entries(booking.details).map(([name, value]) =>
          h("div", {}, h("span", { class: "muted" }, `${names[name] || name}: `), String(value)))),
        h("td", {}, booking.notes.map((note) => h("details", { class: "note" },
          h("summary", {}, t("ui.bookings.read_note")), h("div", {}, note.body)))),
        h("td", { class: "nowrap" }, h("a", { href: `/calls/${booking.call_id}`, "data-link": true }, t("ui.bookings.open_call")),
          booking.booked_by && booking.booked_by !== "ringbook"
            ? h("span", { class: "sub" }, t("ui.bookings.booked_by", { name: booking.booked_by })) : null))))))
    : h("p", { class: "card-body muted" }, t("ui.bookings.empty"));
  append(content, h("div", { class: "page" }, h("div", { class: "page-inner" },
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, t("ui.bookings.title")),
      h("p", {}, t("ui.bookings.intro", { destination: kind === "builtin" ? t("ui.destination.builtin") : destination })))),
    h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.bookings.upcoming"),
      h("span", { class: "aside" }, plural("ui.bookings.count", bookings.length))), body))));
}
