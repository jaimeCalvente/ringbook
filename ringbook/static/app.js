import { api, ApiError, setCsrf } from "./api.js";
import { renderBookings } from "./bookings.js";
import { append, clear, h, initials } from "./dom.js";
import { icon } from "./icons.js";
import { language, loadLanguage, storedLanguage, t } from "./i18n.js";
import { languageSwitch } from "./langswitch.js";
import { renderOverview } from "./overview.js";
import { renderPrivacy } from "./privacy.js";
import { renderSettings } from "./settings.js";
import { renderSignIn } from "./signin.js";
import { renderSplit } from "./split.js";

const BRAND = "Ringbook";
const root = document.getElementById("app");
const state = { session: null, demo: null, overview: null };
let cleanup = null;

export function go(path, { replace = false } = {}) {
  if (replace) history.replaceState({}, "", path);
  else history.pushState({}, "", path);
  return route();
}

document.addEventListener("click", (event) => {
  const link = event.target.closest("a[data-link]");
  if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
  event.preventDefault();
  go(link.getAttribute("href"));
});
window.addEventListener("popstate", () => route());
document.addEventListener("click", (event) => {
  for (const menu of document.querySelectorAll(".menu:not(.hidden)")) {
    if (!menu.parentElement.contains(event.target)) {
      menu.classList.add("hidden");
      menu.parentElement.querySelector("[aria-expanded]")?.setAttribute("aria-expanded", "false");
    }
  }
});

// Signed in: the language kept on the account. Otherwise the one chosen here before, else the browser's.
async function useLanguage() {
  const session = state.session;
  const wanted = session.signed_in ? session.language : (storedLanguage() || session.browser_language);
  if (wanted !== language) await loadLanguage(wanted);
}

async function loadSession() {
  state.session = await api("/api/session");
  setCsrf(state.session.csrf_token);
  await useLanguage();
  state.demo = state.session.signed_in && state.session.demo ? await api("/api/demo") : null;
}

async function loadOverview() {
  state.overview = await api("/api/overview");
  return state.overview;
}

function navLink(path, text, iconName, current, count, badge = false) {
  return h("a", { href: path, "data-link": true, class: "nav-link", "aria-current": current ? "page" : false },
    icon(iconName), text,
    count === undefined ? null : h("span", { class: `count${badge && count ? " badge" : ""}` }, String(count)));
}

function workspaceBlock() {
  const session = state.session;
  const inner = [
    h("span", { class: "logo" }, icon("phone")),
    h("span", {}, h("b", {}, BRAND), h("small", {}, session.business_name)),
  ];
  if (!state.demo || session.role !== "admin") {
    return h("div", { class: "workspace" }, h("div", { class: "ws" }, inner));
  }
  const menu = h("div", { class: "menu hidden", role: "menu" });
  const button = h("button", { type: "button", "aria-haspopup": "menu", "aria-expanded": "false" },
    inner, icon("chevrons", "chevrons"));
  const close = () => {
    menu.classList.add("hidden");
    button.setAttribute("aria-expanded", "false");
  };
  button.addEventListener("click", () => {
    const open = menu.classList.toggle("hidden") === false;
    button.setAttribute("aria-expanded", String(open));
  });
  append(menu, h("p", {}, t("ui.demo.heading")));
  for (const profile of state.demo.profiles) {
    const item = h("button", { type: "button", role: "menuitem" },
      profile.business_name, h("small", {}, profile.business_kind),
      profile.id === state.demo.active ? icon("check") : null);
    item.addEventListener("click", async () => {
      close();
      await api("/api/demo/profile", { method: "POST", body: { profile: profile.id } });
      await loadSession();
      go("/inbox");
    });
    menu.append(item);
  }
  menu.append(h("hr"));
  const load = h("button", { type: "button", role: "menuitem" }, t("ui.demo.load"),
    h("small", {}, t("ui.demo.load_hint")));
  load.addEventListener("click", async () => {
    close();
    await api("/api/demo/sample-calls", { method: "POST" });
    setTimeout(() => route(), 600);
  });
  menu.append(load);
  return h("div", { class: "workspace" }, button, menu);
}

