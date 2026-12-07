// The right-hand pane: one call with its decision, recording, transcript and booking details.

import { api, ApiError } from "./api.js";
import { append, avatar, clear, day, duration, formatValue, h, maskDisplay, when, windowText } from "./dom.js";
import { icon } from "./icons.js";
import { languageName, plural, t } from "./i18n.js";

const cap = (text) => (text ? text.charAt(0).toUpperCase() + text.slice(1) : "");

function maskNumber(number) {
  if (!number) return t("ui.number.withheld");
  const digits = number.replace(/\D/g, "");
  return maskDisplay(`${number.startsWith("+") ? "+" : ""}${digits.slice(0, 2)}${"*".repeat(Math.max(1, digits.length - 4))}${digits.slice(-2)}`);
}

const sourceName = (source) => {
  const key = `ui.source.${source}`;
  const text = t(key);
  return text === key ? source : text;
};

// One clear sentence about what stops the booking, or what happened instead.
function banner(call) {
  const infos = call.reason_info || [];
  const first = infos[0] || { kind: "other", text: "", params: {}, kinds: {} };
  const p = first.params;
  const rest = (call.reasons || []).slice(1);
  let kind = "warn";
  let title = first.text;
  let text = "";
  if (call.state === "booked") {
    kind = "ok";
    const slot = call.booking ? windowText({
      date: call.booking.starts_at.slice(0, 10),
      start: call.booking.starts_at.slice(11, 16) || null,
      end: call.booking.ends_at ? call.booking.ends_at.slice(11, 16) : null,
    }) : "";
    title = slot ? t("ui.banner.booked_for", { when: slot }) : t("ui.state.booked");
    text = call.booked_by === "ringbook" ? t("ui.banner.booked_auto") : t("ui.banner.booked_by", { name: call.booked_by });
  } else if (call.state === "ignored") {
    kind = "quiet";
    title = t("ui.banner.ignored", { reason: first.text });
    text = t("ui.banner.ignored_text");
  } else if (call.state === "failed") {
    kind = "bad";
    title = t("ui.banner.failed");
    text = call.last_error || first.text;
  } else if (call.state !== "needs_staff") {
    kind = "quiet";
    title = t("ui.banner.processing");
    text = t("ui.banner.processing_text");
  } else if (call.resolution) {
    kind = "quiet";
    title = t("ui.banner.resolved", { resolution: t(`ui.resolution.${call.resolution}`), name: call.resolved_by });
    text = first.text;
  } else if (call.escalation) {
    // Escalated to the on-call engineer: every reason is listed, the escalation ones first.
    kind = "bad";
    title = t("ui.banner.escalation_title");
    text = call.escalation.taken_by
      ? t("ui.banner.escalation_taken", { name: call.escalation.taken_by, when: when(call.escalation.taken_at) })
      : t("ui.banner.escalation_text");
    return h("div", { class: "banner bad escalation", role: "alert" },
      icon("alert"),
      h("div", {}, h("b", {}, title), h("span", {}, text), h("ul", {}, (call.reasons || []).map((r) => h("li", {}, r)))));
  } else if (first.kind === "missing") {
    title = t("ui.banner.missing_title", { field: p.field });
    text = t("ui.banner.missing_text");
  } else if (first.kind === "rejected") {
    title = t("ui.banner.rejected_title", { field: p.field });
    text = t("ui.banner.rejected_text", { why: cap(p.why) });
  } else if (first.kind.startsWith("confirm.")) {
    title = t("ui.banner.not_confirmed");
    const why = first.text.split(": ").slice(1).join(": ");
    text = why ? t("ui.banner.not_confirmed_why", { why: cap(why) }) : t("ui.banner.not_confirmed_none");
  } else if (first.kind === "for_staff") {
    title = t("ui.banner.for_staff_title", { type: p.type });
    text = t("ui.banner.for_staff_text");
  } else if (first.kind === "no_type") {
    title = t("ui.banner.no_type_title");
    text = t("ui.banner.for_staff_text");
  } else if (first.kind === "follow_up") {
    title = t("ui.banner.follow_up_title", { type: p.type });
    text = t("ui.banner.follow_up_text");
  } else if (first.kind.startsWith("missed") || first.kind === "voicemail_callback") {
    text = t("ui.banner.callback_text");
  } else if (first.kind === "objected" || first.kind === "declined_silent") {
    title = t("ui.banner.objected_title");
    text = t("ui.banner.objected_text");
  }
  const symbol = kind === "ok" ? "check" : "alert";
  return h("div", { class: `banner${kind === "warn" ? "" : ` ${kind}`}`, role: kind === "warn" || kind === "bad" ? "alert" : "status" },
    icon(symbol),
    h("div", {}, h("b", {}, title), text ? h("span", {}, text) : null,
      rest.length && call.state === "needs_staff" && !call.resolution ? h("ul", {}, rest.map((r) => h("li", {}, r))) : null));
}

