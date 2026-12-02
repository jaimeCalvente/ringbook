"""The staff desk has no hard-coded text: every string is a key in locales/*.json, and every key is used."""
import json
import re

from ringbook.profiles import ROOT

STATIC = ROOT / "ringbook" / "static"
FILES = sorted(STATIC.glob("*.js"))
LOCALES = ROOT / "locales"
EN = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))

# Words that are the same in every language (the product name, key names on the keyboard).
ALLOWED = {"Ringbook", "Enter", "J", "K", "Twilio", "GET", "POST", "PATCH", "UTC", "X-CSRF-Token", "Content-Type",
           "Accept", "SELECT"}
LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"|\'((?:[^\'\\\n]|\\.)*)\'|`((?:[^`\\]|\\.)*)`')


def source(path):
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return re.sub(r"(?m)(?<![:\"'`\\])//.*$", "", text)


def without_expressions(text):
    """Template literals hold code in ${...}; blank it out (innermost first) so only the fixed text is left."""
    previous = None
    while previous != text:
        previous = text
        text = re.sub(r"\$\{[^{}]*\}", "\x00", text)
    return text


def literals(path):
    for match in LITERAL.finditer(without_expressions(source(path))):
        raw = match.group(1) or match.group(2) or match.group(3) or ""
        yield raw.replace("\x00", " ")


def looks_like_text(text):
    """Text for people: starts with a capital letter, or is a sentence with punctuation, not a class name or a key."""
    words = re.findall(r"[A-Za-zÀ-ÿ]{3,}", text)
    if not words or text in ALLOWED or text.startswith(("http", "ui.", "lang.", "confirm.", "/", "#", "data-")):
        return False
    if re.fullmatch(r"[a-z0-9_\- :.,/%#=\[\]\"'()]*", text) and not re.search(r"[.:?!,]( |$)", text):
        return False  # a class list, a selector, a media query, a key name
    return bool(re.match(r"[A-ZÀ-Ý]", text.strip()) or re.search(r"[.?!]( |$)", text))


def test_there_are_no_hard_coded_texts_in_the_staff_desk():
    found = {path.name: [t for t in literals(path) if looks_like_text(t)] for path in FILES}
    assert {name: texts for name, texts in found.items() if texts} == {}


def used_keys():
    keys, plurals, prefixes = set(), set(), set()
    for path in FILES:
        text = source(path)
        keys |= set(re.findall(r'\b(?:t|plural)\(\s*"(ui\.[a-z0-9_.]+)"', text))
        plurals |= set(re.findall(r'\bplural\(\s*"(ui\.[a-z0-9_.]+)"', text))
        prefixes |= set(re.findall(r'\b(?:t|plural)\(\s*`(ui\.[a-z0-9_.]+?)\$\{', text))
        prefixes |= set(re.findall(r"`(ui\.[a-z0-9_.]+\.)\$\{", text))
    return keys, plurals, prefixes


def test_every_key_the_staff_desk_asks_for_exists_in_all_three_languages():
    keys, plurals, _ = used_keys()
    for lang in ("de", "en", "es"):
        data = json.loads((LOCALES / f"{lang}.json").read_text(encoding="utf-8"))
        missing = [k for k in keys if k not in data and k not in plurals]
        missing += [f"{base}.{form}" for base in plurals for form in ("one", "other") if f"{base}.{form}" not in data]
        assert missing == [], (lang, missing)


def test_every_dynamic_key_group_is_complete():
    _, _, prefixes = used_keys()
    assert prefixes  # the checks below would pass vacuously otherwise
    for prefix in prefixes:
        assert any(k.startswith(prefix) for k in EN), prefix


def test_no_ui_text_is_left_unused():
    keys, plurals, prefixes = used_keys()
    server_side = ("ui.call_type.",)  # read by the API, not by the browser
    unused = []
    for key in EN:
        if not key.startswith("ui."):
            continue
        base = key.rsplit(".", 1)[0] if key.rsplit(".", 1)[-1] in {"one", "other"} else key
        if key in keys or base in plurals or any(key.startswith(p) for p in (*prefixes, *server_side)):
            continue
        unused.append(key)
    assert unused == []


def test_the_locale_lint_catches_a_hard_coded_text():
    assert looks_like_text("Save changes") and looks_like_text("Nothing is waiting.") and looks_like_text("Withheld")
    assert not looks_like_text("button primary") and not looks_like_text("card-body muted")
    assert not looks_like_text("(max-width: 860px)") and not looks_like_text("Ringbook")
    assert not looks_like_text("M5 4h4l2 5-2.5 1.5a11 11 0 0 0 5 5L15 13l5 2v4a2 2 0 0 1-2 2A16")
