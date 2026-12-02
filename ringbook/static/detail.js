// The right-hand pane: one call with its decision, recording, transcript and booking details.

import { api, ApiError } from "./api.js";
import { append, avatar, clear, day, duration, formatValue, h, label, lower, maskDisplay, when, windowText } from "./dom.js";
import { icon } from "./icons.js";

const SOURCES = { twilio: "Twilio", upload: "phone system upload", folder: "watched folder", sample: "sample call" };

function maskNumber(number) {
  if (!number) return "Withheld";
  const digits = number.replace(/\D/g, "");
  return maskDisplay(`${number.startsWith("+") ? "+" : ""}${digits.slice(0, 2)}${"*".repeat(Math.max(1, digits.length - 4))}${digits.slice(-2)}`);
}

// One clear sentence about what stops the booking, or what happened instead.
function banner(call) {
  const reasons = call.reasons || [];
  const first = reasons[0] || "";
  const rest = reasons.slice(1);
  let kind = "warn";
  let title = first;
  let text = "";
  if (call.state === "booked") {
    kind = "ok";
    const slot = call.booking ? windowText({
      date: call.booking.starts_at.slice(0, 10),
      start: call.booking.starts_at.slice(11, 16) || null,
      end: call.booking.ends_at ? call.booking.ends_at.slice(11, 16) : null,
    }) : "";
    title = slot ? `Booked for ${slot}` : "Booked";
    text = call.booked_by === "ringbook"
      ? "Every required detail was found in the call, and the booking was read back from the job board."
      : `Booked by ${call.booked_by} with the details on the right.`;
  } else if (call.state === "ignored") {
    kind = "quiet";
    title = `Ignored: ${first.charAt(0).toLowerCase()}${first.slice(1)}`;
    text = "Only the time, length and number are kept. Any recording and transcript were deleted straight away.";
  } else if (call.state === "failed") {
    kind = "bad";
    title = "Processing failed";
    text = call.last_error || first;
  } else if (call.state !== "needs_staff") {
    kind = "quiet";
    title = "Being processed";
    text = "This call is still moving through the pipeline.";
  } else if (call.resolution) {
    kind = "quiet";
    title = `${label(call.resolution)} by ${call.resolved_by}`;
    text = first;
  } else if (/ missing$/.test(first)) {
    title = `${first.replace(/ missing$/, "")} is missing before this can be booked`;
    text = "It was not said on the call. Fill it in under Booking details, or ring the caller back.";
  } else if (/ rejected: /.test(first)) {
    const [field, why] = first.split(" rejected: ");
    title = `${field} could not be checked against the call`;
    text = `${why.charAt(0).toUpperCase()}${why.slice(1)}. Correct it under Booking details, or ring the caller back.`;
  } else if (first.startsWith("Booking not explicitly confirmed")) {
    title = "The appointment was not confirmed on the call";
    const why = first.split(": ")[1];
    text = why ? `${why.charAt(0).toUpperCase()}${why.slice(1)}. Ring the caller to confirm before booking.`
      : "Neither side clearly agreed to a time. Ring the caller to confirm before booking.";
  } else if (first.includes("for staff to handle")) {
    title = `${first.split(",")[0]}: no booking was made`;
    text = "Handle it in your diary or with the customer, then mark it handled.";
  } else if (first.includes("does not book from calls")) {
    title = first.replace(" (this business does not book from calls)", "");
    text = "This business does not book from calls. Pass it to the right person, then mark it handled.";
  } else {
    text = "";
  }
  const symbol = kind === "ok" ? "check" : "alert";
  return h("div", { class: `banner${kind === "warn" ? "" : ` ${kind}`}`, role: kind === "warn" || kind === "bad" ? "alert" : "status" },
    icon(symbol),
    h("div", {}, h("b", {}, title), text ? h("span", {}, text) : null,
      rest.length && call.state === "needs_staff" && !call.resolution ? h("ul", {}, rest.map((r) => h("li", {}, r))) : null));
}

function fieldInput(field) {
  if (field.type === "choice") {
    return h("select", { "data-name": field.name, "aria-label": label(field.name) },
      h("option", { value: "" }, "Choose"),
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
    "aria-label": label(field.name),
    placeholder: field.type === "date_window" ? "YYYY-MM-DD HH:MM" : "",
  });
}

