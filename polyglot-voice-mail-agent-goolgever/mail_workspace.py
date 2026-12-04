"""대시보드의 새 메일 작성, 발송과 발송 후 개인 일정 등록."""

from dataclasses import dataclass, field
from datetime import date as Date, time as Time
import os
from secrets import token_urlsafe
from urllib.parse import parse_qs, urlsplit

from google_events import CalendarError, create_calendar_event
from google_identity import IdentityError, is_owner, owner_email
from google_mail import MailError, send_google_mail
from shipping_mail import MailContact, interpret_mail_request, dashboard_contacts, dashboard_example, make_draft, purpose_labels


@dataclass
class MailFlow:
    candidates: list[MailContact]
    demo: bool
    stage: str = "recipient"
    original_request: str = ""
    directory_fallback: bool = False
    rev: str = field(default_factory=lambda: token_urlsafe(18))
    contact: MailContact | None = None
    purpose: str = ""
    subject: str = ""
    body: str = ""
    date: str = ""
    time: str = ""
    zone: str = "Asia/Tokyo"
    duration: str = "30"
    cargo: str = ""
    sent: bool = False
    saved: bool = False
    sender: str = ""
    calendar_attempt: tuple | None = None
    calendar_oauth_state: str = ""
    event_id: str = field(default_factory=lambda: token_urlsafe(24))

    def advance(self, stage):
        self.stage = stage
        self.calendar_oauth_state = ""
        self.rev = token_urlsafe(18)


def demo_mode():
    setting = os.getenv("VOICE_MAIL_MODE", "").strip().lower()
    return setting != "live" if setting else not os.getenv("VOICE_MAIL_CONTACTS_FILE", "").strip()


def _page(template, status="200 OK", **context):
    return status, [], template.render(**context)


def _back():
    return "303 See Other", [("Location", "/mail/compose")], ""


def _schedule(fields, flow):
    day = fields.get("date", flow.date).strip()
    clock = fields.get("time", flow.time).strip()
    zone = fields.get("zone", flow.zone)
    duration = fields.get("duration", flow.duration).strip()
    if zone not in {"Asia/Seoul", "Asia/Tokyo"}:
        raise ValueError("서울과 도쿄 중 기준 지역을 선택해 주세요.")
    if not duration.isascii() or not duration.isdecimal() or len(duration) > 4 or not 1 <= int(duration) <= 1440:
        raise ValueError("소요 시간은 1분에서 1440분 사이로 입력해 주세요.")
    if bool(day) != bool(clock):
        raise ValueError("날짜와 시각을 함께 입력해 주세요.")
    if day:
        try:
            if Date.fromisoformat(day).isoformat() != day or Time.fromisoformat(clock).isoformat(timespec="minutes") != clock or len(clock) != 5:
                raise ValueError
        except ValueError:
            raise ValueError("미팅 날짜와 시작 시각을 확인해 주세요.") from None
    return day, clock, zone, str(int(duration))


def _store_text(flow, fields):
    subject = fields.get("subject", flow.subject).strip()
    body = fields.get("body", flow.body).strip().replace("\r\n", "\n")
    if not subject or len(subject) > 240 or any(ord(ch) < 32 or ord(ch) == 127 for ch in subject):
        raise ValueError("메일 제목은 한 줄로 240자 안에 입력해 주세요.")
    if not body or len(body) > 12000 or "\x00" in body:
        raise ValueError("메일 본문을 12000자 안에 입력해 주세요.")
    flow.subject, flow.body = subject, body


def _connect(identity, environ, account, permission):
    return identity.handle(
        dict(environ, PATH_INFO="/auth/google/" + permission),
        {"csrf": account.csrf, "return_to": "/mail/compose"},
    )


def _save_or_connect(flow, account, identity, environ):
    if flow.demo or account.calendar_connected:
        return _save_event(flow, account, identity, environ)
    status, headers, body = _connect(identity, environ, account, "calendar")
    if status.startswith("303"):
        target = dict(headers).get("Location", "")
        flow.calendar_oauth_state = parse_qs(urlsplit(target).query).get("state", [""])[0]
    return status, headers, body


