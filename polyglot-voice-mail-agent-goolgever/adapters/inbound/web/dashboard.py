from datetime import date, datetime, time
from json import dumps
import os
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIServer, make_server
from domain.voice_mail_state import VoiceMailState

from jinja2 import Environment, FileSystemLoader, select_autoescape

from adapters.outbound.memory_workspaces import BrowserMeetings, ReviewedMeeting
from domain.contacts import _is_single_mailbox
from domain.drafts import build_drafts
from domain.email_topics import english_email_topic, english_title_input
from adapters.outbound.google_events import CalendarError, create_calendar_event
from adapters.outbound.google_identity import GoogleIdentity, IdentityError, PrivateRequestHandler
from domain.meeting_time import meeting_times, seoul, tokyo
from adapters.inbound.web.mail_controller import mail_request
from adapters.outbound.configuration import demo_mode, access_restricted, is_allowed_account
from domain.errors import VoiceError
from domain.activity import Activity, ActivityUnavailable
from adapters.inbound.web.audio_request import read_command_audio
from bootstrap import transcription, activity_journal, activity_repository, shipping, voice_calendar
from adapters.outbound.google_events import count_duplicate_events
from domain.duplicates import content_fingerprint, require_duplicate_confirmation, DuplicateFound

templates = Environment(
    loader=FileSystemLoader(Path(__file__).resolve().parents[3] / "templates"),
    autoescape=select_autoescape(),
)
identity = GoogleIdentity.from_env()
meetings = BrowserMeetings()

ZONES = {zone.key: zone for zone in (seoul, tokyo)}
ZONE_LABELS = {seoul.key: "발신지 · 서울", tokyo.key: "수신지 · 도쿄"}
FORM_DEFAULTS = {
    "recipient": "",
    "zone": "",
    "date": "",
    "time": "",
    "duration": "30",
    "topic": "",
    "email_topic_source": "",
    "email_topic_en": "",
}


def _editor_demo_mode():
    # 독립 미팅 편집기의 명시적 실행 모드
    return os.getenv("VOICE_MAIL_MODE", "").strip().lower() not in {"", "live"}


def _editor_contacts():
    return shipping.meeting_contacts(demo=_editor_demo_mode())


def _editor_contact(value, book):
    contact = next((entry for entry in book if entry.key == value), None)
    if contact is None and _editor_demo_mode() and value.isascii() and value.isdecimal():
        index = int(value) - 1
        contact = book[index] if 0 <= index < len(book) else None
    return contact


def _saved_meeting_values(workspace, account, book):
    """현재 선택과 계정별 실제 저장 이력의 미팅 입력값 복원."""
    values = dict(FORM_DEFAULTS)
    flow = workspace.mail
    if flow and flow.contact and any(entry.key == flow.contact.key for entry in book):
        return {**values, "recipient":flow.contact.key, "topic":flow.subject,
                "date":flow.date, "time":flow.time, "zone":flow.zone, "duration":flow.duration,
                "email_topic_source":flow.subject, "email_topic_en":flow.subject}
    if account and account.authenticated and not _editor_demo_mode():
        try:
            entries = activity_repository.recent(account.email)["entries"]
        except ActivityUnavailable:
            entries = []
        for entry in entries:
            if entry["kind"] == "calendar" and entry["status"] == "succeeded":
                if entry.get("recipient_key"):
                    matches = [person for person in book if person.key == entry["recipient_key"]]
                else:
                    matches = [person for person in book if person.email.casefold() == entry["recipient"].casefold()]
                    if len(matches) != 1 and entry.get("recipient_name"):
                        matches = [person for person in matches if person.name == entry["recipient_name"]]
                contact = matches[0] if len(matches) == 1 else None
                return {**values, "recipient":contact.key if contact else "", "topic":entry["title"],
                        **{key:entry.get(key, values[key]) for key in ("date","time","zone","duration")},
                        "email_topic_source":entry["title"],
                        "email_topic_en":english_email_topic(entry["title"]) or english_title_input(entry["title"]) or ""}
    if len(book) == 1:
        values["recipient"] = book[0].key
    return values