function highlight(name) {
  for (const mark of document.querySelectorAll("mark[data-fields]")) {
    mark.classList.toggle("active", mark.dataset.fields.split(" ").includes(name));
  }
  for (const row of document.querySelectorAll(".field[data-field]")) row.classList.toggle("active", row.dataset.field === name);
}

function turnsView(transcript, numbers) {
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
      const tags = mark.fields.map((f) => (f === "confirmation" ? "agreed" : String(numbers.get(f) || ""))).join(",");
      const element = h("mark", {
        class: mark.accepted ? "" : "rejected",
        "data-fields": mark.fields.join(" "),
        title: mark.fields.map((f) => (f === "confirmation" ? "Quoted as the agreement" : `Quoted for ${lower(f)}`)).join(", "),
      }, segment.text.slice(mark.start, mark.end), h("sup", {}, tags));
      element.addEventListener("click", () => highlight(mark.fields[0]));
      append(text, element);
      at = mark.end;
    }
    append(text, segment.text.slice(at));
    const who = segment.speaker === "caller" ? "Caller" : segment.speaker === "staff" ? "Staff" : "Speaker";
    return h("div", { class: `turn ${segment.speaker}` },
      h("span", { class: "at" }, duration(segment.start)), h("span", { class: "who" }, who), text);
  }));
}

function callStrip(call) {
  const total = Math.max(call.duration_seconds, ...call.turns.map((t) => t.end || 0), 1);
  const bar = h("div", { class: "strip-bar", role: "img", "aria-label": "Who spoke when during the call" });
  let at = 0;
  for (const turn of call.turns) {
    const start = Math.max(turn.start || 0, at);
    const end = Math.max(start, Math.min(total, turn.end || start));
    if (start > at) {
      const gap = h("i", { class: "gap" });
      gap.style.flex = String(start - at);
      bar.append(gap);
    }
    const piece = h("i", { class: turn.speaker, title: `${label(turn.speaker)} ${duration(start)} to ${duration(end)}` });
    piece.style.flex = String(Math.max(0.2, end - start));
    bar.append(piece);
    at = end;
  }
  if (at < total) {
    const rest = h("i", { class: "gap" });
    rest.style.flex = String(total - at);
    bar.append(rest);
  }
  const labelled = call.turns.some((t) => t.speaker === "caller" || t.speaker === "staff");
  return h("div", { class: "call-strip" }, bar,
    h("div", { class: "strip-meta" },
      labelled ? [h("span", { class: "key caller" }, "Caller"), h("span", { class: "key" }, "Staff")]
        : h("span", { class: "key" }, "Speech, speakers not separated"),
      h("span", { class: "total" }, duration(call.duration_seconds))));
}

