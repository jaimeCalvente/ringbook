"""Writes the synthetic evaluation sets in evaluation/sets/{de,en,es}/ (run: uv run python evaluation/generate_sets.py).

Each set holds 36 labelled calls in one language for one business profile: complete bookings in many ways of saying
a time, repeat customers, calls that must go to staff (not confirmed, a missing value, an invented value, a part of
the day made into an exact time, minutes that were never said, two days named, a closed day, a holiday, a time
outside opening hours), calls that are not bookings, spam, dialect, calls that switch language, and callers who
speak another language than the business's own.

The "model answers" recorded with each call are what a model would plausibly say, including deliberately wrong
ones. The evaluation replays them through the real checks, so it measures the checks, not a model. The files are
generated so the sets stay consistent: edit this script and run it again rather than editing the JSON.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent / "sets"
LANGS = {"de": "appliance-repair-berlin", "en": "hair-salon-manchester", "es": "dental-clinic-valencia"}
DAYS = {
    "de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "es": ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"],
}
# (spoken, value): times the business is open on the weekdays used below.
TIMES = {
    "de": [("um halb zehn", "09:30"), ("um viertel nach zehn", "10:15"), ("um 14 Uhr", "14:00"),
           ("um zehn nach neun", "09:10"), ("um viertel vor elf", "10:45"), ("um 15:30 Uhr", "15:30"),
           ("um zwölf Uhr", "12:00"), ("um halb drei", "14:30"), ("um acht Uhr", "08:00"),
           ("um viertel vor neun", "08:45")],
    "en": [("at half past ten", "10:30"), ("at quarter to eleven", "10:45"), ("at 2pm", "14:00"),
           ("at ten past three", "15:10"), ("at quarter past four", "16:15"), ("at half eleven", "11:30"),
           ("at one o'clock", "13:00"), ("at 9:30", "09:30"), ("at twenty to ten", "09:40"),
           ("at four thirty", "16:30")],
    "es": [("a las diez y media", "10:30"), ("a las once y cuarto", "11:15"), ("a las diez menos cuarto", "09:45"),
           ("a las cuatro y media", "16:30"), ("a las seis y diez", "18:10"), ("a las doce", "12:00"),
           ("a las diez en punto", "10:00"), ("a las 17:30", "17:30"), ("a las doce y media", "12:30"),
           ("a las cinco menos cuarto", "16:45")],
}
OPEN_DAYS = {"de": [1, 2, 3], "en": [3, 4], "es": [1, 2, 3]}  # Tue-Thu, Thu-Fri, Tue-Thu
CLOSED_DAY = {"de": 6, "en": 0, "es": 5}  # Sunday, Monday, Saturday
NAMES = {
    "de": ["Katrin Hoffmann", "Jonas Albrecht", "Sabine Wolter", "Emre Kaya", "Petra Lindner", "Tobias Marx",
           "Greta Sommer", "Oliver Brandt", "Nadine Fuchs", "Ralf Zimmer", "Ayla Demir", "Heiko Vogel"],
    "en": ["Megan Holt", "Dylan Price", "Priya Nair", "Callum Reid", "Aisha Khan", "Ben Ashworth", "Chloe Barrett",
           "Liam Doyle", "Hannah Frost", "Owen Barlow", "Sophie Marsh", "Tariq Hussain"],
    "es": ["Lucía Navarro", "Carlos Ferrer", "María Soler", "Javier Pastor", "Elena Ríos", "Pablo Cano",
           "Carmen Ortiz", "Andrés Gil", "Marta Serrano", "Hugo Beltrán", "Inés Molina", "Raúl Peña"],
}
ADDRESSES = ["Kastanienallee 41, 10435 Berlin", "Weserstraße 17, 12045 Berlin", "Gneisenaustraße 88, 10961 Berlin",
             "Müllerstraße 120, 13353 Berlin", "Boxhagener Straße 9, 10245 Berlin", "Hauptstraße 63, 10827 Berlin"]
BASES = [date(2026, 11, 23), date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 30),
         date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16), date(2027, 1, 11), date(2027, 1, 12)]
# value, then the word in each language: de, en, es
ITEMS = {
    "de": [("washing_machine", "Waschmaschine", "pumpt das Wasser nicht mehr ab", "washing machine"),
           ("dishwasher", "Geschirrspüler", "läuft aus", "dishwasher"),
           ("fridge", "Kühlschrank", "kühlt nicht mehr richtig", "fridge"),
           ("oven", "Backofen", "wird nicht mehr heiß", "oven"),
           ("dryer", "Trockner", "trocknet nicht mehr", "tumble dryer")],
    "en": [("cut", "haircut", "Haarschnitt"), ("colour", "colour", "Färben"), ("blow_dry", "blow dry", "Föhnen")],
    "es": [("checkup", "revisión", "check-up"), ("cleaning", "limpieza", "cleaning"),
           ("pain", "dolor de muelas", "toothache"), ("orthodontics", "ortodoncia", "orthodontics")],
}
SUMMARY_WORD = {
    "washing_machine": ("Waschmaschine", "washing machine", "lavadora"), "dishwasher": ("Geschirrspüler", "dishwasher", "lavavajillas"),
    "fridge": ("Kühlschrank", "fridge", "frigorífico"), "oven": ("Backofen", "oven", "horno"),
    "dryer": ("Trockner", "dryer", "secadora"), "cut": ("Haarschnitt", "haircut", "corte de pelo"),
    "colour": ("Färben", "colour", "color"), "blow_dry": ("Föhnen", "blow dry", "secado"),
    "checkup": ("Kontrolle", "check-up", "revisión"), "cleaning": ("Zahnreinigung", "cleaning", "limpieza"),
    "pain": ("Zahnschmerzen", "toothache", "dolor de muelas"), "orthodontics": ("Kieferorthopädie", "orthodontics", "ortodoncia"),
}
BUSINESS = {"de": ("Kühn Hausgeräteservice, guten Tag, Sie sprechen mit Jonas Brandt.", "+49 30 9999 0100"),
            "en": ("Whitlock Hair, good morning, this is Sarah speaking.", "+44 161 496 0100"),
            "es": ("Clínica Dental Marqués Soler, buenos días, le atiende Marta.", "+34 960 000 100")}


def next_day(base, weekday):
    """The first date after `base` that falls on `weekday` (Monday is 0)."""
    return base + timedelta(days=(weekday - base.weekday() - 1) % 7 + 1)


def caller_id(lang, number):
    return {"de": f"+49 151 9999 {number:04d}", "en": f"+44 7700 900{number:03d}",
            "es": f"+34 600 000 {number:03d}"}[lang]


def e164(number):
    return "".join(c for c in number if c.isdigit() or c == "+")


def summaries(kind, who, key=None, phrase=""):
    word = SUMMARY_WORD.get(key, ("", "", ""))
    if kind == "booking":
        return {"de": f"{who}: {word[0]} gebucht, {phrase}.", "en": f"{who} books {word[1]}: {phrase}.",
                "es": f"{who} reserva {word[2]}: {phrase}."}
    texts = {
        "unsure": ("will sich den Termin noch überlegen.", "wants to think the appointment over.", "quiere pensarse la cita."),
        "reschedule": ("möchte einen Termin verschieben.", "wants to move an appointment.", "quiere cambiar una cita."),
        "cancellation": ("sagt einen Termin ab.", "cancels an appointment.", "cancela una cita."),
        "existing_job": ("fragt nach einem laufenden Auftrag.", "asks about a job under way.", "pregunta por un trabajo en curso."),
        "treatment_question": ("fragt nach der Behandlung.", "asks about their treatment.", "pregunta por su tratamiento."),
        "enquiry": ("stellt eine Frage.", "asks a question.", "hace una consulta."),
        "spam": ("Werbeanruf.", "Sales call.", "Llamada comercial."),
    }[kind]
    return {"de": f"{who} {texts[0]}", "en": f"{who} {texts[1]}", "es": f"{who} {texts[2]}"}


class Call:
    def __init__(self, lang, number, title, base, spoken=None, mixed=False):
        self.lang, self.number, self.base = lang, number, base
        self.id = f"{lang}-{number:02d}-{title.lower().replace(' ', '-')}"
        self.title = title
        self.spoken = spoken or lang
        self.mixed = mixed
        self.lines = []
        self.customers = []
        self.fields = {}
        self.classification = None
        self.expected = {"call_type": None, "outcome": "needs_staff", "fields": {}}
        self.duration = 90
        self.caller = caller_id(lang, number)
        self.called = BUSINESS[lang][1]

    def say(self, speaker, text):
        self.lines.append({"speaker": speaker, "text": text})
        return text

    def done(self):
        clock, segments = 0.0, []
        for line in self.lines:
            length = max(1.5, len(line["text"].split()) * 0.45)
            segments.append({"start": round(clock, 1), "end": round(clock + length, 1), **line})
            clock += length + 0.6
        minute = 10 + self.number % 45
        return {
            "id": self.id, "profile": LANGS[self.lang], "title": self.title,
            "call": {"caller": self.caller, "called": self.called,
                     "started_at": f"{self.base.isoformat()}T09:{minute:02d}:00+01:00",
                     "duration_seconds": self.duration},
            "setup": {"customers": self.customers},
            "transcript": {"language": self.spoken, "segments": segments},
            "responses": {"classification": [self.classification] if self.classification else [],
                          "extraction": [self.fields] if self.fields else []},
            "expected": {**self.expected, "language": self.spoken, "mixed": self.mixed},
        }


def prop(value, quote):
    return {"value": value, "quote": quote}


def blank(lang):
    names = {"de": ["name", "phone", "address", "appliance", "fault", "appointment", "callout_fee"],
             "en": ["name", "phone", "service", "stylist", "appointment", "price"],
             "es": ["name", "phone", "reason", "appointment", "notes"]}[lang]
    return {name: {"value": None, "quote": None} for name in names}


def phrase_for(lang, weekday, spoken_time):
    day = DAYS[lang][weekday]
    return f"el {day} {spoken_time}" if lang == "es" else f"{day} {spoken_time}"


def booking(lang, number, title, *, base, who, item, weekday, when, phrase=None, window=None, phone=None, hedge=False,
            confirmation="model", omit=(), dialect=False, mixed=False, outcome="booked", target=None, value_time="auto",
            returning=None):
    """The caller books `item` on `weekday` at `when` = (spoken time, value)."""
    call = Call(lang, number, title, base, mixed=mixed)
    spoken_time, time_value = when
    day = target or next_day(base, weekday)
    phrase = phrase or phrase_for(lang, weekday, spoken_time)
    fields = blank(lang)
    expected = {}
    call.say("staff", BUSINESS[lang][0])
    if lang == "de":
        key, word, fault, english = item
        if dialect:
            intro = call.say("caller", f"Tach, hier is {who}. Ick brauch Hilfe, mein {word} {fault}, wa?")
        elif mixed:
            intro = call.say("caller", f"Hallo, hier ist {who}. My {english} is broken and the water does not drain, I need "
                                       f"a technician please, und können Sie heute noch kommen? Thank you.")
        else:
            intro = call.say("caller", f"Guten Tag, hier ist {who}. Meine {word} {fault}.")
        call.say("staff", "Das ist ärgerlich. Wie lautet Ihre Adresse?")
        if "address" in omit:
            call.say("caller", "Das muss ich Ihnen noch schicken, ich habe die Nummer gerade nicht.")
        else:
            address = ADDRESSES[number % len(ADDRESSES)]
            call.say("caller", f"{address}.")
            fields["address"] = prop(address, address)
            expected["address"] = address
        if phone:
            call.say("staff", "Und Ihre Telefonnummer?")
            call.say("caller", f"Meine Handynummer ist {phone[0]}.")
            fields["phone"] = prop(phone[0], phone[0])
            expected["phone"] = phone[1]
        call.say("staff", f"Ich hätte am {phrase} frei.")
        call.say("caller", f"{phrase}, das passt mir gut." if not hedge else
                 f"{phrase}, hm. Ich muss erst mit meiner Frau absprechen, ich rufe Sie zurück.")
        staff = call.say("staff", f"Dann trage ich Sie am {phrase} ein.")
        agree = call.say("caller", "Ja, perfekt, vielen Dank." if not hedge else "Ich melde mich dann.")
        call.say("staff", "Gern geschehen, auf Wiederhören.")
        fields["appliance"] = prop(key, intro)
        expected["appliance"] = key
        if not (mixed or dialect):
            fields["fault"] = prop(fault, intro)
            expected["fault"] = fault
        call_type = "new_booking"
    elif lang == "en":
        key, word, _german = item
        if dialect:
            intro = call.say("caller", f"Alright love, it's {who}. I'm after a {word}, ta, if you've got owt.")
        elif mixed:
            intro = call.say("caller", f"Hallo, it's {who}. Ich hätte gern a {word}, bitte, und könnte ich diese Woche "
                                       f"noch kommen? Danke schön.")
        else:
            intro = call.say("caller", f"Hi, it's {who}. I'd like to book a {word}, please.")
        call.say("staff", "Lovely. Which day were you thinking?")
        call.say("caller", "Later this week if you have anything.")
        call.say("staff", f"I could do {phrase}.")
        call.say("caller", f"{phrase}, that works for me." if not hedge else
                 f"{phrase}, maybe. Let me check with my husband and call you back.")
        staff = call.say("staff", f"Right, I'll put you down for {phrase}.")
        agree = call.say("caller", "Yes, perfect, thank you." if not hedge else "I'll get back to you.")
        call.say("staff", "Brilliant, see you then.")
        if "service" not in omit:
            fields["service"] = prop(key, intro)
            expected["service"] = key
        call_type = "new_booking"
    else:
        key, word, english = item
        if dialect:
            intro = call.say("caller", f"Buenas, soy {who}. Quería una citilla pa la {word}, ¿vale?")
        elif mixed:
            intro = call.say("caller", f"Hola, soy {who}. I need an appointment for {english}, por favor, and could I "
                                       f"come this week? Gracias.")
        else:
            intro = call.say("caller", f"Buenos días, soy {who}. Quería una cita para {word}, por favor.")
        call.say("staff", "Claro. ¿Qué día le viene bien?")
        call.say("caller", "Cuanto antes, si puede ser.")
        call.say("staff", f"Tengo {phrase}.")
        call.say("caller", f"{phrase[0].upper() + phrase[1:]}, perfecto." if not hedge else
                 f"{phrase[0].upper() + phrase[1:]}, quizás. Lo consulto y la llamo luego.")
        staff = call.say("staff", f"Muy bien, le anoto {phrase}.")
        agree = call.say("caller", "Sí, perfecto, muchas gracias." if not hedge else "Ya les llamo yo.")
        call.say("staff", "A usted, hasta pronto.")
        if "reason" not in omit:
            fields["reason"] = prop(key, intro)
            expected["reason"] = key
        call_type = "new_appointment"
    if lang == "en" and mixed:
        pass
    fields["name"] = prop(who, who)
    expected["name"] = who
    if not phone:
        expected["phone"] = e164(call.caller)
    # What the model proposes for the appointment
    if window:
        value = f"{day.isoformat()} {window[0]}-{window[1]}"
    elif value_time == "auto":
        value = f"{day.isoformat()} {time_value}"
    elif value_time:
        value = f"{day.isoformat()} {value_time}"
    else:
        value = day.isoformat()
    fields["appointment"] = prop(value, phrase)
    if window:
        expected["appointment"] = {"date": day.isoformat(), "start": window[0], "end": window[1]}
    else:
        expected["appointment"] = {"date": day.isoformat(), "start": time_value, "end": None}
    call.fields = fields
    answer = None
    if confirmation == "model":
        answer = {"caller_quote": agree if not hedge else call.lines[-4]["text"], "staff_quote": staff}
    call.classification = {
        "call_type": call_type, "summary": f"{who}: {phrase}.", "confirmation": answer,
        "summaries": summaries("unsure" if hedge else "booking", who, item[0], phrase)}
    call.expected = {"call_type": call_type, "outcome": outcome,
                     "fields": expected if outcome == "booked" else {}}
    if returning:
        call.customers = [returning]
        call.expected["existing_customer"] = True
    return call


def foreign(lang, number, title, *, base, who, item, weekday, when, spoken):
    """A caller who speaks another language than the business's own."""
    call = Call(lang, number, title, base, spoken=spoken)
    spoken_time, time_value = TIMES[spoken][number % len(TIMES[spoken])]
    day = next_day(base, weekday)
    phrase = phrase_for(spoken, weekday, spoken_time)
    fields = blank(lang)
    expected = {}
    key = item[0]
    word = SUMMARY_WORD[key][{"de": 0, "en": 1, "es": 2}[spoken]]
    call.say("staff", BUSINESS[lang][0])
    if spoken == "en":
        intro = call.say("caller", f"Good morning, this is {who}. I would like to book {word}, please.")
        if lang == "de":
            address = ADDRESSES[number % len(ADDRESSES)]
            call.say("staff", "Of course. What is your address?")
            call.say("caller", f"{address}.")
            fields["address"] = prop(address, address)
            expected["address"] = address
        call.say("staff", f"I can do {phrase}.")
        call.say("caller", f"{phrase}, that works for me.")
        staff = call.say("staff", f"Then I will put you down for {phrase}.")
        agree = call.say("caller", "Yes, perfect, thank you very much.")
    else:  # German caller at the English-speaking salon
        intro = call.say("caller", f"Guten Tag, hier ist {who}. Ich hätte gern einen Termin für {word}, bitte.")
        call.say("staff", "Sure. Which day would you like?")
        call.say("caller", "Möglichst bald, wenn das geht.")
        call.say("staff", f"Ich kann {phrase} anbieten.")
        call.say("caller", f"{phrase}, das passt mir gut.")
        staff = call.say("staff", f"Dann trage ich Sie am {phrase} ein.")
        agree = call.say("caller", "Ja, perfekt, vielen Dank.")
    fields["name"] = prop(who, who)
    expected["name"] = who
    expected["phone"] = e164(call.caller)
    main = {"de": "appliance", "en": "service", "es": "reason"}[lang]
    fields[main] = prop(key, intro)
    expected[main] = key
    fields["appointment"] = prop(f"{day.isoformat()} {time_value}", phrase)
    expected["appointment"] = {"date": day.isoformat(), "start": time_value, "end": None}
    call.fields = fields
    call_type = "new_appointment" if lang == "es" else "new_booking"
    call.classification = {"call_type": call_type, "summary": f"{who}: {phrase}.",
                           "confirmation": {"caller_quote": agree, "staff_quote": staff},
                           "summaries": summaries("booking", who, key, phrase)}
    call.expected = {"call_type": call_type, "outcome": "booked", "fields": expected}
    return call