def _save_event(flow, account, identity, environ):
    booking = (account.subject, flow.date, flow.time, flow.zone, flow.duration)
    if flow.calendar_attempt and flow.calendar_attempt != booking:
        raise ValueError("직전 요청과 같은 시각과 계정으로 일정 저장 결과를 확인해 주세요.")
    if not flow.demo:
        if account.subject != flow.sender:
            raise ValueError("메일을 발송한 Google 계정으로 일정을 추가해 주세요.")
        token = identity.calendar_token(environ, account.csrf)
        try:
            create_calendar_event(token, intent_id=flow.event_id, topic=flow.subject, zone=flow.zone,
                                  date=flow.date, time=flow.time, duration=flow.duration,
                                  recipient_email=flow.contact.email, invite=False)
        except CalendarError as error:
            if error.code in {"unavailable", "conflict"}:
                flow.calendar_attempt = booking
            if error.code == "reconnect":
                identity.forget_calendar_token(environ, token)
            raise
    flow.saved = True
    flow.advance("done")
    return _back()


def _action(flow, fields, account, identity, environ):
    action = fields.get("action", "")
    if action == "change_recipient" and flow.stage in {"purpose", "draft"}:
        flow.candidates = dashboard_contacts()
        flow.contact = None
        flow.purpose = flow.subject = flow.body = ""
        flow.demo = demo_mode()
        flow.advance("recipient")
    elif flow.stage == "recipient" and action == "recipient":
        chosen = next((c for c in flow.candidates if c.key == fields.get("key")), None)
        if chosen is None:
            raise ValueError("표시된 주소록에서 수신자를 선택해 주세요.")
        flow.demo = flow.demo or bool(chosen.sample_nationality)
        flow.contact = chosen
        flow.advance("purpose")
    elif flow.stage == "purpose" and action == "draft":
        purpose = fields.get("purpose", "")
        if purpose not in purpose_labels:
            raise ValueError("메일에 사용할 용건을 선택해 주세요.")
        day, clock, zone, duration = _schedule(fields, flow)
        cargo = fields.get("cargo", "").strip()
        if len(cargo) > 300 or any(ord(ch) < 32 for ch in cargo):
            raise ValueError("선적 물품을 한 줄로 300자 안에 입력해 주세요.")
        subject, body = make_draft(flow.contact, purpose, date=day, time=clock, zone=zone, duration=duration, cargo=cargo)
        flow.date, flow.time, flow.zone, flow.duration = day, clock, zone, duration
        flow.purpose, flow.cargo, flow.subject, flow.body = purpose, cargo, subject, body
        flow.advance("draft")
    elif flow.stage == "draft" and action in {"update", "send", "connect_mail", "change_purpose"}:
        if action == "change_purpose":
            flow.advance("purpose")
            return _back()
        _store_text(flow, fields)
        flow.advance("draft")
        if action == "connect_mail" or (action == "send" and not flow.demo and not account.mail_connected):
            if not flow.demo:
                return _connect(identity, environ, account, "mail")
        elif action == "send":
            if not flow.demo:
                token = identity.mail_token(environ, account.csrf)
                # 응답 유실 뒤 동일 초안의 중복 발송 방지
                flow.advance("uncertain")
                try:
                    send_google_mail(token, recipient=flow.contact.email, sender=account.email,
                                     subject=flow.subject, body=flow.body)
                except MailError as error:
                    if error.code != "uncertain":
                        flow.advance("draft")
                    if error.code == "reconnect":
                        identity.forget_mail_token(environ, token)
                    raise
            flow.sent = True
            flow.sender = account.subject
            flow.advance("sent")
    elif flow.stage == "sent" and action in {"calendar_no", "calendar_yes"}:
        if action == "calendar_no":
            flow.advance("done")
        else:
            flow.advance("calendar")
    elif flow.stage == "calendar" and action in {"calendar_no", "calendar_save", "connect_calendar"}:
        if action == "calendar_no":
            if flow.calendar_attempt:
                raise ValueError("이전 등록 결과가 불확실해요. 같은 일정으로 다시 확인해 주세요.")
            flow.advance("done")
            return _back()
        day, clock, zone, duration = _schedule(fields, flow)
        if not day:
            raise ValueError("일정에 넣을 날짜와 시각을 입력해 주세요.")
        if flow.calendar_attempt and (account.subject, day, clock, zone, duration) != flow.calendar_attempt:
            raise ValueError("직전 요청과 같은 시각과 계정으로 다시 확인해 주세요.")
        flow.date, flow.time, flow.zone, flow.duration = day, clock, zone, duration
        flow.advance("calendar")
        return _save_or_connect(flow, account, identity, environ)
    else:
        raise ValueError("현재 화면에 표시된 항목을 선택해 주세요.")
    return _back()


