import { api } from "./api.js";
import { append, h, maskDisplay, weekdayName } from "./dom.js";
import { icon } from "./icons.js";
import { languageName, named, plural, t } from "./i18n.js";

export function facts(pairs) {
  return h("dl", { class: "facts" }, pairs.filter(Boolean).map(([term, value]) => [h("dt", {}, term), h("dd", {}, value)]));
}

function callTypes(profile) {
  return h("div", { class: "table-scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, t("ui.settings.call_type")), h("th", {}, t("ui.settings.what_ringbook_does")),
      h("th", {}, t("ui.settings.definition")))),
    h("tbody", {}, Object.entries(profile.call_types).map(([name, type]) => h("tr", {},
      h("td", { class: "nowrap" }, named(type.labels, name)),
      h("td", { class: "nowrap" }, type.ignore ? t("ui.settings.action.ignore")
        : profile.book_on.includes(name) ? t("ui.settings.action.book")
          : type.extract ? t("ui.settings.action.collect") : t("ui.settings.action.alert")),
      h("td", { class: "muted" }, type.description))))));
}

function fields(profile) {
  return h("div", { class: "table-scroll" }, h("table", {},
    h("thead", {}, h("tr", {}, h("th", {}, t("ui.settings.field")), h("th", {}, t("ui.settings.type")),
      h("th", {}, t("ui.settings.required")), h("th", {}, t("ui.settings.description")))),
    h("tbody", {}, profile.fields.map((field) => h("tr", {},
      h("td", { class: "nowrap" }, named(field.labels, field.name)),
      h("td", {}, t(`ui.field_type.${field.type}`),
        field.options.length ? h("span", { class: "sub" }, field.options.map((o) => named(o.labels, o.label)).join(", ")) : null),
      h("td", {}, field.required ? t("ui.settings.yes") : t("ui.settings.no")),
      h("td", { class: "muted" }, field.description, field.caller_id_fallback ? ` ${t("ui.settings.caller_id_fallback")}` : ""))))));
}

export async function renderSettings(content) {
  const settings = await api("/api/settings");
  const profile = settings.profile;
  const models = settings.models;
  const notice = profile.recording.mode === "announce" ? profile.recording.announcement
    : profile.recording.mode === "consent_first" ? profile.recording.consent_prompt : {};
  const output = h("span", { class: "muted", role: "status" });
  const run = h("button", { type: "button", class: "button small" }, icon("refresh"), t("ui.settings.run_retention"));
  run.addEventListener("click", async () => {
    run.disabled = true;
    const { deleted } = await api("/api/retention/run", { method: "POST" });
    output.textContent = t("ui.settings.retention_done", {
      audio: deleted.audio, transcripts: deleted.transcripts, calls: deleted.calls, jobboard: deleted.jobboard || 0,
    });
    run.disabled = false;
  });
  const retention = profile.retention;
  const holidays = profile.public_holidays
    ? [`${profile.public_holidays.country}${profile.public_holidays.subdiv ? `/${profile.public_holidays.subdiv}` : ""}`] : [];

  append(content, h("div", { class: "page" }, h("div", { class: "page-inner" },
    h("div", { class: "page-head" }, h("div", {}, h("h1", {}, t("ui.settings.title")), h("p", {}, t("ui.settings.intro")))),
    h("div", { class: "cols" },
      h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.settings.business"),
        h("span", { class: "aside" }, h("span", { class: "code" }, profile.id))),
      facts([
        [t("ui.settings.name"), profile.business_name],
        [t("ui.settings.kind"), named(profile.business_kind_labels, profile.business_kind)],
        [t("ui.settings.languages"), profile.languages.map(languageName).join(", ")],
        [t("ui.settings.time_zone"), profile.timezone],
        [t("ui.settings.opening_hours"), Object.entries(profile.opening_hours).map(([d, r]) => h("div", {}, `${weekdayName(d)} ${r.join(", ")}`))],
        holidays.length ? [t("ui.settings.public_holidays"), holidays.join(", ")] : null,
        profile.closures.length ? [t("ui.settings.closures"), profile.closures.map((c) =>
          h("div", {}, `${c.date || `${c.start} – ${c.end}`}${c.reason ? `, ${c.reason}` : ""}`))] : null,
        [t("ui.settings.books_from_calls"), profile.book_on.length
          ? profile.book_on.map((name) => named(profile.call_types[name].labels, name)).join(", ") : t("ui.settings.never_books")],
        [t("ui.settings.destination"), settings.destination_kind === "builtin" ? t("ui.destination.builtin") : settings.destination],
        [t("ui.settings.alerts"), settings.notification_channels.map((c) => t(`ui.channel.${c}`)).join(", ")],
      ])),
      h("div", { class: "stack" },
        h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.settings.models")),
          facts([
            [t("ui.settings.llm"), models.llm],
            [t("ui.settings.transcription"), models.speech],
            [t("ui.settings.privacy_mode"), models.privacy.mode === "local_only"
              ? t("ui.settings.mode.local_only") : t("ui.settings.mode.allowlist")],
            models.privacy.mode === "allowlist"
              ? [t("ui.settings.allowed_hosts"), models.privacy.allowed_hosts.join(", ") || t("ui.settings.none")] : null,
            [t("ui.settings.hosts_receiving"), models.hosts_in_use.length
              ? models.hosts_in_use.map((host) => h("span", { class: "code" }, host)) : t("ui.settings.no_hosts")],
            [t("ui.settings.encryption"), `${plural("ui.settings.keys", settings.encryption.keys)}${settings.encryption.demo_keys ? `, ${t("ui.settings.demo_key")}` : ""}`],
          ])),
        h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.settings.retention"), run),
          facts([
            [t("ui.settings.recordings"), t("ui.settings.hours_spam", { n: retention.audio_hours })],
            [t("ui.settings.transcripts"), plural("ui.settings.days", retention.transcript_days)],
            [t("ui.settings.call_records"), plural("ui.settings.days", retention.record_days)],
            [t("ui.settings.job_board"), plural("ui.settings.days_after", retention.jobboard_days)],
          ]),
          h("p", { class: "hint" }, `${t("ui.settings.retention_hourly")} `, output)))),
    h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.settings.recording_telephony")),
      facts([
        [t("ui.settings.mode"), t(`ui.settings.recording.${profile.recording.mode}`)],
        ...Object.entries(notice).map(([lang, text]) => [t("ui.settings.notice", { language: languageName(lang) }), text]),
        [t("ui.settings.twilio"), settings.telephony.twilio
          ? `${t("ui.settings.connected")}${settings.telephony.delete_twilio_recordings ? `, ${t("ui.settings.twilio_deletes")}` : ""}`
          : t("ui.settings.not_configured")],
        [t("ui.settings.upload"), settings.telephony.upload ? t("ui.settings.upload_on") : t("ui.settings.not_configured")],
        [t("ui.settings.staff_phones"), settings.staff_numbers.map(maskDisplay).join(", ") || t("ui.settings.none")],
      ])),
    h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.settings.call_types")), callTypes(profile)),
    h("div", { class: "card" }, h("div", { class: "card-head" }, t("ui.settings.fields")), fields(profile)))));
}
