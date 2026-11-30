import { api } from "./api.js";
import { append, avatar, h, label, windowText } from "./dom.js";

function slot(booking) {
  return windowText({
    date: booking.starts_at.slice(0, 10),
    start: booking.starts_at.slice(11, 16) || null,
    end: booking.ends_at ? booking.ends_at.slice(11, 16) : null,
  });
}

export async function renderBookings(content) {
  const { bookings, destination } = await api("/api/bookings");
  const body = bookings.length
    ? h("div", { class: "table-scroll" }, h("table", {},
      h("thead", {}, h("tr", {}, h("th", {}, "When"), h("th", {}, "Customer"), h("th", {}, "Details"),
        h("th", {}, "Private note"), h("th", {}, ""))),
      h("tbody", {}, bookings.map((booking) => h("tr", {},
        h("td", { class: "nowrap" }, slot(booking)),
        h("td", {}, h("div", { class: "who-cell" },
          avatar(booking.customer_name, booking.customer_phone || booking.customer_name, "avatar small"),
          h("div", {}, booking.customer_name,
            h("span", { class: "sub" }, booking.customer_phone || ""),
            booking.customer_address ? h("span", { class: "sub" }, booking.customer_address) : null))),
        h("td", {}, Object.entries(booking.details).map(([name, value]) =>
          h("div", {}, h("span", { class: "muted" }, `${label(name)}: `), String(value)))),
        h("td", {}, booking.notes.map((note) => h("details", { class: "note" },
          h("summary", {}, "Read note"), h("div", {}, note.body)))),
        h("td", { class: "nowrap" }, h("a", { href: `/calls/${booking.call_id}`, "data-link": true }, "Open call"),
          booking.booked_by && booking.booked_by !== "ringbook"
            ? h("span", { class: "sub" }, `booked by ${booking.booked_by}`) : null))))))
    : h("p", { class: "card-body muted" }, "No bookings yet. Calls with every detail checked are booked here on their own.");
  append(content, h("div", { class: "page" }, h("div", { class: "page-inner" },
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, "Bookings"),
      h("p", {}, `The ${destination}. Each booking carries a private note with a link back to its call.`))),
    h("div", { class: "card" }, h("div", { class: "card-head" }, "Upcoming and past",
      h("span", { class: "aside" }, `${bookings.length} ${bookings.length === 1 ? "booking" : "bookings"}`)), body))));
}
