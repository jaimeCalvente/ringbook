// The staff desk's language. Texts come from /api/locale/<lang> (locales/<lang>.json on the server).

const TAGS = { de: "de-DE", en: "en-GB", es: "es-ES" };
const STORAGE = "ringbook_language";
export const LANGUAGES = ["de", "en", "es"];

let strings = {};
export let language = "";

export function storedLanguage() {
  try {
    const value = localStorage.getItem(STORAGE);
    return LANGUAGES.includes(value) ? value : null;
  } catch {
    return null;
  }
}

export function rememberLanguage(lang) {
  try {
    localStorage.setItem(STORAGE, lang);
  } catch {
    // A browser that refuses storage just asks the server again next time.
  }
}

export async function loadLanguage(lang) {
  const response = await fetch(`/api/locale/${lang}`, { credentials: "same-origin" });
  strings = await response.json();
  language = lang;
  document.documentElement.lang = lang;
}

export function locale() {
  return TAGS[language] || "en-GB";
}

// t("ui.nav.inbox"), t("ui.signin.demo", { password }). An unknown key shows itself, which is easy to spot.
export function t(key, values = {}) {
  const text = strings[key];
  if (text === undefined) return key;
  return text.replace(/\{(\w+)\}/g, (_, name) => (values[name] === undefined ? "" : String(values[name])));
}

// plural("ui.calls", 3) uses ui.calls.one or ui.calls.other.
export function plural(key, n, values = {}) {
  const form = new Intl.PluralRules(locale()).select(n) === "one" ? "one" : "other";
  return t(`${key}.${form}`, { n, ...values });
}

// A name the profile gives in several languages ({de, en, es}), in the staff member's language.
export function named(labels, fallback = "") {
  return (labels && labels[language]) || fallback;
}

// Each language's own name, whatever language is showing.
export function languageName(code) {
  return strings[`lang.name.${code}`] || code;
}
