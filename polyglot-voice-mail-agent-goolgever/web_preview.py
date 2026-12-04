from datetime import date, datetime, time
from json import dumps
import os
from pathlib import Path
from secrets import compare_digest, token_urlsafe
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIServer, make_server
from voice_mail_state import VoiceMailState

from jinja2 import Environment, FileSystemLoader, select_autoescape

from calendar_drafts import BrowserMeetings, ReviewedMeeting
from contacts import _is_single_mailbox, contact_from_choice, contacts
from drafts import build_drafts
from email_topics import english_email_topic, english_title_input
from google_events import CalendarError, create_calendar_event
from google_identity import GoogleIdentity, IdentityError, PrivateRequestHandler, is_owner, owner_email
from meeting_time import meeting, meeting_times, seoul, tokyo
from mail_workspace import demo_mode, mail_request
from voice_transcription import VoiceError, read_command_audio, transcribe_audio

templates = Environment(
    loader=FileSystemLoader(Path(__file__).with_name("templates")),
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
    return templates.get_template("meeting.html").render(
        account=account, google_configured=identity.configured, editor_page=not _editor_demo_mode(),
        contacts=contacts, server_voice=bool(owner_email()) and not demo_mode() and is_owner(account),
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
    if path in ("/meeting", "/edit"):
        if workspace is not None:
            with workspace.lock:
                if path == "/meeting" and not fields and workspace.editor:
                    values = workspace.editor.copy()
                elif path == "/edit" and _valid_csrf(account, fields):
                    workspace.editor = values.copy()
                    workspace.pending_review = ""
                    if workspace.reviewed:
                        workspace.reviewed.active = False
        return meeting_page(values, account=account)

    legacy_preview = method == "GET" and path == "/preview"
    if legacy_preview:
        # 기존 수신자·지역 선택 링크의 예시 일정
        values = {
            **FORM_DEFAULTS,
            "recipient": values["recipient"],
            "zone": values["zone"],
            "date": meeting.date().isoformat(),
            "time": meeting.strftime("%H:%M"),
            "topic": "Shipping schedule",
        }

    topic = values["topic"]
    # 2-4 연계 · 주제 변경 시 이전 영문 제목 초기화
    if values["email_topic_source"] != topic:
        values["email_topic_source"] = topic
        values["email_topic_en"] = ""
    email_subject = english_email_topic(topic) or english_title_input(
        values["email_topic_en"]
    )
    times, schedule_key, errors = schedule_details(values, email_subject)
    # 2-2 연계 · 화면에서 선택한 번호로 주소록 항목 조회
    contact = contact_from_choice(values["recipient"])
    if not topic:
        errors["topic"] = "미팅 주제를 입력해 주세요."
    elif not email_subject:
        errors["email_topic_en"] = "상대에게 표시할 영문 제목을 입력해 주세요."

    if not legacy_preview:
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
    if not legacy_preview and workspace is not None and _valid_csrf(account, fields):
        with workspace.lock:
            if (not workspace.pending_review or workspace.pending_review != fields.get("review_id")
                    or values != workspace.editor):
                raise StaleReview
            if not workspace.reviewed or workspace.reviewed.values != values:
                workspace.reviewed = ReviewedMeeting(values.copy(), email_subject, contact, times)
            reviewed = workspace.reviewed
            reviewed.active = True
            workspace.editor = values.copy()
    return preview_page(values, email_subject, contact, times, account, reviewed)


def preview_page(values, email_subject, contact, times, account, reviewed, notice=""):
    drafts = ()
    if contact and times and email_subject:
        start, end = times[ZONE_LABELS[tokyo.key]]
        # 2-2 연계 · 선택한 사람의 이름과 이메일을 수동 초안에 반영
        drafts = build_drafts(
            contact[0], contact[2], values["topic"], start, end, email_subject=email_subject
        )
    return templates.get_template("preview.html").render(
        account=account, google_configured=identity.configured, calendar_demo=_editor_demo_mode(), reviewed=reviewed, notice=notice,
        contact=contact,
        zone_label=ZONE_LABELS.get(values["zone"]),
        times=times,
        drafts=drafts,
        values=values,
    )


# 2-1·2-2 연계 · 확정된 수신자와 음성 메일 초안 표시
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
                        account, draft, notice)


def _calendar_request(path, fields, environ, account, workspace):
    with workspace.lock:
        draft = workspace.reviewed
        if not draft or not draft.active:
            return "409 Conflict", [], _status_page("미팅 정보를 다시 확인한 뒤 일정을 저장해 주세요.")
        if path == "/calendar/review":
            return "200 OK", [], _current_page(draft, account)
        if not _valid_csrf(account, fields):
            return "403 Forbidden", [], _status_page("페이지를 다시 열어 저장해 주세요.")
        if fields.get("intent_id") != draft.intent_id:
            return "409 Conflict", [], _status_page("초안이 변경됐어요. 최신 내용을 확인해 주세요.", "/calendar/review")
        if draft.saved:
            return "303 See Other", [("Location", "/calendar/review")], ""

        demo = _editor_demo_mode()
        token = None if demo else identity.calendar_token(environ, fields.get("csrf"))
        choice = fields.get("invite")
        if choice not in {"none", "send"}:
            return "400 Bad Request", [], _current_page(draft, account, "초대 알림 여부를 선택해 주세요.")
        invite = choice == "send"
        email = fields.get("guest_email", "").strip() if invite else draft.recipient[2]
        if invite and (not _is_single_mailbox(email) or (not demo and email.lower().endswith(".example"))):
            return "422 Unprocessable Content", [], _current_page(draft, account, "초대를 받을 실제 이메일 주소를 입력해 주세요.")
        booking = (account.subject, invite, email)
        if draft.booking and draft.booking != booking:
            return "409 Conflict", [], _current_page(draft, account, "이전 저장 요청과 같은 계정과 초대 선택으로 다시 시도해 주세요.")
        values = draft.values
        uncertain_retry = draft.booking is not None
        draft.booking = booking
        if demo:
            draft.saved = True
            return "303 See Other", [("Location", "/calendar/review")], ""
        try:
            create_calendar_event(token, intent_id=draft.intent_id, topic=values["topic"],
                                  zone=values["zone"], date=values["date"], time=values["time"],
                                  duration=values["duration"], recipient_email=email, invite=invite)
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
            }
            return statuses[error.code], [], _current_page(draft, account, str(error))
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
        ("POST", "/mail/action"), ("GET", "/preview"), ("POST", "/preview"), ("POST", "/edit"),
        ("POST", "/review"), ("GET", "/calendar/review"), ("POST", "/calendar/save"),
    }:
        return "404 Not Found", [], _status_page("페이지를 찾을 수 없어요.")
    account, headers = identity.session(environ)
    if owner_email() and not is_owner(account) and path != "/":
        return "403 Forbidden", headers, _status_page("대시보드에서 실습용 Google 계정으로 로그인해 주세요.")
    if method == "POST" and origin != local_origin:
        headers = []
    workspace = meetings.for_owner(account.owner)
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
    if demo_mode() or not is_owner(account):
        return "403 Forbidden", [], {"error": "실습용 Google 계정으로 로그인해 주세요."}
    if not _valid_csrf(account, {"csrf": environ.get("HTTP_X_CSRF_TOKEN", "")}):
        return "403 Forbidden", [], {"error": "화면을 새로 열고 다시 말해 주세요."}
    try:
        audio, media_type = read_command_audio(environ)
        return "200 OK", [], {"text": transcribe_audio(audio, media_type)}
    except VoiceError as error:
        return f"{error.status.value} {error.status.phrase}", [], {"error": str(error)}


def app(environ, start_response):
    if environ.get("PATH_INFO") == "/mail/transcribe":
        status, headers, payload = _voice_request(environ)
        page = dumps(payload, ensure_ascii=False)
        media_type = "application/json"
    else:
        status, headers, page = _dispatch(environ)
        media_type = "text/html"
    referrer_policy = "no-referrer" if environ.get("PATH_INFO", "").startswith("/auth/google/") else "same-origin"
    headers.extend([("Content-Type", media_type + "; charset=utf-8"), ("Cache-Control", "no-store"),
                    ("Referrer-Policy", referrer_policy), ("X-Frame-Options", "DENY"),
                    ("X-Content-Type-Options", "nosniff")])
    start_response(status, headers)
    return [page.encode("utf-8")]


class PreviewServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


if __name__ == "__main__":
    with make_server("127.0.0.1", 8000, app, server_class=PreviewServer, handler_class=PrivateRequestHandler) as server:
        print(f"브라우저에서 {identity.origin or 'http://127.0.0.1:8000'} 을 열어주세요.")
        server.serve_forever()