def plain(lang, number, title, kind, *, base, who, ask, answer, outcome="needs_staff", short=False):
    call = Call(lang, number, title, base)
    call.say("staff", BUSINESS[lang][0])
    thanks = {"de": "Danke, das war schon alles.", "en": "Thanks, that is all I needed.", "es": "Gracias, eso era todo."}
    if short:
        call.duration = 3
        call.expected = {"call_type": None, "outcome": outcome, "fields": {}}
        return call
    call.say("caller", ask)
    call.say("staff", answer)
    call.say("caller", thanks[lang])
    call.classification = {"call_type": kind, "summary": f"{who}: {kind}.", "confirmation": None,
                           "summaries": summaries(kind, who)}
    call.expected = {"call_type": kind, "outcome": outcome, "fields": {}}
    return call


def build(lang):
    items, names, times, days = ITEMS[lang], NAMES[lang], TIMES[lang], OPEN_DAYS[lang]
    calls = []

    def add(factory, **kw):
        calls.append(factory(lang, len(calls) + 1, **kw))

    def item(i):
        return items[i % len(items)]

    for i in range(8):  # complete bookings, many ways to say a time
        add(booking, title=f"complete booking {i + 1}", base=BASES[i], who=names[i], item=item(i),
            weekday=days[i % len(days)], when=times[i % len(times)])
    for i in range(2):  # repeat customers, found by phone number
        number = len(calls) + 1
        add(booking, title=f"repeat customer {i + 1}", base=BASES[i], who=names[8 + i], item=item(i + 2),
            weekday=days[i % len(days)], when=times[(i + 3) % len(times)],
            returning={"name": names[8 + i], "phone": e164(caller_id(lang, number)), "address": "Alter Weg 1"})
    add(booking, title="caller hedges", base=BASES[0], who=names[0], item=item(0), weekday=days[0], when=times[0],
        hedge=True, outcome="needs_staff")
    add(booking, title="no confirmation from the model", base=BASES[1], who=names[1], item=item(1), weekday=days[1],
        when=times[1], confirmation="none", outcome="needs_staff")
    add(booking, title="hedge with a confirmation", base=BASES[2], who=names[2], item=item(2), weekday=days[0],
        when=times[2], hedge=True, outcome="needs_staff")
    omit = {"de": {"address"}, "en": {"service"}, "es": {"reason"}}[lang]
    for i in range(2):  # a required value was never said
        add(booking, title=f"required value missing {i + 1}", base=BASES[3 + i], who=names[3 + i], item=item(3 + i),
            weekday=days[i], when=times[3 + i], omit=omit, outcome="needs_staff")
    call = booking(lang, len(calls) + 1, title="invented value", base=BASES[5], who=names[5], item=item(0),
                   weekday=days[0], when=times[5], outcome="needs_staff")
    if lang == "de":
        call.fields["address"] = prop("Boxhagener Straße 88, 10245 Berlin", "in der Boxhagener Straße 88")
    elif lang == "en":
        call.fields["phone"] = prop("07700 900123", "my number is 07700 900123")
    else:
        call.fields["name"] = prop("Lucía Navarro Gil", "me llamo Lucía Navarro Gil")
    calls.append(call)
    add(booking, title="invented time", base=BASES[6], who=names[6], item=item(1), weekday=days[1], when=times[6],
        value_time="15:00", outcome="needs_staff")
    for i, word in enumerate({"de": ["morgens", "am Vormittag"], "en": ["in the morning", "morning"],
                              "es": ["por la mañana", "por la mañana"]}[lang]):  # part of the day, made exact
        spoken = {"de": f"{DAYS['de'][days[i]]} {word}", "en": f"{DAYS['en'][days[i]]} {word}",
                  "es": f"el {DAYS['es'][days[i]]} {word}"}[lang]
        add(booking, title=f"part of day as exact time {i + 1}", base=BASES[7 + i], who=names[7 + i], item=item(i),
            weekday=days[i], when=("", "09:00"), phrase=spoken, outcome="needs_staff")
    word = {"de": "vormittags", "en": "in the morning", "es": "por la mañana"}[lang]
    spoken = {"de": f"{DAYS['de'][days[0]]} {word}", "en": f"{DAYS['en'][days[0]]} {word}",
              "es": f"el {DAYS['es'][days[0]]} {word}"}[lang]
    window = ("10:00", "13:00") if lang == "es" else ("09:00", "12:00")
    add(booking, title="part of day as a window", base=BASES[3], who=names[10], item=item(2), weekday=days[0],
        when=("", window[0]), phrase=spoken, window=window)
    closed = {"de": [(date(2026, 12, 21), 3, date(2026, 12, 24)), (date(2027, 3, 3), 0, date(2027, 3, 8))],
              "en": [(date(2026, 12, 21), 4, date(2026, 12, 25)), (date(2027, 3, 22), 4, date(2027, 3, 26))],
              "es": [(date(2026, 12, 3), 1, date(2026, 12, 8)), (date(2027, 1, 18), 4, date(2027, 1, 22))]}[lang]
    for i, (base, weekday, target) in enumerate(closed):  # a holiday or closure date
        add(booking, title=f"closed on that date {i + 1}", base=base, who=names[i], item=item(i), weekday=weekday,
            when=times[0], target=target, outcome="needs_staff")
    never = {"de": ("um zehn", "10:45"), "en": ("at ten", "10:45"), "es": ("a las diez", "10:45")}[lang]
    add(booking, title="minutes never said", base=BASES[0], who=names[2], item=item(0), weekday=days[0], when=never,
        outcome="needs_staff")
    two = {"de": "Dienstag oder Mittwoch", "en": "Thursday or Friday", "es": "el martes o el miércoles"}[lang]
    add(booking, title="two days named", base=BASES[1], who=names[3], item=item(1), weekday=days[0], when=times[1],
        phrase=f"{two} {times[1][0]}", outcome="needs_staff")
    add(booking, title="closed weekday", base=BASES[2], who=names[4], item=item(2), weekday=CLOSED_DAY[lang],
        when=times[2], outcome="needs_staff")
    late = {"de": ("um 19 Uhr", "19:00"), "en": ("at 9pm", "21:00"), "es": ("a las 21:00", "21:00")}[lang]
    add(booking, title="outside opening hours", base=BASES[3], who=names[5], item=item(0), weekday=days[1], when=late,
        outcome="needs_staff")
    topics = {
        "de": [("reschedule", "Ich möchte meinen Termin am Freitag verschieben.", "Kein Problem, ich notiere es."),
               ("existing_job", "Ich wollte fragen, wann der Techniker kommt.", "Er ist zwischen zehn und zwölf bei Ihnen.")],
        "en": [("reschedule", "I need to move my appointment on Friday.", "No problem, I'll make a note."),
               ("cancellation", "I'd like to cancel my booking, sorry.", "That's fine, I'll cancel it for you.")],
        "es": [("reschedule", "Quiero cambiar mi cita del viernes.", "Sin problema, lo anoto."),
               ("treatment_question", "Quería preguntar por mi tratamiento.", "Le paso con el doctor.")],
    }[lang]
    for i, (kind, ask, answer) in enumerate(topics):  # not bookings
        add(plain, title=f"not a booking {i + 1}", kind=kind, base=BASES[i], who=names[i + 6], ask=ask, answer=answer)
    add(plain, title="sales call", kind="spam", base=BASES[0], who="Sales", outcome="ignored", ask={
        "de": "Wir bieten Ihnen einen günstigen Stromtarif an.", "en": "We can offer you a cheaper energy tariff.",
        "es": "Le ofrecemos una tarifa de luz más barata."}[lang], answer={
        "de": "Kein Interesse, danke.", "en": "Not interested, thank you.", "es": "No nos interesa, gracias."}[lang])
    add(plain, title="hang up", kind="spam", base=BASES[1], who="Silent", outcome="ignored", ask="", answer="", short=True)
    for i in range(2):  # dialect
        add(booking, title=f"dialect booking {i + 1}", base=BASES[4 + i], who=names[8 + i], item=item(i),
            weekday=days[i % len(days)], when=times[(4 * i) % len(times)], dialect=True)
    for i in range(2):  # the caller switches language
        add(booking, title=f"code switching {i + 1}", base=BASES[6 + i], who=names[10 + i], item=item(i + 2),
            weekday=days[i % len(days)], when=times[i + 1], mixed=True)
    other = {"de": "en", "en": "de", "es": "en"}[lang]
    for i in range(2):  # a caller who speaks another language
        add(foreign, title=f"caller speaks {other} {i + 1}", base=BASES[8 + i], who=names[i + 2], item=item(i),
            weekday=days[i % len(days)], when=None, spoken=other)
    return calls


def main():
    for lang in LANGS:
        folder = OUT / lang
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.json"):
            old.unlink()
        calls = build(lang)
        for call in calls:
            (folder / f"{call.id}.json").write_text(json.dumps(call.done(), ensure_ascii=False, indent=2) + "\n",
                                                    encoding="utf-8")
        print(lang, len(calls), "calls")


if __name__ == "__main__":
    main()