def mail_request(path, fields, environ, account, workspace, identity, templates):
    private = bool(owner_email())
    common = dict(
        account=account, google_configured=identity.configured,
        integrated="asgi.scope" in environ and not environ.get("voice_mail.dashboard_only"),
        locked=private and not is_owner(account), server_voice=private and not demo_mode(),
    )
    dashboard = templates.get_template("work_dashboard.html")
    if path in {"/", "/mail/start"} and private and is_owner(account):
        common["command_example"] = dashboard_example()
    if path == "/":
        return _page(dashboard, demo=demo_mode(), **common)
    with workspace.lock:
        if path == "/mail/start":
            command = fields.get("command", "").strip()
            try:
                if len(command) > 500:
                    raise ValueError("메일 요청을 500자 안에 입력해 주세요.")
                if fields.get("action") == "choose_recipient":
                    book = matches = dashboard_contacts()
                    explicit = True
                    command = ""
                else:
                    book, matches, explicit = interpret_mail_request(command)
                if not book:
                    raise ValueError("주소록이 비어 있어요. 수신자를 등록해 주세요.")
            except ValueError as error:
                return _page(dashboard, "422 Unprocessable Content", demo=demo_mode(), command=command, notice=str(error), **common)
            workspace.mail = MailFlow(candidates=matches or book, demo=demo_mode(), original_request=command,
                                      directory_fallback=not matches, stage="recipient" if explicit else "clarify")
            return _back()
        flow = workspace.mail
        if not flow:
            return "303 See Other", [("Location", "/")], ""
        compose = templates.get_template("mail_compose.html")

        def view(status="200 OK", notice=""):
            return _page(compose, status, flow=flow, notice=notice, purposes=purpose_labels, **common)

        if path == "/mail/compose":
            return view()
        returning_from_consent = path == "/mail/finish-calendar"
        if returning_from_consent:
            if flow.stage != "calendar" or not flow.calendar_oauth_state or fields.get("state") != flow.calendar_oauth_state:
                return _back()
            flow.calendar_oauth_state = ""
        elif fields.get("rev") != flow.rev:
            return view("409 Conflict", "이미 처리했거나 다른 탭에서 바뀐 초안이에요. 현재 내용을 확인해 주세요.")
        if fields.get("action") == "cancel_draft" and flow.stage in {"clarify", "recipient", "purpose", "draft"}:
            workspace.mail = None
            return "303 See Other", [("Location", "/")], ""
        if flow.stage == "clarify":
            if fields.get("action") == "dismiss_request":
                workspace.mail = None
                return "303 See Other", [("Location", "/")], ""
            if fields.get("action") == "confirm_request":
                flow.advance("recipient")
                return _back()
        try:
            if returning_from_consent:
                return _save_event(flow, account, identity, environ)
            status, headers, content = _action(flow, fields, account, identity, environ)
            if status.startswith(("4", "5")):
                return view(status, content)
            return status, headers, content
        except IdentityError as error:
            return view(error.status, error.message)
        except MailError as error:
            if error.code == "reconnect":
                common["account"], _ = identity.session(environ)
            statuses = {"uncertain": "502 Bad Gateway", "reconnect": "401 Unauthorized", "permission": "403 Forbidden"}
            return view(statuses.get(error.code, "422 Unprocessable Content"), str(error))
        except CalendarError as error:
            if error.code == "reconnect":
                common["account"], _ = identity.session(environ)
            statuses = {"unavailable": "503 Service Unavailable", "reconnect": "401 Unauthorized",
                        "permission": "403 Forbidden", "conflict": "409 Conflict"}
            return view(statuses.get(error.code, "422 Unprocessable Content"), str(error))
        except ValueError as error:
            return view("422 Unprocessable Content", str(error))
