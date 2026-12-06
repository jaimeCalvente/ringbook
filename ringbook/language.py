"""Which language a call was in, from what was said.

The speech model reports a language for the whole recording, but a call that switches ("Ich hätte gern a haircut,
bitte") needs more: the words of each turn are counted against short lists of common words in German, English and
Spanish. The call's language is the one the caller speaks most; a second language that makes up a real share of
the words marks the call as mixed. Words that mean something in two of the languages (in, an, was, me, no, es)
are left out of the lists.
"""
from __future__ import annotations

import re

WORDS = {
    "de": """
        der die das den dem des ein eine einen einem einer und ist sind nicht ich sie wir ihr ihre ihnen uns
        mir mich mein meine meiner mit für auf im zu von bitte danke guten tag hallo morgen abend ja nein
        auch noch aber wie wann wo kann könnte möchte möchten würde habe haben hat bin war wird dann oder
        bei nach um aus wäre heute gern gerne passt geht klar genau leider schon sehr viel vielen dank
        termin uhr wollte brauche
    """.split(),  # noqa: SIM905 (a word list reads better as text)
    "en": """
        the and are were you he she it they this that have has had can could would will please thank thanks
        hello hi yes also but how what when where do does did us them be been my your our their i'd i'm it's
        of for on at with morning afternoon evening today tomorrow good fine great sorry just like need want
        booked appointment o'clock cheers lovely is to not if so
    """.split(),  # noqa: SIM905 (a word list reads better as text)
    "es": """
        el la los las un una unos unas y no yo usted ustedes que del con por para mi mis su sus nos te se lo
        le les muy bien hola gracias favor buenos buenas días tardes noches sí quiero quería querría puedo
        puede podría tengo tiene tenemos está están estoy era fue cita hora también pero como cuando donde
        qué cuál mañana perfecto vale claro entonces ahora esta este eso tarde llamo llamar necesito
    """.split(),  # noqa: SIM905 (a word list reads better as text)
}
# A word on two lists would count twice for the wrong language.
SHARED = set()
for first, first_words in WORDS.items():
    for second, second_words in WORDS.items():
        if first < second:
            SHARED |= set(first_words) & set(second_words)
LISTS = {lang: {w for w in words if w not in SHARED} for lang, words in WORDS.items()}
for _words in LISTS.values():
    _words.discard("no")
    _words.discard("me")
LISTS["es"].discard("mañana")  # "mañana" is also tomorrow and morning; "morgen" is also tomorrow in German
LISTS["de"].discard("morgen")
LISTS["de"].discard("abend")

MIN_WORDS = 3  # fewer known words than this say nothing
SECOND_SHARE = 0.2  # a second language this large makes the call mixed
NAMES = {"german": "de", "deutsch": "de", "de": "de", "english": "en", "en": "en", "spanish": "es",
         "español": "es", "castilian": "es", "es": "es"}


def tokens(text):
    return re.findall(r"[\w']+", (text or "").casefold())


def count(texts):
    """Words of each language in some texts."""
    hits = dict.fromkeys(LISTS, 0)
    for text in texts:
        for word in tokens(text):
            for lang, words in LISTS.items():
                if word in words:
                    hits[lang] += 1
    return hits


def detect(segments, fallback=None):
    """{"language", "languages", "mixed", "shares"} for a transcript's segments.

    The caller's own turns decide (turns without a speaker count too); when they hold too few known words
    the whole call is used. fallback is what to report when nothing can be told (the speech model's own guess).
    """
    own = [s["text"] for s in segments if s.get("speaker") in {"caller", "unknown", None}]
    hits = count(own)
    if sum(hits.values()) < MIN_WORDS:
        hits = count(s["text"] for s in segments)
    total = sum(hits.values())
    fallback = NAMES.get((fallback or "").casefold())
    if total < MIN_WORDS:
        return {"language": fallback, "languages": [fallback] if fallback else [], "mixed": False, "shares": {}}
    ranked = sorted(hits, key=lambda lang: -hits[lang])
    shares = {lang: round(hits[lang] / total, 2) for lang in ranked if hits[lang]}
    seen = [lang for lang in ranked if hits[lang] >= MIN_WORDS and hits[lang] / total >= SECOND_SHARE] or ranked[:1]
    return {"language": ranked[0], "languages": seen, "mixed": len(seen) > 1, "shares": shares}