def schedule_details(values, email_subject):
    errors = {}
    zone = ZONES.get(values["zone"])
    if zone is None:
        errors["zone"] = (
            "발신지 서울과 수신지 도쿄 중 어느 지역의 시각인지 선택해 주세요."
        )
    try:
        day = date.fromisoformat(values["date"])
    except ValueError:
        errors["date"] = "미팅 날짜를 확인해 주세요."
    try:
        clock = time.fromisoformat(values["time"])
        if clock.tzinfo is not None or clock.second or clock.microsecond:
            raise ValueError
    except ValueError:
        errors["time"] = "오전·오후를 구분해 시작 시각을 입력해 주세요."
    try:
        minutes = int(values["duration"])
        if not 1 <= minutes <= 1440:
            raise ValueError
    except ValueError:
        errors["duration"] = "미팅 길이를 1~1440분 사이로 입력해 주세요."
    if errors:
        return {}, "", errors

    start = datetime.combine(day, clock)
    try:
        times = {
            ZONE_LABELS[key]: meeting_times(
                city, zone, start_at=start, duration_minutes=minutes
            )
            for key, city in ZONES.items()
        }
    except OverflowError:
        return (
            {},
            "",
            {"date": "종료 날짜를 계산할 수 없어요. 미팅 날짜를 확인해 주세요."},
        )
    reviewed = [
        values["recipient"],
        values["topic"],
        email_subject,
        zone.key,
        start.isoformat(timespec="minutes"),
        minutes,
    ]
    return times, dumps(reviewed, ensure_ascii=False), {}


def meeting_page(
    values, *, dialog=None, times=None, reviewed_schedule="", email_subject=None, account=None,
    review_id="",
):
    book = _editor_contacts()
    return templates.get_template("meeting.html").render(
        account=account, google_configured=identity.configured, editor_page=not _editor_demo_mode(),
        contacts=book, voice_contacts=[{"value":entry.key, "name":entry.name, "company":entry.company,
                                      "email":entry.email, "names":entry.spoken_names,
                                      "company_aliases":entry.company_aliases} for entry in book],
        server_voice=access_restricted() and not demo_mode() and is_allowed_account(account),
        values=values,
        dialog=dialog,
        times=times or {},
        reviewed_schedule=reviewed_schedule,
        review_id=review_id,
        email_subject=email_subject,
    )


def review_dialog(contact, errors):
    if not contact:
        return {"kind": "recipient", "question": "어느 회사의 수신자에게 보낼까요?"}
    if "zone" in errors:
        return {
            "kind": "details",
            "question": "입력한 시각은 어느 지역 기준인가요?",
            "missing": ["zone"],
        }
    if errors.keys() == {"email_topic_en"}:
        return {
            "kind": "details",
            "question": "메일에는 어떤 영문 제목을 쓸까요?",
            "missing": ["email_topic_en"],
            "notices": [errors["email_topic_en"]],
        }
    if errors:
        return {
            "kind": "details",
            "question": "미팅 정보를 알려 주세요.",
            "missing": list(errors),
            "notices": list(errors.values()),
        }
    return {"kind": "confirm", "question": "이 내용으로 메일과 일정 초안을 만들까요?"}


