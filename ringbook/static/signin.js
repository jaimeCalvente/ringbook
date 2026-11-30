import { api, ApiError, setCsrf } from "./api.js";
import { append, h } from "./dom.js";
import { icon } from "./icons.js";

export function renderSignIn(root, session, done) {
  const username = h("input", { name: "username", autocomplete: "username", required: true });
  const password = h("input", { name: "password", type: "password", autocomplete: "current-password", required: true });
  const message = h("p", { class: "notice hidden", role: "alert" });
  const form = h("form", {},
    h("label", {}, "Username", username),
    h("label", {}, "Password", password),
    message,
    h("button", { type: "submit", class: "button primary" }, "Sign in"));

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    message.classList.add("hidden");
    try {
      const user = await api("/api/login", { method: "POST", body: { username: username.value.trim(), password: password.value } });
      setCsrf(user.csrf_token);
      done();
    } catch (error) {
      message.textContent = error instanceof ApiError ? error.message : "Could not sign in.";
      message.classList.remove("hidden");
    }
  });

  let demo = null;
  if (session.demo_users) {
    demo = h("div", { class: "demo-accounts" },
      `Demo accounts, password ${session.demo_password}`,
      h("div", {}, session.demo_users.map((user) => {
        const button = h("button", { type: "button" }, `${user.display_name}`, user.role === "admin" ? " (admin)" : "");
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
    h("h1", {}, "Sign in to Ringbook"),
    h("p", { class: "muted" }, session.business_name),
    form,
    demo)));
  username.focus();
}