function fieldName(field) {
  return field.label || field.name;
}

function fieldInput(field) {
  if (field.type === "choice") {
    return h("select", { "data-name": field.name, "aria-label": fieldName(field) },
      h("option", { value: "" }, t("ui.detail.choose")),
      field.options.map((o) => h("option", { value: o.value, selected: o.value === field.value }, o.label)));
  }
  let text = field.value ?? "";
  if (field.type === "date_window" && field.value && typeof field.value === "object") {
    text = [field.value.date, [field.value.start, field.value.end].filter(Boolean).join("-")].filter(Boolean).join(" ");
  }
  return h("input", {
    "data-name": field.name,
    "data-initial": String(text),
    value: text,
    "aria-label": fieldName(field),
    placeholder: field.type === "date_window" ? t("ui.detail.date_placeholder") : "",
  });
}

function highlight(name) {
  for (const mark of document.querySelectorAll("mark[data-fields]")) {
    mark.classList.toggle("active", mark.dataset.fields.split(" ").includes(name));
  }
  for (const row of document.querySelectorAll(".field[data-field]")) row.classList.toggle("active", row.dataset.field === name);
}

function turnsView(transcript, numbers, names) {
  const byTurn = new Map();
  for (const mark of transcript.highlights) {
    if (!byTurn.has(mark.segment)) byTurn.set(mark.segment, []);
    byTurn.get(mark.segment).push(mark);
  }
  return h("div", { class: "turns" }, transcript.segments.map((segment, index) => {
    // Two fields can quote the same words; they share one mark and both numbers.
    const spans = new Map();
    for (const mark of byTurn.get(index) || []) {
      const key = `${mark.start}:${mark.end}`;
      if (!spans.has(key)) spans.set(key, { ...mark, fields: [] });
      spans.get(key).fields.push(mark.field);
      spans.get(key).accepted &&= mark.accepted;
    }
    const text = h("span");
    let at = 0;
    for (const mark of [...spans.values()].sort((a, b) => a.start - b.start)) {
      if (mark.start < at) continue;
      append(text, segment.text.slice(at, mark.start));
      const tags = mark.fields.map((f) => (f === "confirmation" ? t("ui.turn.agreed") : String(numbers.get(f) || ""))).join(",");
      const element = h("mark", {
        class: mark.accepted ? "" : "rejected",
        "data-fields": mark.fields.join(" "),
        title: mark.fields.map((f) => (f === "confirmation" ? t("ui.turn.quoted_agreement")
          : t("ui.turn.quoted_for", { field: names.get(f) || f }))).join(", "),
      }, segment.text.slice(mark.start, mark.end), h("sup", {}, tags));
      element.addEventListener("click", () => highlight(mark.fields[0]));
      append(text, element);
      at = mark.end;
    }
    append(text, segment.text.slice(at));
    const who = segment.speaker === "caller" ? t("ui.speaker.caller") : segment.speaker === "staff" ? t("ui.speaker.staff")
      : t("ui.speaker.unknown");
    return h("div", { class: `turn ${segment.speaker}` },
      h("span", { class: "at" }, duration(segment.start)), h("span", { class: "who" }, who), text);
  }));
}