def render_request(path, method, fields, *, account=None, workspace=None):
    values = {
        key: fields.get(key, default).strip() for key, default in FORM_DEFAULTS.items()
    }
    book = _editor_contacts()
    contact = _editor_contact(values["recipient"], book)
    if contact:
        values["recipient"] = contact.key
    if path in ("/meeting", "/edit"):
        if workspace is not None:
            with workspace.lock:
                if path == "/meeting" and not fields and workspace.editor:
                    values = workspace.editor.copy()
                elif path == "/meeting" and not fields:
                    values = _saved_meeting_values(workspace, account, book)
                elif path == "/edit" and _valid_csrf(account, fields):
                    workspace.editor = values.copy()
                    workspace.pending_review = ""
                    if workspace.reviewed:
                        workspace.reviewed.active = False
        return meeting_page(values, account=account)

    topic = values["topic"]
    # 주제 변경 시 이전 영문 제목 초기화
    if values["email_topic_source"] != topic:
        values["email_topic_source"] = topic
        values["email_topic_en"] = ""
    email_subject = english_email_topic(topic) or english_title_input(
        values["email_topic_en"]
    )
    times, schedule_key, errors = schedule_details(values, email_subject)
    if not topic:
        errors["topic"] = "미팅 주제를 입력해 주세요."
    elif not email_subject:
        errors["email_topic_en"] = "상대에게 표시할 영문 제목을 입력해 주세요."

    if method == "POST":
        dialog = review_dialog(contact, errors)
        confirmed = (
            path == "/preview"
            and fields.get("confirm_review") == "1"
            and dialog["kind"] == "confirm"
            and fields.get("reviewed_schedule") == schedule_key
        )
        if not confirmed:
            review_id = ""
            if workspace is not None and _valid_csrf(account, fields):
                with workspace.lock:
                    workspace.editor = values.copy()
                    review_id = token_urlsafe(24) if dialog["kind"] == "confirm" else ""
                    workspace.pending_review = review_id
                    if workspace.reviewed and values != workspace.reviewed.values:
                        workspace.reviewed.active = False
            return meeting_page(
                values,
                account=account,
                review_id=review_id,
                dialog=dialog,
                times=times,
                email_subject=email_subject,
                reviewed_schedule=schedule_key if dialog["kind"] == "confirm" else "",
            )

    reviewed = None
    if method == "POST" and workspace is not None and _valid_csrf(account, fields):
        with workspace.lock:
            if (not workspace.pending_review or workspace.pending_review != fields.get("review_id")
                    or values != workspace.editor):
                raise StaleReview
            if not workspace.reviewed or workspace.reviewed.values != values or workspace.reviewed.recipient != contact:
                workspace.reviewed = ReviewedMeeting(values.copy(), email_subject, contact, times)
            reviewed = workspace.reviewed
            reviewed.active = True
            workspace.editor = values.copy()
    return preview_page(values, email_subject, contact, times, account, reviewed)


def preview_page(values, email_subject, contact, times, account, reviewed, notice=""):
    drafts = ()
    if contact and times and email_subject:
        recipient_zone = tokyo.key if contact.country == "JP" else values["zone"]
        start, end = times[ZONE_LABELS[recipient_zone]]
        # 선택한 사람의 이름과 이메일을 수동 초안에 반영
        drafts = build_drafts(
            contact.name, contact.email, values["topic"], start, end, email_subject=email_subject
        )
    return templates.get_template("preview.html").render(
        account=account, google_configured=identity.configured, calendar_demo=_editor_demo_mode() or bool(contact and contact.sample_nationality and not contact.test_delivery), reviewed=reviewed, notice=notice,
        contact=contact,
        server_voice=access_restricted() and not demo_mode() and is_allowed_account(account),
        zone_label=ZONE_LABELS.get(values["zone"]),
        times=times,
        drafts=drafts,
        values=values,
    )


# 확정된 수신자와 음성 메일 초안 표시
def render_voice_draft(state: VoiceMailState) -> str:
    if not state.get("recipient_email"):
        raise ValueError("받는 사람을 먼저 선택해 주세요.")
    return templates.get_template("voice_draft.html").render(draft=state)


class StaleReview(Exception):
    """이전 탭 또는 수정 전 확인 화면."""


def _valid_csrf(account, fields):
    supplied = fields.get("csrf", "")
    return bool(account and supplied.isascii() and compare_digest(account.csrf, supplied))


def _status_page(message, back="/"):
    return templates.get_template("meeting_status.html").render(message=message, back=back)


def _current_page(draft, account, notice=""):
    return preview_page(draft.values, draft.email_subject, draft.recipient, draft.times,
                        account, draft, notice or draft.history_notice)


