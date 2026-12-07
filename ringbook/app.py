"""The HTTP side: telephony webhooks, the staff JSON API and the staff desk pages."""

import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Annotated

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import escalation, health as health_report, i18n, staff as staff_actions, subjects
from .audit import audit, entries
from .destinations.builtin import reveal_details, reveal_note
from .evidence import Transcript
from .fixtures import call_kwargs, recent_shift
from .pipeline import Stop, audio_path, ingest
from .privacy import display_number, install_log_masking, mask_number, to_e164
from .profiles import ROOT, all_profiles
from .retention import purge
from .services import Workspace
from .signing import verify
from .store import STATES, connect, now_iso
from .telephony import missed, twilio
from .telephony.upload import ingest_folder, parse_start, upload_message
from .users import (
    DEMO_USERS,
    authenticate,
    clear_failures,
    lockout_remaining,
    record_failure,
    seed_demo_users,
    set_language,
)

log = logging.getLogger("ringbook")
STATIC = ROOT / "ringbook" / "static"
COOKIE = "ringbook_session"
SESSION_SECONDS = 10 * 3600
LOGIN_ATTEMPTS, LOGIN_WINDOW = 10, 300  # per address
JSON_LIMIT = 64 * 1024
UPLOAD_LIMIT = 50 * 1024 * 1024
DEMO_PASSWORD = "ringbook-demo"
WORK_INTERVAL = 30
RETENTION_INTERVAL = 3600
PAGES = ("/", "/sign-in", "/inbox", "/calls", "/bookings", "/overview", "/privacy", "/settings")


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    username: str = Field(max_length=32)
    password: str = Field(max_length=200)


class FieldChanges(Input):
    fields: dict[str, str | dict | None]


class Resolution(Input):
    resolution: str


class SubjectRequest(Input):
    phone: str = Field(min_length=5, max_length=40)
    include_audio: bool = False


class SubjectDeletion(Input):
    phone: str = Field(min_length=5, max_length=40)
    include_bookings: bool = False
    confirm: bool


class LanguageChoice(Input):
    language: str = Field(max_length=5)


class ProfileChoice(Input):
    profile: str = Field(max_length=80)


