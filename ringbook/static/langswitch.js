// The language switch: a signed-in user's choice is kept on their account, everyone else's in the browser.

import { api } from "./api.js";
import { h } from "./dom.js";
import { LANGUAGES, language, languageName, loadLanguage, rememberLanguage, t } from "./i18n.js";

export function languageSwitch(session, after) {
  const select = h("select", { class: "lang-select", "aria-label": t("ui.nav.language") },
    LANGUAGES.map((code) => h("option", { value: code, selected: code === language }, languageName(code))));
  select.addEventListener("change", async () => {
    rememberLanguage(select.value);
    if (session.signed_in) await api("/api/me/language", { method: "POST", body: { language: select.value } });
    await loadLanguage(select.value);
    await after(select.value);
  });
  return select;
}