function callStrip(call) {
  const total = Math.max(call.duration_seconds, ...call.turns.map((turn) => turn.end || 0), 1);
  const bar = h("div", { class: "strip-bar", role: "img", "aria-label": t("ui.strip.label") });
  let at = 0;
  for (const turn of call.turns) {
    const start = Math.max(turn.start || 0, at);
    const end = Math.max(start, Math.min(total, turn.end || start));
    if (start > at) {
      const gap = h("i", { class: "gap" });
      gap.style.flex = String(start - at);
      bar.append(gap);
    }
    const who = t(`ui.speaker.${["caller", "staff"].includes(turn.speaker) ? turn.speaker : "unknown"}`);
    const piece = h("i", { class: turn.speaker, title: t("ui.strip.turn", { who, start: duration(start), end: duration(end) }) });
    piece.style.flex = String(Math.max(0.2, end - start));
    bar.append(piece);
    at = end;
  }
  if (at < total) {
    const rest = h("i", { class: "gap" });
    rest.style.flex = String(total - at);
    bar.append(rest);
  }
  const labelled = call.turns.some((turn) => turn.speaker === "caller" || turn.speaker === "staff");
  return h("div", { class: "call-strip" }, bar,
    h("div", { class: "strip-meta" },
      labelled ? [h("span", { class: "key caller" }, t("ui.speaker.caller")), h("span", { class: "key" }, t("ui.speaker.staff"))]
        : h("span", { class: "key" }, t("ui.strip.unseparated")),
      h("span", { class: "total" }, duration(call.duration_seconds))));
}

function player(call) {
  const button = h("button", { type: "button", class: "play", "aria-label": t("ui.player.play") }, icon("play"));
  const wave = h("div", { class: "wave idle", title: t("ui.player.wave_hint") });
  const time = h("small", {}, `0:00 / ${duration(call.duration_seconds)}`);
  let audio = null;
  let bars = [];

  function progress() {
    if (!audio) return;
    const share = audio.duration ? audio.currentTime / audio.duration : 0;
    bars.forEach((bar, i) => bar.classList.toggle("played", i / bars.length < share));
    time.textContent = `${duration(audio.currentTime)} / ${duration(audio.duration || call.duration_seconds)}`;
  }

  async function load() {
    const response = await fetch(`/api/calls/${call.id}/audio`, { credentials: "same-origin" });
    if (!response.ok) throw new Error(t("ui.player.load_failed"));
    const data = await response.arrayBuffer();
    audio = new Audio(URL.createObjectURL(new Blob([data])));
    audio.addEventListener("timeupdate", progress);
    audio.addEventListener("ended", () => {
      button.classList.remove("playing");
      clear(button).append(icon("play"));
    });
    // The waveform is drawn from the decoded audio itself: the loudest sample in each slice.
    try {
      const context = new AudioContext();
      const decoded = await context.decodeAudioData(data.slice(0));
      const samples = decoded.getChannelData(0);
      const count = Math.max(32, Math.min(120, Math.floor(wave.clientWidth / 5)));
      const size = Math.floor(samples.length / count) || 1;
      const peaks = [];
      for (let i = 0; i < count; i++) {
        let peak = 0;
        for (let j = i * size; j < Math.min(samples.length, (i + 1) * size); j++) peak = Math.max(peak, Math.abs(samples[j]));
        peaks.push(peak);
      }
      const loudest = Math.max(...peaks, 0.001);
      clear(wave);
      wave.classList.remove("idle");
      bars = peaks.map((peak) => {
        const bar = h("i");
        bar.style.height = `${Math.max(3, Math.round((peak / loudest) * 30))}px`;
        return bar;
      });
      append(wave, bars);
      context.close();
    } catch {
      wave.title = t("ui.player.no_wave");
    }
  }

  button.addEventListener("click", async () => {
    try {
      if (!audio) await load();
      if (audio.paused) {
        await audio.play();
        button.classList.add("playing");
        clear(button).append(icon("pause"));
      } else {
        audio.pause();
        button.classList.remove("playing");
        clear(button).append(icon("play"));
      }
    } catch (error) {
      time.textContent = error.message;
    }
  });
  wave.addEventListener("click", (event) => {
    if (!audio || !audio.duration) return;
    const box = wave.getBoundingClientRect();
    audio.currentTime = ((event.clientX - box.left) / box.width) * audio.duration;
    progress();
  });
  return h("div", { class: "player" }, button, wave, time);
}