def create_app(settings=None, *, services=None, start_worker=True):
    if services is None:
        from .config import Settings

        workspace = Workspace(settings or Settings.from_env())
    else:
        workspace = Workspace(services.settings, services)
    settings = workspace.settings
    install_log_masking()
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        install_log_masking(logging.getLogger(name))
    secret = settings.secret_key
    revoked: dict[str, float] = {}
    buckets: dict[tuple[str, str], deque] = {}
    rate_lock = Lock()
    stop = threading.Event()
    runtime = {"worker": start_worker, "beat": None, "warm": "not needed"}

    if settings.seed:
        languages = DEMO_USERS if settings.demo else [workspace.active.profile.language]
        seed_demo_users(settings.db_path, languages, DEMO_PASSWORD)
    if settings.demo_keys:
        log.warning("Demo mode without RINGBOOK_ENCRYPTION_KEYS or RINGBOOK_HASH_KEY: using the published demo keys. "
                    "Never put real data in this instance.")

    def warm_up():
        """Load the speech model's kernels before the first real call (only providers that need it)."""
        speech = workspace.active.stt
        if not hasattr(speech, "warm_up"):
            return
        runtime["warm"] = "loading"
        try:
            speech.warm_up()
            runtime["warm"] = "ready"
        except Exception:
            log.exception("The speech model could not be warmed up")
            runtime["warm"] = "failed"

    def worker():
        last_retention = 0.0
        while not stop.wait(WORK_INTERVAL if last_retention else 1):
            runtime["beat"] = time.time()
            try:
                if settings.watch_dir and settings.watch_dir.exists():
                    ingest_folder(workspace.active, settings.watch_dir)
                missed.sweep(workspace.active, workspace.pipeline(workspace.active_id))
                for profile_id in workspace.profiles_with_calls():
                    pipeline = workspace.pipeline(profile_id)
                    for call_id in pipeline.pending():
                        pipeline.run(call_id)
                    services = workspace.get(profile_id)
                    if services.profile.service_line:
                        escalation.send_backups(services)
                        if services.tickets:
                            services.tickets.retry_failed()
                if time.time() - last_retention >= RETENTION_INTERVAL:
                    for profile_id in workspace.profiles_with_calls():
                        purge(workspace.get(profile_id))
                    last_retention = time.time()
            except Exception:
                log.exception("Background work failed; trying again shortly")

    @asynccontextmanager
    async def lifespan(_app):
        thread = None
        threading.Thread(target=warm_up, name="ringbook-warm-up", daemon=True).start()
        if start_worker:
            thread = threading.Thread(target=worker, name="ringbook-worker", daemon=True)
            thread.start()
        yield
        stop.set()
        if thread:
            thread.join(timeout=5)

    app = FastAPI(title="Ringbook", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts, www_redirect=False)
    app.state.workspace = workspace

    # Sessions and request checks ---------------------------------------------

    def sign(message):
        return hmac.new(secret, message.encode(), hashlib.sha256).hexdigest()

    def read_session(token):
        # username.version.expiry.nonce.signature; usernames may contain dots, so split from the right.
        message, _, signature = token.rpartition(".")
        parts = message.rsplit(".", 3)
        if len(parts) != 4:
            return None
        username, version, expiry, nonce = parts
        if not (version.isdigit() and expiry.isdigit() and int(expiry) >= time.time() and nonce not in revoked
                and hmac.compare_digest(signature, sign(message))):
            return None
        with connect(settings.db_path) as conn:
            row = conn.execute("SELECT username, display_name, role, session_version, disabled, language FROM users"
                               " WHERE username=?", (username,)).fetchone()
        # A password change, disable or delete bumps session_version (or removes the row) and ends every session.
        if not row or row["disabled"] or row["session_version"] != int(version):
            return None
        return {"username": row["username"], "display_name": row["display_name"], "role": row["role"],
                "language": row["language"], "nonce": nonce, "expiry": int(expiry)}

    def request_language(request):
        """The signed-in user's language; for everyone else the browser's, else the business's."""
        user = read_session(request.cookies.get(COOKIE, ""))
        if user:
            return user["language"]
        return i18n.best_language(request.headers.get("accept-language"), workspace.active.profile.language)

    def terms(lang):
        return i18n.terms_for(workspace.active.profile, lang)

    def loc(text, lang):
        return i18n.localize(text, lang, terms(lang))

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, error: StarletteHTTPException):
        detail = error.detail if isinstance(error.detail, str) else i18n.t("msg.http.generic", "en")
        return JSONResponse({"detail": loc(detail, request_language(request))}, status_code=error.status_code,
                            headers=getattr(error, "headers", None))

    def csrf_token(nonce):
        return sign(f"csrf.{nonce}")

    def rate_limit(request, name, count, window):
        key = (name, request.client.host if request.client else "unknown")
        now = time.monotonic()
        with rate_lock:
            history = buckets.setdefault(key, deque())
            while history and history[0] <= now - window:
                history.popleft()
            if len(history) >= count:
                raise HTTPException(429, "Too many attempts. Try again shortly.", headers={"Retry-After": str(window)})
            history.append(now)

    def current_user(request: Request):
        user = read_session(request.cookies.get(COOKIE, ""))
        if not user:
            raise HTTPException(401, "Sign in first.")
        if request.method not in {"GET", "HEAD"}:
            supplied = request.headers.get("x-csrf-token", "")
            if not hmac.compare_digest(supplied, csrf_token(user["nonce"])):
                raise HTTPException(403, "Missing or wrong CSRF token. Reload the page.")
        return user

    def admin_user(user=Depends(current_user)):
        if user["role"] != "admin":
            raise HTTPException(403, "Only an admin can do this.")
        return user

    Staff = Annotated[dict, Depends(current_user)]
    Admin = Annotated[dict, Depends(admin_user)]

    @app.middleware("http")
    async def safeguards(request: Request, call_next):
        path = request.url.path
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            if path.startswith("/api/"):
                supplied = request.headers.get("origin")
                if (supplied and supplied != settings.public_url and supplied != str(request.base_url).rstrip("/")) \
                        or request.headers.get("sec-fetch-site") == "cross-site":
                    return JSONResponse({"detail": loc("Cross-site requests are blocked.", request_language(request))},
                                        status_code=403)
            ceiling = UPLOAD_LIMIT if path == "/telephony/upload" else JSON_LIMIT
            length = request.headers.get("content-length")
            if length and (not length.isdigit() or int(length) > ceiling):
                return JSONResponse({"detail": loc("Request is too large.", request_language(request))},
                                    status_code=413)
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > ceiling:
                    return JSONResponse({"detail": loc("Request is too large.", request_language(request))},
                                        status_code=413)
            request._body = bytes(body)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        if settings.secure_cookies:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if path.startswith(("/api/", "/telephony/")):
            response.headers["Cache-Control"] = "no-store"
        return response

    def run_in_background(tasks: BackgroundTasks, profile_id, call_id):
        tasks.add_task(workspace.pipeline(profile_id).run, call_id)

    def guarded(action, *args):
        try:
            return action(*args)
        except staff_actions.ActionRefused as error:
            raise HTTPException(409, str(error)) from None
        except Stop:
            raise HTTPException(409, "The call changed while you were working on it. Reload it.") from None

    # Pages -------------------------------------------------------------------

    @app.get("/health")
    def health():
        with connect(settings.db_path) as conn:
            conn.execute("SELECT 1")
        return {"status": "ok"}

    @app.get("/api/health")
    def detailed_health(request: Request):
        """For monitoring: signed-in admins, or this machine itself (not through the proxy)."""
        user = read_session(request.cookies.get(COOKIE, ""))
        host = request.client.host if request.client else None
        if not ((user and user["role"] == "admin")
                or health_report.is_local(host, request.headers.get("x-forwarded-for"))):
            raise HTTPException(403, "Only an admin can do this.")
        result = health_report.report(settings, runtime)
        return JSONResponse(result, status_code=503 if result["status"] == "fail" else 200,
                            headers={"Cache-Control": "no-store"})

    def page():
        return FileResponse(STATIC / "index.html")

    for path in PAGES:
        app.add_api_route(path, page, methods=["GET"], include_in_schema=False)

    @app.get("/calls/{call_id}")
    @app.get("/inbox/{call_id}")
    def call_page(call_id: str):
        return page()

    @app.get("/static/{name}")
    def static(name: str):
        path = STATIC / name
        if not re.fullmatch(r"[a-z0-9-]+\.(css|js|svg)", name) or not path.exists():
            raise HTTPException(404)
        return FileResponse(path)

    @app.get("/static/fonts/{name}")
    def font(name: str):
        path = STATIC / "fonts" / name
        if not re.fullmatch(r"[a-z0-9-]+\.woff2", name) or not path.exists():
            raise HTTPException(404)
        return FileResponse(path, headers={"Cache-Control": "public, max-age=31536000, immutable"})

    # Sessions ----------------------------------------------------------------

    @app.post("/api/login")
    def login(payload: Login, request: Request, response: Response):
        rate_limit(request, "login", LOGIN_ATTEMPTS, LOGIN_WINDOW)
        username = payload.username.strip().lower()
        wait = lockout_remaining(settings.db_path, username)
        if wait:
            raise HTTPException(429, "Too many wrong passwords. Try again in 15 minutes.",
                                headers={"Retry-After": str(wait)})
        user = authenticate(settings.db_path, username, payload.password)
        if not user:
            if record_failure(settings.db_path, username):
                with connect(settings.db_path, write=True) as conn:
                    audit(conn, username[:32], "session.locked_out")
            raise HTTPException(401, "Wrong username or password.")
        clear_failures(settings.db_path, username)
        nonce = secrets.token_hex(12)
        message = f"{user['username']}.{user['session_version']}.{int(time.time()) + SESSION_SECONDS}.{nonce}"
        response.set_cookie(COOKIE, f"{message}.{sign(message)}", httponly=True, samesite="strict",
                            secure=settings.secure_cookies, max_age=SESSION_SECONDS, path="/")
        with connect(settings.db_path, write=True) as conn:
            audit(conn, user["username"], "session.signed_in")
        return {"username": user["username"], "display_name": user["display_name"], "role": user["role"],
                "language": user["language"], "csrf_token": csrf_token(nonce)}

    @app.post("/api/logout")
    def logout(user: Staff, response: Response):
        revoked[user["nonce"]] = user["expiry"]
        for nonce, expiry in list(revoked.items()):
            if expiry < time.time():
                revoked.pop(nonce, None)
        response.delete_cookie(COOKIE, samesite="strict", secure=settings.secure_cookies, path="/")
        return {"signed_out": True}

    @app.get("/api/session")
    def session(request: Request):
        user = read_session(request.cookies.get(COOKIE, ""))
        profile = workspace.active.profile
        browser = i18n.best_language(request.headers.get("accept-language"), profile.language)
        base = {"business_name": profile.business_name,
                "business_kind": profile.kind_label(user["language"] if user else browser),
                "demo": settings.demo, "languages": list(i18n.LANGS), "default_language": profile.language,
                "browser_language": browser}
        if not user:
            demo_users = None
            if settings.seed:
                demo_users = [{"username": u, "display_name": n, "role": r}
                              for lang in (DEMO_USERS if settings.demo else [profile.language])
                              for u, n, r in DEMO_USERS[lang]]
            return {**base, "signed_in": False, "demo_password": DEMO_PASSWORD if settings.seed else None,
                    "demo_users": demo_users}
        return {**base, "signed_in": True, "username": user["username"], "display_name": user["display_name"],
                "role": user["role"], "language": user["language"], "csrf_token": csrf_token(user["nonce"])}

    @app.get("/api/locale/{lang}")
    def locale(lang: str):
        if lang not in i18n.LANGS:
            raise HTTPException(404)
        return JSONResponse(i18n.ui_strings(lang), headers={"Cache-Control": "no-cache"})

    @app.post("/api/me/language")
    def change_language(payload: LanguageChoice, user: Staff):
        if payload.language not in i18n.LANGS:
            raise HTTPException(422, "Unknown language.")
        set_language(settings.db_path, user["username"], payload.language, actor=user["username"])
        return {"language": payload.language}

    # Overview, inbox, calls --------------------------------------------------

    def local_time(iso):
        return datetime.fromisoformat(iso).astimezone(workspace.active.profile.zone).isoformat(timespec="minutes")

    def type_label(name, lang):
        if not name:
            return None
        return (workspace.active.profile.call_type_label(name, lang)
                or i18n.catalog(lang).get(f"ui.call_type.{name}") or i18n.english_name(name))

    def call_summary(row, *, reveal=False, lang="en"):
        vault = workspace.active.vault
        lookup = terms(lang)
        info = [i18n.describe(r, lang, lookup) for r in json.loads(row["reasons"])]
        caller = vault.decrypt_text(row["caller_enc"])
        fields = (vault.decrypt_json(row["extraction_enc"]) or {}).get("fields", {})
        accepted = {name: f["value"] for name, f in fields.items() if f.get("status") == "accepted"}
        return {
            "name": accepted.get("name"),
            "appointment": accepted.get("appointment"),
            "id": row["id"],
            "state": row["state"],
            "call_type": row["call_type"],
            "call_type_label": type_label(row["call_type"], lang),
            "source": row["source"],
            "started_at": local_time(row["started_at"]),
            "duration_seconds": row["duration_seconds"],
            "caller": caller if reveal else (mask_number(caller) if caller else None),
            "caller_display": display_number(caller, workspace.active.profile.phone_region) if reveal else None,
            "caller_withheld": caller is None,
            "reasons": [i["text"] for i in info],
            "reason_info": info,
            "check_notes": [i18n.localize(n, lang, lookup) for n in json.loads(row["check_notes"])],
            "resolution": row["resolution"],
            "booking_ref": row["booking_ref"],
            "booked_by": row["booked_by"],
            "has_audio": bool(row["audio_file"]),
            "has_transcript": bool(row["transcript_enc"]),
            "attempts": row["attempts"],
            "escalation": escalation_info(row, lang),
        }

    def escalation_info(row, lang):
        """An escalated call's record for the desk: why, since when, and who took it."""
        record = json.loads(row["meta"]).get("escalation")
        if not record:
            return None
        lookup = terms(lang)
        return {"reasons": [i18n.localize(r, lang, lookup) for r in record.get("reasons", [])],
                "at": record.get("at") and local_time(record["at"]), "taken_by": record.get("taken_by"),
                "taken_at": record.get("taken_at") and local_time(record["taken_at"])}

    def load_row(conn, call_id):
        row = conn.execute("SELECT * FROM calls WHERE id=? AND profile_id=?",
                           (call_id, workspace.active_id)).fetchone()
        if not row:
            raise HTTPException(404, "Call not found.")
        return row

    def summary_for(row, verdict, lang):
        """The summary in the staff member's language when the model wrote one, else the original; and whether
        it is a translation of what the call was in."""
        original = workspace.active.vault.decrypt_text(row["summary_enc"])
        translations = ((verdict.get("answer") or {}).get("summaries")) or {}
        shown = translations.get(lang)
        return {"summary": shown or original,
                "summary_translated": bool(shown) and bool(row["language"]) and row["language"] != lang}

    def model_info():
        services = workspace.active
        return {
            "llm": services.llm.label,
            "speech": services.stt.label,
            "hosts_in_use": sorted({h for h in (services.llm.host, services.stt.host) if h}),
            "privacy": services.policy.describe(),
        }

    @app.get("/api/overview")
    def overview(user: Staff):
        profile = workspace.active.profile
        now = datetime.now(UTC).astimezone(profile.zone)
        midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
        windows = {"today": midnight, "last_7_days": midnight - timedelta(days=6)}
        result = {"business_name": profile.business_name, "business_kind": profile.kind_label(user["language"])}
        with connect(settings.db_path) as conn:
            for name, since in windows.items():
                rows = conn.execute("SELECT state, COUNT(*) n FROM calls WHERE profile_id=? AND started_at >= ?"
                                    " GROUP BY state", (profile.id, since.astimezone(UTC).isoformat())).fetchall()
                result[name] = {r["state"]: r["n"] for r in rows}
            result["all_time"] = {r["state"]: r["n"] for r in conn.execute(
                "SELECT state, COUNT(*) n FROM calls WHERE profile_id=? GROUP BY state", (profile.id,))}
            result["open_alerts"] = conn.execute(
                "SELECT COUNT(*) FROM alerts JOIN calls ON calls.id = alerts.call_id"
                " WHERE alerts.resolved_at IS NULL AND calls.profile_id=?", (profile.id,)).fetchone()[0]
            result["job_board_bookings"] = conn.execute(
                "SELECT COUNT(*) FROM jb_bookings b JOIN calls c ON c.id = b.marker WHERE c.profile_id=?",
                (profile.id,)).fetchone()[0]
            rows = conn.execute("SELECT state, started_at FROM calls WHERE profile_id=? AND started_at >= ?",
                                (profile.id, windows["last_7_days"].astimezone(UTC).isoformat())).fetchall()
        days = {(midnight - timedelta(days=n)).date().isoformat(): {} for n in range(6, -1, -1)}
        for row in rows:
            day = datetime.fromisoformat(row["started_at"]).astimezone(profile.zone).date().isoformat()
            if day in days:
                days[day][row["state"]] = days[day].get(row["state"], 0) + 1
        result["days"] = [{"date": day, **counts} for day, counts in days.items()]
        result["models"] = model_info()
        return result

    @app.get("/api/inbox")
    def inbox(user: Staff):
        with connect(settings.db_path) as conn:
            rows = conn.execute(
                "SELECT calls.*, alerts.reason AS alert_reason, alerts.created_at AS alerted_at FROM alerts"
                " JOIN calls ON calls.id = alerts.call_id WHERE alerts.resolved_at IS NULL AND calls.profile_id=?"
                # Escalated calls first: they are the ones an on-call engineer has to act on now.
                " ORDER BY json_extract(calls.meta, '$.escalation') IS NULL, calls.started_at",
                (workspace.active_id,)).fetchall()
        return {"items": [{**call_summary(r, lang=user["language"]), "alert": loc(r["alert_reason"], user["language"]),
                           "alerted_at": r["alerted_at"]} for r in rows]}

    @app.get("/api/calls")
    def calls(user: Staff, state: str | None = None, limit: Annotated[int, Query(ge=1, le=500)] = 200,
              reveal: bool = False):
        if state and state not in STATES:
            raise HTTPException(422, "Unknown state.")
        query, args = "SELECT * FROM calls WHERE profile_id=?", [workspace.active_id]
        if state:
            query += " AND state=?"
            args.append(state)
        with connect(settings.db_path, write=reveal) as conn:
            rows = conn.execute(query + " ORDER BY started_at DESC LIMIT ?", (*args, limit)).fetchall()
            if reveal:
                audit(conn, user["username"], "numbers.revealed", count=len(rows))
        return {"calls": [call_summary(r, reveal=reveal, lang=user["language"]) for r in rows]}

    @app.get("/api/calls/{call_id}")
    def call_detail(call_id: str, user: Staff):
        services = workspace.active
        vault = services.vault
        with connect(settings.db_path) as conn:
            row = load_row(conn, call_id)
            alert = conn.execute("SELECT * FROM alerts WHERE call_id=?", (call_id,)).fetchone()
            on_call = [dict(r) for r in conn.execute(
                "SELECT channel, status, detail, attempted_at FROM deliveries WHERE call_id=? AND channel LIKE"
                " 'escalation%' ORDER BY attempted_at", (call_id,))]
            timeline = [dict(r) for r in conn.execute(
                "SELECT state, at, actor FROM call_events WHERE call_id=? ORDER BY id", (call_id,))]
            history = [{**row, "at": local_time(row["at"])} for row in entries(conn, call_id=call_id)]
        lang = user["language"]
        lookup = terms(lang)
        extraction = vault.decrypt_json(row["extraction_enc"]) or {}
        verdict = vault.decrypt_json(row["classification_enc"]) or {}
        fields = []
        for spec in services.profile.fields:
            result = extraction.get("fields", {}).get(spec.name, {})
            fields.append({
                "name": spec.name, "label": spec.labels.get(lang), "type": spec.type,
                "description": spec.description, "required": spec.required,
                "options": [{"value": o.value, "label": o.labels.get(lang, o.label)} for o in spec.options],
                "status": result.get("status", "not_extracted"), "value": result.get("value"),
                "source": result.get("source"), "reason": i18n.localize(result.get("reason"), lang, lookup),
            })
        booking = None
        if row["booking_ref"] and services.profile.destination.type == "builtin":
            booking = services.destination.get_booking(int(row["booking_ref"]))
        for event in timeline:
            event["at"] = local_time(event["at"])
        meta = json.loads(row["meta"])
        return {
            **call_summary(row, reveal=True, lang=lang),
            "called_number": row["called_number"],
            **summary_for(row, verdict, lang),
            "language": row["language"],
            "languages_seen": json.loads(row["meta"]).get("languages_seen") or [],
            "confirmation_problem": i18n.localize(verdict.get("confirmation_problem"), lang, lookup),
            "fields": fields,
            "field_history": extraction.get("history", []),
            "alert": {**dict(alert), "reason": loc(alert["reason"], lang)} if alert else None,
            "booking": booking,
            "timeline": timeline,
            "audio_deleted_at": row["audio_deleted_at"] and local_time(row["audio_deleted_at"]),
            "transcript_deleted_at": row["transcript_deleted_at"] and local_time(row["transcript_deleted_at"]),
            "recording_basis": i18n.localize(meta.get("recording_basis"), lang, lookup),
            "last_error": i18n.localize(row["last_error"], lang, lookup),
            "resolved_by": row["resolved_by"],
            "resolved_at": row["resolved_at"] and local_time(row["resolved_at"]),
            "audit": history,
            "can_book": bool(services.profile.book_on) and row["state"] == "needs_staff",
            "can_take": (row["state"] == "needs_staff" and bool(escalation.reasons_of(meta))
                         and not meta["escalation"].get("taken_by")),
            # Who was alerted about an escalation, on which channel, and whether it went out (no addresses).
            "on_call_alerts": [{"kind": d["channel"].split(":")[0], "channel": d["channel"].split(":")[1],
                                "status": d["status"], "at": local_time(d["attempted_at"])} for d in on_call],
            "can_edit": row["state"] in {"needs_staff", "failed"},
            "retention": services.profile.retention.model_dump(),
            "models": model_info(),
            # Timing and speaker of each turn, without the words: enough to draw the call when there is
            # no recording, without opening the transcript (which is audited).
            "turns": [{"start": t.get("start", 0), "end": t.get("end", 0), "speaker": t.get("speaker", "unknown")}
                      for t in (vault.decrypt_json(row["transcript_enc"]) or {}).get("segments", [])],
        }

    @app.get("/api/calls/{call_id}/transcript")
    def transcript(call_id: str, user: Staff):
        vault = workspace.active.vault
        with connect(settings.db_path, write=True) as conn:
            row = load_row(conn, call_id)
            if not row["transcript_enc"]:
                raise HTTPException(404, "There is no transcript for this call (never made or already deleted).")
            audit(conn, user["username"], "transcript.viewed", call_id)
        extraction = vault.decrypt_json(row["extraction_enc"]) or {}
        verdict = vault.decrypt_json(row["classification_enc"]) or {}
        stored = vault.decrypt_json(row["transcript_enc"])
        lines = Transcript(stored["segments"])
        quotes = {name: f.get("quote") for name, f in extraction.get("fields", {}).items() if f.get("quote")}
        highlights = []
        for name, quote in quotes.items():
            accepted = extraction["fields"][name].get("status") == "accepted"
            highlights += [{"segment": i, "start": a, "end": b, "field": name, "accepted": accepted}
                           for i, a, b in lines.locate(quote)]
        confirmation = (verdict.get("answer") or {}).get("confirmation")
        if confirmation:
            ok = not verdict.get("confirmation_problem")
            for key in ("caller_quote", "staff_quote"):
                highlights += [{"segment": i, "start": a, "end": b, "field": "confirmation", "accepted": ok}
                               for i, a, b in lines.locate(confirmation.get(key))]
        return {**stored, "quotes": quotes, "confirmation": confirmation, "highlights": highlights}

    @app.get("/api/calls/{call_id}/audio")
    def audio(call_id: str, user: Staff):
        with connect(settings.db_path, write=True) as conn:
            row = load_row(conn, call_id)
            if not row["audio_file"]:
                raise HTTPException(404, "There is no audio for this call (never recorded or already deleted).")
            audit(conn, user["username"], "audio.played", call_id)
        data = workspace.active.vault.decrypt(audio_path(workspace.active, row["audio_file"]).read_bytes())
        kind = "audio/wav" if data[:4] == b"RIFF" else "audio/mpeg" if data[:3] == b"ID3" else "application/octet-stream"
        return Response(data, media_type=kind)

    def own_call(call_id):
        with connect(settings.db_path) as conn:
            load_row(conn, call_id)
        return workspace.pipeline()

    @app.patch("/api/calls/{call_id}/fields")
    def change_fields(call_id: str, payload: FieldChanges, user: Staff):
        fields = guarded(staff_actions.update_fields, own_call(call_id), call_id, payload.fields, user["username"])
        return {"fields": fields}

    @app.post("/api/calls/{call_id}/book")
    def book(call_id: str, user: Staff):
        return {"state": guarded(staff_actions.staff_book, own_call(call_id), call_id, user["username"])}

    @app.post("/api/calls/{call_id}/resolve")
    def resolve(call_id: str, payload: Resolution, user: Staff):
        guarded(staff_actions.resolve, own_call(call_id), call_id, user["username"], payload.resolution)
        return {"resolution": payload.resolution}

    @app.post("/api/calls/{call_id}/take")
    def take(call_id: str, user: Staff):
        guarded(staff_actions.take, own_call(call_id), call_id, user["username"])
        return {"taken_by": user["username"]}

    @app.post("/api/calls/{call_id}/retry")
    def retry(call_id: str, user: Staff):
        return {"state": guarded(staff_actions.retry, own_call(call_id), call_id, user["username"])}

    @app.get("/api/bookings")
    def bookings(user: Staff):
        with connect(settings.db_path) as conn:
            rows = conn.execute(
                "SELECT b.*, c.name AS customer_name, c.phone AS customer_phone, c.address AS customer_address,"
                " c.encrypted AS customer_encrypted, calls.id AS call_id, calls.booked_by AS booked_by"
                " FROM jb_bookings b"
                " JOIN jb_customers c ON c.id = b.customer_id JOIN calls ON calls.id = b.marker"
                " WHERE calls.profile_id=? ORDER BY b.starts_at", (workspace.active_id,)).fetchall()
            notes = {}
            for row in rows:
                notes[row["id"]] = [dict(n) for n in conn.execute(
                    "SELECT body, created_at, encrypted FROM jb_notes WHERE booking_id=? ORDER BY id",
                    (row["id"],))]
        vault = workspace.active.vault
        lang = user["language"]
        home = workspace.active.profile.phone_region
        labels = {s.name: s for s in workspace.active.profile.fields}
        result = []
        for row in rows:
            details = reveal_details(vault, row)
            readable = {}
            for name, value in details.items():
                spec = labels.get(name)
                if spec and spec.type == "choice":
                    value = next((o.labels.get(lang, o.label) for o in spec.options if o.value == value), value)
                readable[name] = value
            person = {name: vault.decrypt_text(row[f"customer_{name}"]) if row["customer_encrypted"]
                      else row[f"customer_{name}"] for name in ("name", "phone", "address")}
            result.append({**{k: v for k, v in dict(row).items() if k not in {"encrypted", "customer_encrypted"}},
                           **{f"customer_{k}": v for k, v in person.items()},
                           "customer_phone_display": display_number(person["phone"], home), "details": readable,
                           "notes": [{"body": reveal_note(vault, n), "created_at": n["created_at"]}
                                     for n in notes[row["id"]]]})
        return {"destination": workspace.active.destination.label,
                "destination_kind": workspace.active.profile.destination.type, "bookings": result,
                "field_labels": {s.name: s.labels.get(lang) for s in workspace.active.profile.fields}}

    # Admin -------------------------------------------------------------------

    @app.get("/api/settings")
    def profile_settings(user: Admin):
        services = workspace.active
        profile = services.profile
        return {
            "profile": profile.model_dump(exclude={"telephony"}),
            "staff_numbers": [mask_number(n) for n in profile.telephony.staff_numbers],
            "destination": services.destination.label,
            "destination_kind": profile.destination.type,
            "notification_channels": services.notifier.channels(),
            "models": model_info(),
            "telephony": {
                "twilio": bool(services.twilio),
                "upload": bool(settings.upload_secret),
                "watched_folder": bool(settings.watch_dir),
                "delete_twilio_recordings": settings.twilio_delete_recordings,
            },
            "encryption": {"keys": len(settings.encryption_keys), "demo_keys": settings.demo_keys},
        }

    @app.get("/api/audit")
    def audit_log(user: Admin, call_id: str | None = None):
        with connect(settings.db_path) as conn:
            rows = entries(conn, call_id=call_id, limit=500)
        return {"entries": [{**row, "at": local_time(row["at"])} for row in rows]}

    @app.post("/api/privacy/export")
    def privacy_export(payload: SubjectRequest, user: Admin):
        try:
            return subjects.export(workspace.active, payload.phone, user["username"],
                                   include_audio=payload.include_audio)
        except subjects.SubjectError as error:
            raise HTTPException(422, str(error)) from None

    @app.post("/api/privacy/delete")
    def privacy_delete(payload: SubjectDeletion, user: Admin):
        if not payload.confirm:
            raise HTTPException(422, "Set confirm to true to delete. This cannot be undone.")
        try:
            return {"deleted": subjects.delete(workspace.active, payload.phone, user["username"],
                                               include_bookings=payload.include_bookings)}
        except subjects.SubjectError as error:
            raise HTTPException(422, str(error)) from None

    @app.post("/api/retention/run")
    def retention_run(user: Admin):
        return {"deleted": purge(workspace.active)}

    # Demo --------------------------------------------------------------------

    def demo_only():
        if not settings.demo:
            raise HTTPException(404, "Demo mode is off.")

    @app.get("/api/demo")
    def demo_info(user: Staff):
        demo_only()
        return {
            "active": workspace.active_id,
            "profiles": [{"id": p.id, "business_name": p.business_name, "business_kind": p.kind_label(user["language"]),
                          "language": p.language} for p in all_profiles().values()],
        }

    @app.post("/api/demo/profile")
    def demo_profile(payload: ProfileChoice, user: Admin):
        demo_only()
        try:
            workspace.switch(payload.profile)
        except ValueError:
            raise HTTPException(422, "Unknown profile.") from None
        with connect(settings.db_path, write=True) as conn:
            audit(conn, user["username"], "demo.profile_switched", profile=payload.profile)
        return {"active": workspace.active_id}

    @app.post("/api/demo/sample-calls")
    def sample_calls(user: Admin, tasks: BackgroundTasks):
        demo_only()
        services = workspace.active
        if getattr(services.stt, "needs_audio", True):
            raise HTTPException(409, "Sample calls need the fake speech provider (RINGBOOK_STT_PROVIDER=fake).")
        fixtures = list(services.stt.fixtures.values())
        shift = recent_shift(fixtures) if fixtures else timedelta(0)
        created = []
        for fixture in fixtures:
            kwargs = call_kwargs(fixture)
            kwargs["started_at"] += shift
            call_id, new = ingest(services, **kwargs)
            if new:
                created.append(call_id)
                run_in_background(tasks, services.profile.id, call_id)
        with connect(settings.db_path, write=True) as conn:
            audit(conn, user["username"], "demo.sample_calls_loaded", count=len(created))
        return {"created": created}

    # Telephony ---------------------------------------------------------------

    async def twilio_form(request: Request):
        form = await request.form()
        params = {key: str(value) for key, value in form.multi_items()}
        url = settings.public_url + request.url.path + (f"?{request.url.query}" if request.url.query else "")
        if not twilio.valid_signature(settings.twilio_auth_token, url, params,
                                      request.headers.get("x-twilio-signature", "")):
            raise HTTPException(403, "Twilio signature does not match.")
        if params.get("AccountSid") != settings.twilio_account_sid:
            raise HTTPException(403, "Unknown Twilio account.")
        return params

    def twiml(body):
        return Response(body, media_type="application/xml")

    def recording_basis(pending):
        if pending is None:
            return "unknown (the call was not seen by the voice webhook)"
        if workspace.active.profile.recording.mode == "consent_first":
            return "caller agreed by key press" if pending["record"] else "unknown"
        return "announced at the start of the call"

    @app.post("/telephony/twilio/voice")
    async def twilio_voice(request: Request):
        params = await twilio_form(request)
        services = workspace.active
        record = services.profile.recording.mode == "announce"
        with connect(settings.db_path, write=True) as conn:
            conn.execute(
                "INSERT OR IGNORE INTO twilio_pending (call_sid, caller_enc, called_number, started_at, record,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (params.get("CallSid", ""), services.vault.encrypt_text(params.get("From")), params.get("To"),
                 now_iso(), int(record), now_iso()),
            )
        return twiml(twilio.answer(services.profile, settings.public_url,
                                   twilio.call_language(services.profile, params.get("From"))))

    @app.post("/telephony/twilio/consent")
    async def twilio_consent(request: Request):
        params = await twilio_form(request)
        profile = workspace.active.profile
        record, detail = twilio.consent_decision(profile, params.get("Digits"))
        record = record and profile.recording.mode == "consent_first"
        with connect(settings.db_path, write=True) as conn:
            conn.execute("UPDATE twilio_pending SET record=?, consent=? WHERE call_sid=?",
                         (int(record), "agreed" if record else f"declined: {detail}", params.get("CallSid")))
        return twiml(twilio.after_consent(profile, settings.public_url, record,
                                          twilio.call_language(profile, params.get("From"))))

    @app.post("/telephony/twilio/urgent")
    async def twilio_urgent(request: Request):
        """The answer to the urgent prompt of a service line: 9 rings the on-call engineer at once."""
        params = await twilio_form(request)
        profile = workspace.active.profile
        call_sid = params.get("CallSid", "")
        urgent = twilio.urgent_pressed(profile, params.get("Digits"))
        with connect(settings.db_path, write=True) as conn:
            pending = conn.execute("SELECT record FROM twilio_pending WHERE call_sid=?", (call_sid,)).fetchone()
            if urgent:
                conn.execute("UPDATE twilio_pending SET urgent=1 WHERE call_sid=?", (call_sid,))
        return twiml(twilio.after_urgent(profile, settings.public_url, record=bool(pending and pending["record"]),
                                         urgent=urgent))

    @app.post("/telephony/twilio/dial-status")
    async def twilio_dial_status(request: Request, tasks: BackgroundTasks):
        """The dialled leg ended. Unanswered calls get a callback item and the voicemail prompt; answered
        calls the caller refused to have recorded get a note for staff."""
        params = await twilio_form(request)
        services = workspace.active
        pipeline = workspace.pipeline(services.profile.id)
        status = params.get("DialCallStatus", "")
        call_sid = params.get("CallSid", "")
        pending = missed.get_pending(services, call_sid)
        if status in twilio.ANSWERED:
            if pending and (pending["consent"] or "").startswith("declined"):
                missed.declined_recording(services, pipeline, params, pending)
            missed.set_outcome(services, call_sid, "answered")
        else:
            call_id, new = missed.missed_call(services, pipeline, params, status or "unreported", pending)
            missed.set_outcome(services, call_sid, status or "unreported")
            if new:
                tasks.add_task(services.notifier.sms_caller, call_id, to_e164(params.get("From"),
                                                                              services.profile.phone_region))
        return twiml(twilio.after_dial(services.profile, settings.public_url, status,
                                       twilio.call_language(services.profile, params.get("From"))))

    @app.post("/telephony/twilio/voicemail", status_code=204)
    async def twilio_voicemail(request: Request, tasks: BackgroundTasks):
        params = await twilio_form(request)
        if params.get("RecordingStatus") != "completed":
            return Response(status_code=204)
        services = workspace.active
        pipeline = workspace.pipeline(services.profile.id)
        call_id = missed.attach_voicemail(services, pipeline, params, missed.get_pending(services, params["CallSid"]))
        if call_id:
            run_in_background(tasks, services.profile.id, call_id)
        return Response(status_code=204)

    @app.post("/telephony/twilio/hangup")
    async def twilio_hangup(request: Request):
        await twilio_form(request)
        return twiml(twilio.twiml("<Hangup/>"))

    @app.post("/telephony/twilio/recording", status_code=204)
    async def twilio_recording(request: Request, tasks: BackgroundTasks):
        params = await twilio_form(request)
        if params.get("RecordingStatus") != "completed":
            return Response(status_code=204)
        services = workspace.active
        call_sid = params.get("CallSid", "")
        with connect(settings.db_path) as conn:
            pending = conn.execute("SELECT * FROM twilio_pending WHERE call_sid=?", (call_sid,)).fetchone()
        started = datetime.fromisoformat(pending["started_at"]) if pending else datetime.now(UTC)
        if not pending:
            started -= timedelta(seconds=int(params.get("RecordingDuration") or 0))
        call_id, new = ingest(
            services, source="twilio", external_id=call_sid,
            caller=services.vault.decrypt_text(pending["caller_enc"]) if pending else None,
            called=pending["called_number"] if pending else None, started_at=started,
            duration=int(params.get("RecordingDuration") or 0),
            meta=missed.urgent_meta({"recording_sid": params.get("RecordingSid"),
                                     "recording_url": params.get("RecordingUrl"),
                                     "dual_channel": params.get("RecordingChannels") == "2",
                                     "recording_basis": recording_basis(pending)}, pending),
        )
        if pending:
            with connect(settings.db_path, write=True) as conn:
                conn.execute("DELETE FROM twilio_pending WHERE call_sid=?", (call_sid,))
        if new:
            run_in_background(tasks, services.profile.id, call_id)
        return Response(status_code=204)

    @app.post("/telephony/upload")
    def upload(
        tasks: BackgroundTasks,
        call_id: Annotated[str, Form(min_length=1, max_length=120)],
        started_at: Annotated[str, Form(max_length=40)],
        duration_seconds: Annotated[int, Form(ge=0, le=6 * 3600)],
        audio: Annotated[UploadFile, File()],
        caller: Annotated[str, Form(max_length=40)] = "",
        called: Annotated[str, Form(max_length=40)] = "",
        dual_channel: Annotated[bool, Form()] = False,
        x_ringbook_timestamp: Annotated[str, Header()] = "",
        x_ringbook_signature: Annotated[str, Header()] = "",
    ):
        data = audio.file.read()
        message = upload_message(call_id, caller, called, started_at, duration_seconds, data)
        problem = verify(settings.upload_secret, x_ringbook_timestamp, message, x_ringbook_signature)
        if problem:
            raise HTTPException(401, f"Upload refused: {problem}.")
        if not data:
            raise HTTPException(422, "The audio file is empty.")
        try:
            started = parse_start(started_at)
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        # A signed request is accepted once. Within the time window a repeat gets the first answer.
        signature = x_ringbook_signature.removeprefix("v1=")
        with connect(settings.db_path, write=True) as conn:
            seen = conn.execute("INSERT OR IGNORE INTO upload_signatures (signature, seen_at) VALUES (?, ?)",
                                (signature, time.time())).rowcount == 0
        if seen:
            with connect(settings.db_path) as conn:
                row = conn.execute("SELECT id FROM calls WHERE source='upload' AND external_id=?",
                                   (call_id,)).fetchone()
            return {"call_id": row["id"] if row else None, "duplicate": True}
        services = workspace.active
        new_id, new = ingest(services, source="upload", external_id=call_id, caller=caller, called=called,
                             started_at=started, duration=duration_seconds, audio=data,
                             meta={"dual_channel": dual_channel})
        if new:
            run_in_background(tasks, services.profile.id, new_id)
        return {"call_id": new_id, "duplicate": not new}

    return app


def app_from_env():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return create_app()