def _calendar_request(path, fields, environ, account, workspace):
    with workspace.lock:
        draft = workspace.reviewed
        if not draft or not draft.active:
            return "409 Conflict", [], _status_page("미팅 정보를 다시 확인한 뒤 일정을 저장해 주세요.")
        if path == "/calendar/review":
            if not account.calendar_connected:
                draft.duplicate = None
            return "200 OK", [], _current_page(draft, account)
        if not _valid_csrf(account, fields):
            return "403 Forbidden", [], _status_page("페이지를 다시 열어 저장해 주세요.")
        if fields.get("intent_id") != draft.intent_id:
            return "409 Conflict", [], _status_page("초안이 변경됐어요. 최신 내용을 확인해 주세요.", "/calendar/review")
        if draft.saved:
            return "303 See Other", [("Location", "/calendar/review")], ""

        demo = _editor_demo_mode() or bool(draft.recipient.sample_nationality and not draft.recipient.test_delivery)
        token = None if demo else identity.calendar_token(environ, fields.get("csrf"))
        if draft.duplicate and fields.get("duplicate_action") == "cancel":
            draft.duplicate = None
            return "303 See Other", [("Location", "/calendar/review")], ""
        choice = fields.get("invite")
        if choice not in {"none", "send"}:
            return "400 Bad Request", [], _current_page(draft, account, "초대 알림 여부를 선택해 주세요.")
        invite = choice == "send"
        email = fields.get("guest_email", "").strip() if invite else draft.recipient.email
        if invite and (not _is_single_mailbox(email) or (not demo and email.lower().endswith(".example"))):
            return "422 Unprocessable Content", [], _current_page(draft, account, "초대를 받을 실제 이메일 주소를 입력해 주세요.")
        booking = (account.subject, invite, email)
        if draft.booking and draft.booking != booking:
            return "409 Conflict", [], _current_page(draft, account, "이전 저장 요청과 같은 계정과 초대 선택으로 다시 시도해 주세요.")
        values = draft.values
        uncertain_retry = draft.booking is not None
        if demo:
            draft.booking = booking
            draft.saved = True
            return "303 See Other", [("Location", "/calendar/review")], ""
        try:
            calendar_id = voice_calendar.ensure(token, account.subject)
            fingerprint = content_fingerprint(account.subject, values, invite, email.casefold())
            approved = (draft.duplicate["fingerprint"] if draft.duplicate and fields.get("duplicate_action") == "continue" else "")
            count = count_duplicate_events(token, intent_id=draft.intent_id, topic=values["topic"], zone=values["zone"],
                                           date=values["date"], time=values["time"], duration=values["duration"], recipient_email=email, invite=invite, calendar_id=calendar_id)
            require_duplicate_confirmation("calendar", fingerprint, count, approved)
            draft.duplicate = None
            draft.booking = booking
            entry = Activity(account.email, "calendar", draft.intent_id, values["topic"], email,
                             draft.recipient.name, values["date"], values["time"], values["zone"], values["duration"],
                             calendar_id=calendar_id, recipient_key=draft.recipient.key)
            result = activity_journal.perform(entry, lambda: create_calendar_event(
                token, intent_id=draft.intent_id, topic=values["topic"], zone=values["zone"],
                date=values["date"], time=values["time"], duration=values["duration"],
                recipient_email=email, invite=invite, calendar_id=calendar_id).event_id, retry_safe=True)
            if result.history_pending:
                draft.history_notice = "일정은 저장됐지만 이력 저장 확인이 필요해요."
        except DuplicateFound as error:
            draft.duplicate = {**error.details, "invite":choice, "email":email}
            return "303 See Other", [("Location", "/calendar/review")], ""
        except ActivityUnavailable as error:
            return "503 Service Unavailable", [], _current_page(draft, account, str(error))
        except CalendarError as error:
            if not uncertain_retry and error.code not in {"unavailable", "conflict"}:
                draft.booking = None
            if error.code == "reconnect":
                identity.forget_calendar_token(environ, token)
                account, _ = identity.session(environ)
            statuses = {
                "reconnect": "401 Unauthorized", "permission": "403 Forbidden",
                "invalid_meeting": "422 Unprocessable Content", "conflict": "409 Conflict",
                "rejected": "422 Unprocessable Content", "unavailable": "503 Service Unavailable",
                "rate_limited": "429 Too Many Requests",
            }
            return statuses.get(error.code, "503 Service Unavailable"), [], _current_page(draft, account, str(error))
        draft.saved = True
        return "303 See Other", [("Location", "/calendar/review")], ""