function processing(call) {
  const lines = [];
  const step = (symbol, text, tone = "") => lines.push(h("div", {}, icon(symbol, tone), h("span", {}, text)));
  const models = call.models;
  const hosts = models.hosts_in_use.length
    ? t("ui.processing.hosts", { hosts: models.hosts_in_use.join(", ") }) : t("ui.processing.no_hosts");
  step("check", t("ui.processing.received", { when: when(call.started_at), source: sourceName(call.source) }));
  const reached = (state) => call.timeline.some((event) => event.state === state);
  if (reached("transcribed")) step("check", t("ui.processing.transcribed", { model: models.speech }));
  if (call.call_type && (call.call_type !== "callback" || reached("transcribed"))) {
    step("check", t("ui.processing.classified", { type: call.call_type_label, model: models.llm }));
  }
  if (reached("transcribed")) step(models.hosts_in_use.length ? "globe" : "lock", hosts);
  const checked = call.fields.filter((f) => f.required || f.status === "accepted" || f.status === "rejected");
  if (call.fields.some((f) => f.status !== "not_extracted")) {
    const ok = checked.filter((f) => f.status === "accepted").length;
    step(ok === checked.length ? "check" : "alert", t("ui.processing.matched", { ok, total: checked.length }),
      ok === checked.length ? "" : "warn");
  }
  if (call.state === "booked") {
    const last = call.timeline.at(-1);
    step("check", `${t("ui.processing.booked")}${last ? `, ${when(last.at)}` : ""}`);
  }
  const now = Date.now();
  const started = Date.parse(call.started_at);
  if (call.has_audio) {
    const hours = Math.max(0, Math.ceil((started + call.retention.audio_hours * 3600000 - now) / 3600000));
    step("check", hours > 0 ? t("ui.processing.audio_in", { n: hours }) : t("ui.processing.audio_due"));
  } else if (call.audio_deleted_at) {
    step("check", t("ui.processing.audio_deleted", { day: day(call.audio_deleted_at) }));
  } else {
    step("minus", t("ui.processing.no_recording"), "none");
  }
  if (call.has_transcript) {
    const days = Math.max(0, Math.ceil((started + call.retention.transcript_days * 86400000 - now) / 86400000));
    step("check", plural("ui.processing.transcript_in", days));
  } else if (call.transcript_deleted_at) {
    step("check", t("ui.processing.transcript_deleted", { day: day(call.transcript_deleted_at) }));
  }
  if (call.recording_basis) step("check", t("ui.processing.basis", { basis: call.recording_basis }));
  for (const alert of call.on_call_alerts || []) {
    const sent = alert.status === "sent";
    const values = { kind: t(`ui.on_call.${alert.kind}`), channel: t(`ui.channel.${alert.channel}`), when: when(alert.at) };
    step(sent ? "check" : "alert", sent ? t("ui.processing.on_call_sent", values) : t("ui.processing.on_call_failed", values),
      sent ? "" : "warn");
  }
  return h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.processing.title")), h("div", { class: "steps" }, lines));
}