function player(call) {
  const button = h("button", { type: "button", class: "play", "aria-label": "Play the recording" }, icon("play"));
  const wave = h("div", { class: "wave idle", title: "The waveform appears when the recording is loaded" });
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
    if (!response.ok) throw new Error("The recording could not be loaded.");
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
      wave.title = "This recording's format cannot be drawn in the browser";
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
  const hosts = models.hosts_in_use.length ? `Call data sent to ${models.hosts_in_use.join(", ")}` : "No call data left this server";
  step("check", `Received ${when(call.started_at)} via ${SOURCES[call.source] || call.source}`);
  const reached = (state) => call.timeline.some((event) => event.state === state);
  if (reached("transcribed")) step("check", `Transcribed: ${models.speech}`);
  if (call.call_type && (call.call_type !== "callback" || reached("transcribed"))) step("check", `Classified as ${lower(call.call_type)} by ${models.llm}`);
  if (reached("transcribed")) step(models.hosts_in_use.length ? "globe" : "lock", hosts);
  const checked = call.fields.filter((f) => f.required || f.status === "accepted" || f.status === "rejected");
  if (call.fields.some((f) => f.status !== "not_extracted")) {
    const ok = checked.filter((f) => f.status === "accepted").length;
    step(ok === checked.length ? "check" : "alert", `${ok} of ${checked.length} details matched what was said`,
      ok === checked.length ? "" : "warn");
  }
  if (call.state === "booked") {
    const last = call.timeline.at(-1);
    step("check", `Booked and read back from the job board${last ? `, ${when(last.at)}` : ""}`);
  }
  const now = Date.now();
  const started = Date.parse(call.started_at);
  if (call.has_audio) {
    const hours = Math.max(0, Math.ceil((started + call.retention.audio_hours * 3600000 - now) / 3600000));
    step("check", hours > 0 ? `Recording deleted in ${hours} h` : "Recording due for deletion at the next retention run");
  } else if (call.audio_deleted_at) {
    step("check", `Recording deleted ${day(call.audio_deleted_at)}`);
  } else {
    step("minus", "No recording stored", "none");
  }
  if (call.has_transcript) {
    const days = Math.max(0, Math.ceil((started + call.retention.transcript_days * 86400000 - now) / 86400000));
    step("check", `Transcript deleted in ${days} ${days === 1 ? "day" : "days"}`);
  } else if (call.transcript_deleted_at) {
    step("check", `Transcript deleted ${day(call.transcript_deleted_at)}`);
  }
  if (call.recording_basis) step("check", `Recording basis: ${call.recording_basis}`);
  return h("div", { class: "card" }, h("div", { class: "card-head" }, "Processing"), h("div", { class: "steps" }, lines));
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
  const message = h("p", { class: "notice hidden", role: "alert" });
  const say = (text, ok = false) => {
    message.textContent = text;
    message.classList.toggle("ok", ok);
    message.classList.remove("hidden");
  };

  // Header
  let shown = false;
  const number = h("span", {}, maskNumber(call.caller));
  const reveal = call.caller ? h("button", { type: "button", class: "reveal" }, "Show") : null;
  reveal?.addEventListener("click", () => {
    shown = !shown;
    number.textContent = shown ? call.caller : maskNumber(call.caller);
    reveal.textContent = shown ? "Hide" : "Show";
  });
  const backButton = h("button", { type: "button", class: "back", "aria-label": "Back to the list" }, icon("back"));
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
      say(error instanceof ApiError ? error.message : "Saving failed.");
      return false;
    }
  }

  async function act(path, body) {
    try {
      await api(`/api/calls/${call.id}/${path}`, { method: "POST", body });
      await changed();
    } catch (error) {
      say(error instanceof ApiError ? error.message : "That did not work.");
    }
  }

  if (call.state === "needs_staff" && !call.resolution) {
    const dismiss = h("button", { type: "button", class: "button" }, "Dismiss");
    dismiss.addEventListener("click", () => act("resolve", { resolution: "dismissed" }));
    const handled = h("button", { type: "button", class: "button" }, "Mark handled");
    handled.addEventListener("click", () => act("resolve", { resolution: "handled" }));
    actions.append(dismiss, handled);
  }
  if (call.can_book) {
    const book = h("button", { type: "button", class: "button primary" }, icon("calendar"), "Create booking");
    book.addEventListener("click", async () => {
      if (await save({ quiet: true })) await act("book");
    });
    actions.append(book);
  }
  if (call.state === "failed") {
    const retry = h("button", { type: "button", class: "button primary" }, icon("refresh"), "Retry");
    retry.addEventListener("click", () => act("retry"));
    actions.append(retry);
  }
  if (call.state === "booked") actions.append(h("a", { href: "/bookings", "data-link": true, class: "button" }, icon("calendar"), "Open booking"));

  const head = h("header", { class: "detail-head" },
    backButton,
    avatar(call.name, call.caller || call.id, "avatar large"),
    h("div", { class: "title" },
      h("h2", {}, call.name || maskNumber(call.caller)),
      h("p", { class: "sub" },
        h("span", {}, number, reveal ? " " : null, reveal),
        h("span", {}, when(call.started_at)),
        h("span", {}, duration(call.duration_seconds)),
        h("span", {}, label(call.call_type) || "Not classified"))),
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
      const source = field.source === "caller_id" ? ", from caller ID" : field.source === "staff" ? ", entered by staff" : "";
      const name = h("span", { class: "name" }, `${label(field.name)}${source}`, field.required ? null : h("em", {}, "optional"));
      let value;
      if (needsInput) {
        value = fieldInput(field);
      } else if (field.status === "accepted") {
        value = h("span", { class: "value" }, formatValue(field, field.value));
        if (call.can_edit) {
          const edit = h("button", { type: "button", class: "edit" }, "Edit");
          edit.addEventListener("click", () => value.replaceWith(fieldInput(field)));
          value.append(edit);
        }
      } else {
        value = h("span", { class: "value muted" }, field.status === "missing" ? "Not said" : field.status === "rejected" ? "Left blank" : "Not extracted");
      }
      let note = null;
      if (field.status === "rejected") note = `Not accepted: ${field.reason}`;
      else if (field.status === "missing" && field.required) note = "Not said on the call";
      const row = h("div", { class: `field${warn ? " warn" : ""}`, "data-field": field.name },
        state, name, value, h("span", { class: "heard" }, note || ""));
      row.addEventListener("mouseenter", () => highlight(field.name));
      return row;
    });
    const title = call.can_book || call.state === "booked" ? "Booking details" : "Details";
    append(fieldsCard, h("div", { class: "card-head" }, title, h("span", { class: "aside" }, `${ok} of ${counted.length} checked`)), rows);
    if (call.can_edit) {
      const saveButton = h("button", { type: "button", class: "button small" }, "Save changes");
      saveButton.addEventListener("click", async () => {
        if (!Object.keys(await pendingChanges()).length) return say("Nothing changed yet.", true);
        await save();
      });
      append(fieldsCard, h("div", { class: "card-foot" }, saveButton, "Saved with your name and marked as entered by staff."));
    }
  }
  if (relevant && extracted) {
    drawFields();
  } else if (relevant) {
    const add = h("button", { type: "button", class: "button small" }, "Add details");
    add.addEventListener("click", () => {
      clear(fieldsCard);
      drawFields();
      fieldsCard.querySelector("input, select")?.focus();
    });
    append(fieldsCard, h("div", { class: "card-head" }, "Booking details", add),
      h("p", { class: "card-body muted" }, `Nothing is collected from ${lower(call.call_type)} calls. If this was really a booking, add the details by hand.`));
  }

  // Recording and transcript
  const transcriptBody = h("div");
  const showButton = call.has_transcript
    ? h("button", { type: "button", class: "button small", title: "Opening the transcript is recorded in the audit log" }, icon("eye"), "Show transcript")
    : null;
  async function openTranscript() {
    const transcript = await api(`/api/calls/${call.id}/transcript`);
    clear(transcriptBody).append(turnsView(transcript, numbers));
    showButton.remove();
    for (const [name, quote] of Object.entries(transcript.quotes)) {
      const row = fieldsCard.querySelector(`.field[data-field="${name}"] .heard`);
      if (row) row.textContent = `Heard: "${quote}"${row.textContent ? `. ${row.textContent}` : ""}`;
    }
  }
  showButton?.addEventListener("click", () => openTranscript().catch((e) => say(e.message)));
  if (call.has_transcript) {
    transcriptBody.append(h("div", { class: "reveal-note" },
      "The transcript stays closed until someone opens it. Opening it is recorded in the audit log."));
  } else if (call.transcript_deleted_at) {
    transcriptBody.append(h("div", { class: "reveal-note" },
      `The transcript was deleted on ${day(call.transcript_deleted_at)}, ${call.retention.transcript_days} days after the call.`));
  }
  let recording = null;
  if (call.has_audio) {
    recording = player(call);
  } else if (call.turns.length) {
    const why = call.audio_deleted_at
      ? `The recording was deleted on ${day(call.audio_deleted_at)}, ${call.retention.audio_hours} hours after the call.`
      : `No recording was stored${call.source === "sample" ? ": sample calls come without audio" : ""}.`;
    recording = h("div", {}, callStrip(call), h("p", { class: "strip-note" }, `${why} The strip shows who spoke when, from the transcript timings.`));
  }
  const recordingCard = recording || call.has_transcript || call.transcript_deleted_at
    ? h("div", { class: "card" },
      h("div", { class: "card-head" }, call.has_audio ? "Recording" : "Call", showButton),
      recording, transcriptBody)
    : null;

  pane.append(head, h("div", { class: "detail-body" },
    h("div", { class: "stack" }, message, banner(call), recordingCard),
    h("div", { class: "stack" }, relevant ? fieldsCard : null, processing(call))));
  pane.scrollTop = 0;
}