def _request_fields(environ, method):
    if method == "POST":
        length = int(environ.get("CONTENT_LENGTH") or 0)
        # URL 인코딩된 다국어 메일 본문의 최대 전송 크기
        limit = 160_000 if environ.get("PATH_INFO") == "/mail/action" else 65_536
        if not 0 <= length <= limit:
            raise ValueError
        encoded = environ["wsgi.input"].read(length).decode("utf-8")
    else:
        encoded = environ.get("QUERY_STRING", "")
    data = parse_qs(encoded, keep_blank_values=True, max_num_fields=32)
    if any(len(entries) != 1 for entries in data.values()):
        raise ValueError
    return {name: entries[0] for name, entries in data.items()}


def _dispatch(environ):
    path = environ.get("PATH_INFO") or "/"
    method = environ.get("REQUEST_METHOD", "GET").upper()
    origin = environ.get("HTTP_ORIGIN")
    local_origin = f"{environ.get('wsgi.url_scheme', 'http')}://{environ.get('HTTP_HOST', '')}"
    if method == "POST" and (
        (origin is not None and origin != local_origin) or environ.get("HTTP_SEC_FETCH_SITE") == "cross-site"
    ):
        return "403 Forbidden", [], _status_page("같은 미팅 화면에서 다시 시도해 주세요.")
    try:
        fields = _request_fields(environ, method)
    except (ValueError, KeyError):
        return "400 Bad Request", [], _status_page("입력한 내용을 확인해 주세요.")
    if path.startswith("/auth/google/"):
        if path == "/auth/google/login" and "topic" in fields and fields.get("return_to", "/") == "/":
            fields["return_to"] = "/meeting"
        status, headers, message = identity.handle(environ, fields)
        if status.startswith("303") and path == "/auth/google/login" and "topic" in fields:
            account, _ = identity.session(environ)
            if _valid_csrf(account, fields):
                workspace = meetings.for_owner(account.owner)
                with workspace.lock:
                    workspace.editor = {k: fields.get(k, v) for k, v in FORM_DEFAULTS.items()}
        if path == "/auth/google/callback" and status.startswith("303") and dict(headers).get("Location") == "/mail/compose":
            # 인증 시 회전한 세션에서 명시적으로 요청한 일정 저장 재개
            cookie = dict(headers).get("Set-Cookie", "").partition(";")[0]
            callback_env = dict(environ, HTTP_COOKIE=cookie)
            account, _ = identity.session(callback_env)
            status, extra, page = mail_request("/mail/finish-calendar", fields, callback_env, account,
                                               meetings.for_owner(account.owner), identity, templates)
            headers = [(k, v) for k, v in headers if k != "Location"]
            return status, headers + extra, page
        if message:
            account, _ = identity.session(environ)
            workspace = meetings.for_owner(account.owner)
            with workspace.lock:
                back = "/mail/compose" if workspace.mail else "/calendar/review" if workspace.reviewed and workspace.reviewed.active else "/"
            return status, headers, _status_page(message, back)
        return status, headers, ""
    if (method, path) not in {
        ("GET", "/"), ("GET", "/meeting"), ("POST", "/mail/start"), ("GET", "/mail/compose"),
        ("GET", "/mail/checkpoints"), ("GET", "/mail/checkpoints/json"),
        ("POST", "/mail/checkpoints/reopen"), ("POST", "/mail/checkpoints/restore"), ("POST", "/mail/checkpoints/command"),
        ("POST", "/mail/action"), ("GET", "/preview"), ("POST", "/preview"), ("POST", "/edit"),
        ("POST", "/review"), ("GET", "/calendar/review"), ("POST", "/calendar/save"),
    }:
        return "404 Not Found", [], _status_page("페이지를 찾을 수 없어요.")
    account, headers = identity.session(environ)
    if access_restricted() and not is_allowed_account(account) and path != "/":
        return "403 Forbidden", headers, _status_page("대시보드에서 실습용 Google 계정으로 로그인해 주세요.")
    if method == "POST" and origin != local_origin:
        headers = []
    workspace = meetings.for_owner(account.owner)
    if method == "GET" and path == "/preview":
        target = "/calendar/review" if workspace.reviewed and workspace.reviewed.active else "/meeting"
        return "303 See Other", headers + [("Location", target)], ""
    if path == "/" or path.startswith("/mail/"):
        if method == "POST" and not _valid_csrf(account, fields):
            return "403 Forbidden", headers, _status_page("작성 화면을 다시 열어 주세요.")
        status, extra, page = mail_request(path, fields, environ, account, workspace, identity, templates)
        return status, headers + extra, page
    if path.startswith("/calendar/"):
        try:
            status, extra, page = _calendar_request(path, fields, environ, account, workspace)
        except IdentityError as error:
            return error.status, headers, _status_page(error.message, "/calendar/review")
        return status, headers + extra, page
    try:
        page = render_request(path, method, fields, account=account, workspace=workspace)
    except StaleReview:
        return "409 Conflict", headers, _status_page("미팅 정보가 변경됐어요. 최신 내용을 다시 확인해 주세요.")
    except ValueError as error:
        return "503 Service Unavailable", headers, _status_page(str(error), "/")
    return "200 OK", headers, page