export async function renderDetail(pane, context, id, { back, changed }) {
  clear(pane);
  let call;
  try {
    call = await api(`/api/calls/${encodeURIComponent(id)}`);
  } catch (error) {
    pane.append(h("div", { class: "detail-body" }, h("p", { class: "notice" }, error.message)));
    return;
  }
  const numbers = new Map(call.fields.map((f, i) => [f.name, i + 1]));
  const names = new Map(call.fields.map((f) => [f.name, fieldName(f)]));
  const message = h("p", { class: "notice hidden", role: "alert" });
  const say = (text, ok = false) => {
    message.textContent = text;
    message.classList.toggle("ok", ok);
    message.classList.remove("hidden");
  };

  // Header
  let shown = false;
  const number = h("span", {}, maskNumber(call.caller));
  const reveal = call.caller ? h("button", { type: "button", class: "reveal" }, t("ui.detail.show")) : null;
  reveal?.addEventListener("click", () => {
    shown = !shown;
    number.textContent = shown ? (call.caller_display || call.caller) : maskNumber(call.caller);
    reveal.textContent = shown ? t("ui.detail.hide") : t("ui.detail.show");
  });
  const backButton = h("button", { type: "button", class: "back", "aria-label": t("ui.detail.back") }, icon("back"));
  backButton.addEventListener("click", back);

  const actions = h("div", { class: "actions" });
  const fieldsCard = h("div", { class: "card" });

  async function pendingChanges() {
    const changes = {};
    for (const input of fieldsCard.querySelectorAll("[data-name]")) {
      const field = call.fields.find((f) => f.name === input.dataset.name);
      const before = input.tagName === "SELECT" ? field.value ?? "" : input.dataset.initial ?? "";
      if (input.value !== String(before)) changes[field.name] = input.value || null;
    }
    return changes;
  }

  async function save({ quiet = false } = {}) {
    const changes = await pendingChanges();
    if (!Object.keys(changes).length) return true;
    try {
      await api(`/api/calls/${call.id}/fields`, { method: "PATCH", body: { fields: changes } });
      if (!quiet) await changed();
      return true;
    } catch (error) {
      say(error instanceof ApiError ? error.message : t("ui.detail.saving_failed"));
      return false;
    }
  }

  async function act(path, body) {
    try {
      await api(`/api/calls/${call.id}/${path}`, { method: "POST", body });
      await changed();
    } catch (error) {
      say(error instanceof ApiError ? error.message : t("ui.detail.action_failed"));
    }
  }

  if (call.state === "needs_staff" && !call.resolution) {
    const dismiss = h("button", { type: "button", class: "button" }, t("ui.detail.dismiss"));
    dismiss.addEventListener("click", () => act("resolve", { resolution: "dismissed" }));
    const handled = h("button", { type: "button", class: "button" }, t("ui.detail.mark_handled"));
    handled.addEventListener("click", () => act("resolve", { resolution: "handled" }));
    actions.append(dismiss, handled);
  }
  if (call.can_take) {
    const take = h("button", { type: "button", class: "button primary" }, icon("check"), t("ui.detail.take"));
    take.addEventListener("click", () => act("take"));
    actions.append(take);
  }
  if (call.can_book) {
    const book = h("button", { type: "button", class: "button primary" }, icon("calendar"), t("ui.detail.create_booking"));
    book.addEventListener("click", async () => {
      if (await save({ quiet: true })) await act("book");
    });
    actions.append(book);
  }
  if (call.state === "failed") {
    const retry = h("button", { type: "button", class: "button primary" }, icon("refresh"), t("ui.detail.retry"));
    retry.addEventListener("click", () => act("retry"));
    actions.append(retry);
  }
  if (call.state === "booked") {
    actions.append(h("a", { href: "/bookings", "data-link": true, class: "button" }, icon("calendar"), t("ui.detail.open_booking")));
  }

  const head = h("header", { class: "detail-head" },
    backButton,
    avatar(call.name, call.caller || call.id, "avatar large"),
    h("div", { class: "title" },
      h("h2", {}, call.name || maskNumber(call.caller)),
      h("p", { class: "sub" },
        h("span", {}, number, reveal ? " " : null, reveal),
        h("span", {}, when(call.started_at)),
        h("span", {}, duration(call.duration_seconds)),
        h("span", {}, call.call_type_label || t("ui.detail.not_classified")),
        call.language ? h("span", { title: t("ui.detail.language_title") },
          call.languages_seen.length > 1 ? call.languages_seen.map(languageName).join(" + ") : languageName(call.language)) : null)),
    actions);

  // Booking details
  const extracted = call.fields.some((f) => f.status !== "not_extracted");
  const relevant = call.call_type && (extracted || call.can_book);
  function drawFields() {
    const counted = call.fields.filter((f) => f.required || f.status === "accepted" || f.status === "rejected");
    const ok = counted.filter((f) => f.status === "accepted").length;
    const rows = call.fields.map((field) => {
      const needsInput = call.can_edit && field.status !== "accepted" && (field.required || field.status === "rejected");
      const warn = field.required && field.status !== "accepted";
      const state = field.status === "accepted" ? icon("check", "state ok") : warn ? icon("alert", "state warn") : icon("minus", "state none");
      const source = field.source === "caller_id" ? `, ${t("ui.detail.from_caller_id")}`
        : field.source === "staff" ? `, ${t("ui.detail.by_staff")}` : "";
      const name = h("span", { class: "name" }, `${fieldName(field)}${source}`,
        field.required ? null : h("em", {}, t("ui.detail.optional")));
      let value;
      if (needsInput) {
        value = fieldInput(field);
      } else if (field.status === "accepted") {
        value = h("span", { class: "value" }, formatValue(field, field.value));
        if (call.can_edit) {
          const edit = h("button", { type: "button", class: "edit" }, t("ui.detail.edit"));
          edit.addEventListener("click", () => value.replaceWith(fieldInput(field)));
          value.append(edit);
        }
      } else {
        value = h("span", { class: "value muted" }, field.status === "missing" ? t("ui.detail.not_said")
          : field.status === "rejected" ? t("ui.detail.left_blank") : t("ui.detail.not_extracted"));
      }
      let note = null;
      if (field.status === "rejected") note = t("ui.detail.not_accepted", { reason: field.reason });
      else if (field.status === "missing" && field.required) note = t("ui.detail.not_said_on_call");
      const row = h("div", { class: `field${warn ? " warn" : ""}`, "data-field": field.name },
        state, name, value, h("span", { class: "heard" }, note || ""));
      row.addEventListener("mouseenter", () => highlight(field.name));
      return row;
    });
    const title = call.can_book || call.state === "booked" ? t("ui.detail.booking_details") : t("ui.detail.details");
    append(fieldsCard, h("div", { class: "card-head" }, title,
      h("span", { class: "aside" }, t("ui.detail.checked_count", { ok, total: counted.length }))), rows);
    if (call.can_edit) {
      const saveButton = h("button", { type: "button", class: "button small" }, t("ui.detail.save"));
      saveButton.addEventListener("click", async () => {
        if (!Object.keys(await pendingChanges()).length) return say(t("ui.detail.nothing_changed"), true);
        await save();
      });
      append(fieldsCard, h("div", { class: "card-foot" }, saveButton, t("ui.detail.saved_note")));
    }
  }
  if (relevant && extracted) {
    drawFields();
  } else if (relevant) {
    const add = h("button", { type: "button", class: "button small" }, t("ui.detail.add_details"));
    add.addEventListener("click", () => {
      clear(fieldsCard);
      drawFields();
      fieldsCard.querySelector("input, select")?.focus();
    });
    append(fieldsCard, h("div", { class: "card-head" }, t("ui.detail.booking_details"), add),
      h("p", { class: "card-body muted" }, t("ui.detail.nothing_collected", { type: call.call_type_label })));
  }

  // Recording and transcript
  const transcriptBody = h("div");
  const showButton = call.has_transcript
    ? h("button", { type: "button", class: "button small", title: t("ui.detail.transcript_audited") },
      icon("eye"), t("ui.detail.show_transcript"))
    : null;
  async function openTranscript() {
    const transcript = await api(`/api/calls/${call.id}/transcript`);
    clear(transcriptBody).append(turnsView(transcript, numbers, names));
    showButton.remove();
    for (const [name, quote] of Object.entries(transcript.quotes)) {
      const row = fieldsCard.querySelector(`.field[data-field="${name}"] .heard`);
      if (row) row.textContent = `${t("ui.detail.heard", { quote })}${row.textContent ? `. ${row.textContent}` : ""}`;
    }
  }
  showButton?.addEventListener("click", () => openTranscript().catch((e) => say(e.message)));
  if (call.has_transcript) {
    transcriptBody.append(h("div", { class: "reveal-note" }, t("ui.detail.transcript_closed")));
  } else if (call.transcript_deleted_at) {
    transcriptBody.append(h("div", { class: "reveal-note" },
      t("ui.detail.transcript_deleted", { day: day(call.transcript_deleted_at), days: call.retention.transcript_days })));
  }
  let recording = null;
  if (call.has_audio) {
    recording = player(call);
  } else if (call.turns.length) {
    const why = call.audio_deleted_at
      ? t("ui.detail.audio_deleted", { day: day(call.audio_deleted_at), hours: call.retention.audio_hours })
      : call.source === "sample" ? t("ui.detail.no_audio_sample") : t("ui.detail.no_audio");
    recording = h("div", {}, callStrip(call), h("p", { class: "strip-note" }, `${why} ${t("ui.detail.strip_note")}`));
  }
  // What was said, in the staff member's language, when the call was in another one.
  const summary = call.summary
    ? h("div", { class: "summary" }, h("p", {}, call.summary),
      call.summary_translated ? h("small", { class: "muted" }, t("ui.detail.summary_translated")) : null)
    : null;
  const recordingCard = recording || call.has_transcript || call.transcript_deleted_at
    ? h("div", { class: "card" },
      h("div", { class: "card-head" }, call.has_audio ? t("ui.detail.recording") : t("ui.detail.call"), showButton),
      summary, recording, transcriptBody)
    : null;

  pane.append(head, h("div", { class: "detail-body" },
    h("div", { class: "stack" }, message, banner(call), recordingCard),
    h("div", { class: "stack" }, relevant ? fieldsCard : null, processing(call))));
  pane.scrollTop = 0;
}
