// Small helpers for building the page without innerHTML, so text from calls is never parsed as markup.

import { locale, t } from "./i18n.js";

export function h(tag, attributes = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === false || value === null || value === undefined) continue;
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (name === "class") element.className = value;
    else if (value === true) element.setAttribute(name, "");
    else element.setAttribute(name, value);
  }
  append(element, children);
  return element;
}

export function append(element, ...children) {
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    element.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return element;
}

export function clear(element) {
  element.replaceChildren();
  return element;
}

// Times arrive in the business's own time zone ("2026-11-23T09:14+01:00"). Show them as they are, whatever the
// browser's time zone is: the date is formatted as a plain calendar date (UTC), the clock time is copied.
export function parts(iso) {
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(iso || "");
  if (!match) return null;
  const [, y, m, d, hh, mm] = match;
  const date = new Date(Date.UTC(+y, +m - 1, +d));
  const weekday = new Intl.DateTimeFormat(locale(), { weekday: "short", timeZone: "UTC" }).format(date);
  return { y: +y, m: +m, d: +d, date, weekday, time: hh ? `${hh}:${mm}` : null, key: `${y}-${m}-${d}` };
}

function dayText(p) {
  return new Intl.DateTimeFormat(locale(), { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" })
    .format(p.date);
}

export function when(iso) {
  const p = parts(iso);
  if (!p) return "";
  return `${dayText(p)}${p.time ? `, ${p.time}` : ""}`;
}

export function day(iso) {
  const p = parts(iso);
  return p ? dayText(p) : "";
}

// "09:40" today, the weekday within the last week, "23 Nov" before that.
export function shortWhen(iso, today) {
  const p = parts(iso);
  if (!p) return "";
  if (p.key === today) return p.time || t("ui.date.today");
  const age = (Date.parse(today) - Date.UTC(p.y, p.m - 1, p.d)) / 86400000;
  return age > 0 && age < 7 ? p.weekday
    : new Intl.DateTimeFormat(locale(), { day: "numeric", month: "short", timeZone: "UTC" }).format(p.date);
}

export function weekdayDay(iso) {
  const p = parts(iso);
  return p ? new Intl.DateTimeFormat(locale(), { weekday: "short", day: "numeric", timeZone: "UTC" }).format(p.date) : "";
}

export function weekdayName(code) {
  const index = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"].indexOf(code);
  return new Intl.DateTimeFormat(locale(), { weekday: "long", timeZone: "UTC" })
    .format(new Date(Date.UTC(2024, 0, 1 + index)));
}

export function duration(seconds) {
  const s = Math.max(0, Math.round(seconds || 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

// "+49*********11" from the server becomes "+49 •••• 11".
export function maskDisplay(masked) {
  if (!masked) return t("ui.number.withheld");
  return masked.replace(/^(\+?\d{2})\*+(\d{2})$/, "$1 •••• $2");
}

export function windowText(value) {
  if (!value || typeof value !== "object") return "";
  const span = value.start
    ? (value.end ? t("ui.window.range", { start: value.start, end: value.end }) : value.start)
    : t("ui.window.any_time");
  return `${day(value.date)}, ${span}`;
}

export function formatValue(field, value) {
  if (value === null || value === undefined || value === "") return "";
  if (field && field.type === "date_window" && typeof value === "object") return windowText(value);
  if (field && field.type === "choice") return field.options.find((o) => o.value === value)?.label || value;
  return String(value);
}

const PALETTE = ["#9a4c7f", "#4d7c6f", "#5b6b8c", "#8c6a4d", "#6b5b8c", "#4d6f8c", "#7c6f4d", "#8c4d5b"];

export function initials(name) {
  if (!name) return "";
  const words = name.replace(/[^\p{L}\s'-]/gu, " ").trim().split(/\s+/).filter(Boolean);
  if (!words.length) return "";
  const first = words[0][0];
  const last = words.length > 1 ? words[words.length - 1][0] : words[0][1] || "";
  return (first + last).toUpperCase();
}

// The same caller always gets the same colour.
export function avatar(name, key, className = "avatar") {
  let hash = 0;
  for (const char of key || name || "?") hash = (hash * 31 + char.codePointAt(0)) >>> 0;
  const element = h("span", { class: className, "aria-hidden": "true" }, initials(name) || phoneGlyph());
  element.style.background = PALETTE[hash % PALETTE.length];
  return element;
}

// A small handset for callers whose name was not given.
function phoneGlyph() {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", "icon");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2");
  svg.append(path);
  return svg;
}

export function kbd(text) {
  return h("kbd", {}, text);
}

export function downloadJson(name, data) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const link = h("a", { href: URL.createObjectURL(blob), download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
