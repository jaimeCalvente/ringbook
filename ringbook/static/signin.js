import { api, ApiError, setCsrf } from "./api.js";
import { append, h } from "./dom.js";
import { icon } from "./icons.js";
import { t } from "./i18n.js";
import { languageSwitch } from "./langswitch.js";

export function renderSignIn(root, session, done, rerender) {
  const username = h("input", { name: "username", autocomplete: "username", required: true });
  const password = h("input", { name: "password", type: "password", autocomplete: "current-password", required: true });
  const message = h("p", { class: "notice hidden", role: "alert" });
  const form = h("form", {},
    h("label", {}, t("ui.signin.username"), username),
    h("label", {}, t("ui.signin.password"), password),
    message,
    h("button", { type: "submit", class: "button primary" }, t("ui.signin.submit")));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    message.classList.add("hidden");
    try {
      const user = await api("/api/login", { method: "POST", body: { username: username.value.trim(), password: password.value } });
      setCsrf(user.csrf_token);
      done();
    } catch (error) {
      message.textContent = error instanceof ApiError ? error.message : t("ui.signin.failed");
      message.classList.remove("hidden");
    }
  });

  let demo = null;
  if (session.demo_users) {
    demo = h("div", { class: "demo-accounts" },
      t("ui.signin.demo", { password: session.demo_password }),
      h("div", {}, session.demo_users.map((user) => {
        const button = h("button", { type: "button" }, `${user.display_name}`,
          user.role === "admin" ? ` (${t("ui.role.admin")})` : "");
        button.addEventListener("click", () => {
          username.value = user.username;
          password.value = session.demo_password;
          password.focus();
        });
        return button;
      })));
  }

  append(root, h("main", { class: "signin" }, h("div", { class: "card" },
    h("span", { class: "logo" }, icon("phone")),
    h("h1", {}, t("ui.signin.heading")),
    h("p", { class: "muted" }, session.business_name),
    form,
    demo,
    languageSwitch(session, () => rerender()))));
  username.focus();
}
