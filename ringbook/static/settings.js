import { api } from "./api.js";
import { append, h, label, maskDisplay } from "./dom.js";
import { icon } from "./icons.js";

const DAYS = { mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday" };
const RECORDING = {
  off: "Not recorded",
  announce: "Recorded after a spoken notice at the start of the call",
  consent_first: "Recorded only after the caller agrees",
};

export function facts(pairs) {
  return h("dl", { class: "facts" }, pairs.filter(Boolean).map(([term, value]) => [h("dt", {}, term), h("dd", {}, value)]));
}

function callTypes(profile) {
  return h("div", { class: "table-scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, "Call type"), h("th", {}, "What Ringbook does"), h("th", {}, "Definition given to the model"))),
    h("tbody", {}, Object.entries(profile.call_types).map(([name, type]) => h("tr", {},
      h("td", { class: "nowrap" }, label(name)),
      h("td", { class: "nowrap" }, type.ignore ? "Ignore, delete audio"
        : profile.book_on.includes(name) ? "Book if confirmed" : type.extract ? "Collect details, alert staff" : "Alert staff"),
      h("td", { class: "muted" }, type.description))))));
}

function fields(profile) {
  return h("div", { class: "table-scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, "Field"), h("th", {}, "Type"), h("th", {}, "Required"), h("th", {}, "Description"))),
    h("tbody", {}, profile.fields.map((field) => h("tr", {},
      h("td", { class: "nowrap" }, label(field.name)),
      h("td", {}, label(field.type).replace("window", "and time"),
        field.options.length ? h("span", { class: "sub" }, field.options.map((o) => o.label).join(", ")) : null),
      h("td", {}, field.required ? "Yes" : "No"),
      h("td", { class: "muted" }, field.description, field.caller_id_fallback ? " Falls back to caller ID when not said." : ""))))));
}

export async function renderSettings(content) {
  const settings = await api("/api/settings");
  const profile = settings.profile;
  const models = settings.models;
  const notice = profile.recording.mode === "announce" ? profile.recording.announcement
    : profile.recording.mode === "consent_first" ? profile.recording.consent_prompt : {};
  const output = h("span", { class: "muted", role: "status" });
  const run = h("button", { type: "button", class: "button small" }, icon("refresh"), "Run retention now");
  run.addEventListener("click", async () => {
    run.disabled = true;
    const { deleted } = await api("/api/retention/run", { method: "POST" });
    output.textContent = `Deleted audio for ${deleted.audio} calls, transcripts for ${deleted.transcripts} and ${deleted.calls} call records.`;
    run.disabled = false;
  });
  const retention = profile.retention;

  append(content, h("div", { class: "page" }, h("div", { class: "page-inner" },
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, "Settings"),
      h("p", {}, "What is in force for this business. It comes from the profile file and the environment."))),
    h("div", { class: "cols" },
      h("div", { class: "card" }, h("div", { class: "card-head" }, "Business", h("span", { class: "aside" }, h("span", { class: "code" }, profile.id))),
        facts([
          ["Name", profile.business_name],
          ["Kind", profile.business_kind],
          ["Languages", profile.languages.join(", ")],
          ["Time zone", profile.timezone],
          ["Opening hours", Object.entries(profile.opening_hours).map(([d, r]) => h("div", {}, `${DAYS[d]} ${r.join(", ")}`))],
          ["Books from calls", profile.book_on.length ? profile.book_on.map(label).join(", ") : "Never, every call goes to staff"],
          ["Destination", settings.destination],
          ["Alerts", settings.notification_channels.map(label).join(", ")],
        ])),
      h("div", { class: "stack" },
        h("div", { class: "card" }, h("div", { class: "card-head" }, "Models and hosts"),
          facts([
            ["Language model", models.llm],
            ["Transcription", models.speech],
            ["Privacy mode", models.privacy.mode === "local_only"
              ? "Local only: loopback and private network addresses" : "Allow list of named hosts"],
            models.privacy.mode === "allowlist" ? ["Allowed hosts", models.privacy.allowed_hosts.join(", ") || "None"] : null,
            ["Hosts receiving call data", models.hosts_in_use.length
              ? models.hosts_in_use.map((host) => h("span", { class: "code" }, host)) : "None, everything runs in this process"],
            ["Encryption at rest", `${settings.encryption.keys} ${settings.encryption.keys === 1 ? "key" : "keys"}${settings.encryption.key_from_file ? ", generated into the data folder (demo only)" : ""}`],
          ])),
        h("div", { class: "card" }, h("div", { class: "card-head" }, "Retention", run),
          facts([
            ["Recordings", `${retention.audio_hours} hours, spam straight away`],
            ["Transcripts and quotes", `${retention.transcript_days} days`],
            ["Call records", `${retention.record_days} days`],
            ["Job board bookings", "Kept, they are the business's own records"],
          ]),
          h("p", { class: "hint" }, "Retention also runs every hour on its own. ", output)))),
    h("div", { class: "card" }, h("div", { class: "card-head" }, "Recording and telephony"),
      facts([
        ["Mode", RECORDING[profile.recording.mode]],
        ...Object.entries(notice).map(([lang, text]) => [`Notice (${lang})`, text]),
        ["Twilio", settings.telephony.twilio
          ? `Connected${settings.telephony.delete_twilio_recordings ? ", recordings deleted from Twilio after download" : ""}` : "Not configured"],
        ["Phone system upload", settings.telephony.upload ? "Accepting signed uploads" : "Not configured"],
        ["Staff phones", settings.staff_numbers.map(maskDisplay).join(", ") || "None"],
      ])),
    h("div", { class: "card" }, h("div", { class: "card-head" }, "Call types"), callTypes(profile)),
    h("div", { class: "card" }, h("div", { class: "card-head" }, "Fields"), fields(profile)))));
}