function sidebar(path) {
  const session = state.session;
  const overview = state.overview;
  const totalCalls = Object.values(overview.all_time).reduce((a, b) => a + b, 0);
  const privacy = overview.models.privacy;
  const hosts = overview.models.hosts_in_use;
  const badgeText = privacy.mode === "local_only" ? t("ui.privacy.local")
    : hosts.length ? t("ui.privacy.cloud", { hosts: hosts.join(", ") }) : t("ui.privacy.allowlist");
  const signOut = h("button", {
    type: "button", class: "sign-out", title: t("ui.nav.sign_out"), "aria-label": t("ui.nav.sign_out"),
  }, icon("out"));
  signOut.addEventListener("click", async () => {
    await api("/api/logout", { method: "POST" });
    await loadSession();
    go("/sign-in");
  });
  const isAdmin = session.role === "admin";
  return h("aside", { class: "sidebar", "aria-label": t("ui.nav.aria") },
    workspaceBlock(),
    navLink("/inbox", t("ui.nav.inbox"), "inbox", path.startsWith("/inbox") || path === "/", overview.open_alerts, true),
    navLink("/calls", t("ui.nav.calls"), "phone", path.startsWith("/calls"), totalCalls),
    navLink("/bookings", t("ui.nav.bookings"), "calendar", path === "/bookings", overview.job_board_bookings),
    navLink("/overview", t("ui.nav.overview"), "chart", path === "/overview"),
    isAdmin ? h("p", { class: "nav-group" }, t("ui.nav.admin")) : null,
    isAdmin ? navLink("/privacy", t("ui.nav.privacy"), "shield", path === "/privacy") : null,
    isAdmin ? navLink("/settings", t("ui.nav.settings"), "settings", path === "/settings") : null,
    h("div", { class: "side-foot" },
      h("div", { class: `privacy-badge${privacy.mode === "local_only" ? "" : " cloud"}`, title: t("ui.privacy.title") },
        icon(privacy.mode === "local_only" ? "lock" : "globe"), badgeText),
      languageSwitch(session, async (code) => {
        if (session.signed_in) state.session = { ...state.session, language: code };
        await route();
      }),
      h("div", { class: "me" }, (() => {
        const face = h("span", { class: "avatar small" }, initials(session.display_name));
        face.style.background = "#52525b";
        return face;
      })(), session.display_name, signOut)));
}

function topbar(shell) {
  const toggle = h("button", {
    type: "button", class: "menu-button", "aria-label": t("ui.nav.menu"), "aria-expanded": "false",
  }, icon("menu"));
  toggle.addEventListener("click", () => {
    const open = shell.classList.toggle("menu-open");
    toggle.setAttribute("aria-expanded", String(open));
  });
  return h("header", { class: "topbar" },
    h("span", { class: "logo" }, icon("phone")),
    h("div", { class: "grow" }, h("b", {}, BRAND), h("small", {}, state.session.business_name)),
    toggle);
}

async function route() {
  if (cleanup) {
    cleanup();
    cleanup = null;
  }
  let path = location.pathname;
  if (!state.session) await loadSession();
  if (!state.session.signed_in) {
    if (path !== "/sign-in") history.replaceState({}, "", "/sign-in");
    clear(root);
    document.title = `${t("ui.signin.title")} - ${BRAND}`;
    return renderSignIn(root, state.session, async () => {
      await loadSession();
      go("/inbox", { replace: true });
    }, () => route());
  }
  if (path === "/" || path === "/sign-in") {
    history.replaceState({}, "", "/inbox");
    path = "/inbox";
  }
  try {
    await loadOverview();
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      state.session = null;
      return route();
    }
    throw error;
  }
  const shell = h("div", { class: "shell" });
  const content = h("main", { class: "content", id: "main" });
  append(shell, topbar(shell), sidebar(path), content);
  clear(root);
  root.append(shell);
  const context = {
    session: state.session,
    overview: state.overview,
    go,
    refresh: () => route(),
    setCleanup: (fn) => { cleanup = fn; },
  };
  const isAdmin = state.session.role === "admin";
  try {
    const [, section, id] = path.split("/");
    if (section === "inbox" || section === "calls") await renderSplit(content, context, section, id ? decodeURIComponent(id) : null);
    else if (section === "bookings") await renderBookings(content, context);
    else if (section === "overview") await renderOverview(content, context);
    else if (section === "privacy" && isAdmin) await renderPrivacy(content, context);
    else if (section === "settings" && isAdmin) await renderSettings(content, context);
    else append(content, h("div", { class: "page" }, h("div", { class: "page-inner" }, h("h1", {}, t("ui.page.not_found")))));
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) {
      state.session = null;
      return route();
    }
    append(content, h("p", { class: "notice", role: "alert" }, error.message));
  }
  const heading = content.querySelector("h1, h2");
  document.title = `${heading ? heading.textContent : BRAND} - ${BRAND}`;
}

route();