def _voice_request(environ):
    if environ.get("REQUEST_METHOD") != "POST":
        return "405 Method Not Allowed", [("Allow", "POST")], {"error": "POST 요청이 필요해요."}
    origin = environ.get("HTTP_ORIGIN")
    if (not identity.origin or origin != identity.origin
            or origin != f"{environ.get('wsgi.url_scheme')}://{environ.get('HTTP_HOST')}"
            or environ.get("HTTP_SEC_FETCH_SITE") == "cross-site"):
        return "403 Forbidden", [], {"error": "대시보드를 다시 열어 주세요."}
    account, _ = identity.session(environ)
    if demo_mode() or not is_allowed_account(account):
        return "403 Forbidden", [], {"error": "실습용 Google 계정으로 로그인해 주세요."}
    if not _valid_csrf(account, {"csrf": environ.get("HTTP_X_CSRF_TOKEN", "")}):
        return "403 Forbidden", [], {"error": "화면을 새로 열고 다시 말해 주세요."}
    try:
        audio, media_type = read_command_audio(environ)
        return "200 OK", [], {"text": transcription.transcribe(audio, media_type)}
    except VoiceError as error:
        return f"{error.status.value} {error.status.phrase}", [], {"error": str(error)}


def app(environ, start_response):
    if environ.get("PATH_INFO") == "/mail/transcribe":
        status, headers, payload = _voice_request(environ)
        page = dumps(payload, ensure_ascii=False)
        media_type = "application/json"
    else:
        status, headers, page = _dispatch(environ)
        media_type = "application/json" if environ.get("PATH_INFO") == "/mail/checkpoints/json" else "text/html"
    referrer_policy = "no-referrer" if environ.get("PATH_INFO", "").startswith("/auth/google/") else "same-origin"
    headers.extend([("Content-Type", media_type + "; charset=utf-8"), ("Cache-Control", "no-store"),
                    ("Referrer-Policy", referrer_policy), ("X-Frame-Options", "DENY"),
                    ("X-Content-Type-Options", "nosniff")])
    start_response(status, headers)
    return [page.encode("utf-8")]


class PreviewServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True
