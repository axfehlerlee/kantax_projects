"""대시보드의 새 메일 작성, 발송과 발송 후 개인 일정 등록."""

from urllib.parse import parse_qs, urlsplit
from json import dumps
from domain.draft_history import CheckpointConflict, CheckpointMissing
from datetime import datetime
from zoneinfo import ZoneInfo

from domain.errors import CalendarError, MailError
from domain.mail_flow import MailFlow, _schedule
from domain.shipping import purpose_labels
from domain.activity import ActivityUnavailable
from domain.duplicates import DuplicateFound
from adapters.outbound.google_identity import IdentityError
from adapters.outbound.configuration import demo_mode, access_restricted, is_allowed_account
from bootstrap import shipping, mail_actions, activity_repository, calendar_view, voice_calendar, draft_history


def _page(template, status="200 OK", **context):
    return status, [], template.render(**context)


def _back():
    return "303 See Other", [("Location", "/mail/compose")], ""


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


def _save_event(flow, account, identity, environ, approved=""):
    mail_actions.validate_save(flow, sender_id=account.subject)
    token = None if flow.demo else identity.calendar_token(environ, account.csrf)
    try:
        calendar_id = "" if flow.demo else voice_calendar.ensure(token, account.subject)
        mail_actions.save(flow, token=token, sender_id=account.subject, approved=approved, calendar_id=calendar_id)
    except CalendarError as error:
        if error.code == "reconnect":
            identity.forget_calendar_token(environ, token)
        raise
    return _back()


def _owner(account):
    return account.subject or account.owner


def _send(flow, account, token, approved=""):
    draft_history.approve(_owner(account), flow)
    mail_actions.send(flow, token=token, sender_id=account.subject, sender_email=account.email, approved=approved)
    try:
        draft_history.close(_owner(account), flow)
    except ActivityUnavailable:
        flow.history_notice = "메일은 발송됐어요. 초안 이력 갱신 확인이 필요해요. 다시 보내지 마세요."


def checkpoint_request(path, fields, account, workspace, templates, common):
    """현재 계정의 초안 이력 조회·명시적 복원 요청 처리."""
    flow = workspace.mail
    try:
        with workspace.lock:
            if path == "/mail/checkpoints/reopen":
                workspace.mail = draft_history.reopen(_owner(account), fields.get("thread", ""),
                    fields.get("expected_head", ""), shipping.dashboard_contacts(), demo=demo_mode())
                return _back()
            if path in {"/mail/checkpoints/restore", "/mail/checkpoints/command"}:
                if not flow or fields.get("rev") != flow.rev or fields.get("expected_head") != flow.checkpoint_head:
                    raise CheckpointConflict("초안이 변경됐어요. 현재 초안과 이력을 다시 불러와 주세요.")
                if path.endswith("command"):
                    draft_history.command(_owner(account), flow, fields.get("text", ""), fields["expected_head"])
                else:
                    changes = {key: fields[key] for key in ("subject", "body") if fields.get(key)}
                    draft_history.restore(_owner(account), flow, fields.get("checkpoint_id", ""), fields["expected_head"], changes)
                return _back()
            result = draft_history.history(_owner(account), flow, fields.get("thread", ""), demo=demo_mode())
            if path.endswith("/json"):
                return "200 OK", [], dumps(result, ensure_ascii=False)
            allowed = bool(flow and flow.stage == "draft" and not flow.sent and not flow.duplicate
                           and flow.checkpoint_thread == result["thread_id"] and result["status"] == "draft")
            return _page(templates.get_template("checkpoint_history.html"), result=result, flow=flow,
                         restore_allowed=allowed, **common)
    except (ActivityUnavailable, ValueError) as error:
        status = "409 Conflict" if isinstance(error, CheckpointConflict) else "404 Not Found" if isinstance(error, CheckpointMissing) else "503 Service Unavailable" if isinstance(error, ActivityUnavailable) else "422 Unprocessable Content"
        if path.endswith("/json"):
            return status, [], dumps({"error": str(error)}, ensure_ascii=False)
        return _page(templates.get_template("checkpoint_history.html"), status, result=None, flow=flow,
                     restore_allowed=False, notice=str(error), **common)


def _action(flow, fields, account, identity, environ):
    action = fields.get("action", "")
    if flow.duplicate:
        if action == "duplicate_cancel":
            flow.advance(flow.stage)
            return _back()
        if action != "duplicate_continue":
            raise ValueError("중복 내용을 먼저 확인해 주세요.")
        approved = flow.duplicate["fingerprint"]
        if flow.duplicate["kind"] == "calendar":
            if not account.calendar_connected:
                flow.advance("calendar")
                return _save_or_connect(flow, account, identity, environ)
            return _save_event(flow, account, identity, environ, approved)
        if not account.mail_connected:
            flow.advance("draft")
            return _connect(identity, environ, account, "mail")
        token = identity.mail_token(environ, account.csrf)
        try:
            _send(flow, account, token, approved)
        except MailError as error:
            if error.code == "reconnect":
                identity.forget_mail_token(environ, token)
            raise
        return _back()
    if action == "change_recipient" and flow.stage in {"purpose", "draft"}:
        mail_actions.change_recipient(flow, demo=demo_mode())
    elif flow.stage == "recipient" and action == "recipient":
        mail_actions.select_recipient(flow, fields.get("key"))
    elif flow.stage == "purpose" and action == "draft":
        mail_actions.draft(flow, fields)
        draft_history.record(_owner(account), flow)
    elif flow.stage == "draft" and action in {"update", "send", "connect_mail", "change_purpose"}:
        if action == "change_purpose":
            flow.advance("purpose")
            return _back()
        mail_actions.update(flow, fields)
        draft_history.record(_owner(account), flow)
        if action == "connect_mail" or (action == "send" and not flow.demo and not account.mail_connected):
            if not flow.demo:
                return _connect(identity, environ, account, "mail")
        elif action == "send":
            token = None if flow.demo else identity.mail_token(environ, account.csrf)
            try:
                _send(flow, account, token)
            except MailError as error:
                if error.code == "reconnect":
                    identity.forget_mail_token(environ, token)
                raise
    elif action in {"calendar_no", "calendar_yes"} and (
        flow.stage == "sent" or (action == "calendar_yes" and flow.stage == "done" and flow.sent and not flow.saved)
    ):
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
    private = access_restricted()
    common = dict(
        account=account, google_configured=identity.configured,
        integrated="asgi.scope" in environ and not environ.get("voice_mail.dashboard_only"),
        locked=private and not is_allowed_account(account), server_voice=private and not demo_mode(),
    )
    if path.startswith("/mail/checkpoints"):
        return checkpoint_request(path, fields, account, workspace, templates, common)
    dashboard = templates.get_template("work_dashboard.html")
    if path in {"/", "/mail/start"} and private and is_allowed_account(account):
        common["command_example"] = shipping.dashboard_example()
    if path == "/":
        if account.authenticated and not common["locked"] and not demo_mode():
            try:
                common["activity"] = activity_repository.recent(account.email)
                for entry in common["activity"]["entries"]:
                    entry["recorded_at"] = datetime.fromisoformat(entry["created_at"]).astimezone(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d %H:%M KST")
            except ActivityUnavailable as error:
                common["activity_error"] = str(error)
            if account.calendar_connected:
                try:
                    token = identity.calendar_token(environ, account.csrf)
                    calendar_id = voice_calendar.ensure(token, account.subject)
                    common["calendar_month"] = calendar_view.month(token, fields.get("month", ""), fields.get("day", ""), calendar_id=calendar_id)
                except IdentityError as error:
                    common["calendar_error"] = error.message
                except CalendarError as error:
                    if error.code == "reconnect":
                        identity.forget_calendar_token(environ, token)
                        common["account"], _ = identity.session(environ)
                    common["calendar_error"] = ("Google 일정을 불러오지 못했어요. 잠시 후 다시 불러와 주세요."
                                                if error.code in {"unavailable", "rejected", "conflict"} else str(error))
                except ValueError as error:
                    common["calendar_error"] = str(error)
                except ActivityUnavailable as error:
                    common["calendar_error"] = str(error)
        return _page(dashboard, demo=demo_mode(), **common)
    with workspace.lock:
        if path == "/mail/start":
            command = fields.get("command", "").strip()
            try:
                if len(command) > 500:
                    raise ValueError("메일 요청을 500자 안에 입력해 주세요.")
                if fields.get("action") == "choose_recipient":
                    book = matches = shipping.dashboard_contacts()
                    explicit = True
                    command = ""
                else:
                    book, matches, explicit = shipping.interpret_mail_request(command)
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
        except DuplicateFound as error:
            flow.advance(flow.stage)
            flow.duplicate = error.details
            return _back()
        except IdentityError as error:
            return view(error.status, error.message)
        except CheckpointConflict as error:
            return view("409 Conflict", str(error))
        except ActivityUnavailable as error:
            return view("503 Service Unavailable", str(error))
        except MailError as error:
            if error.code == "reconnect":
                common["account"], _ = identity.session(environ)
            statuses = {"uncertain": "502 Bad Gateway", "reconnect": "401 Unauthorized", "permission": "403 Forbidden"}
            return view(statuses.get(error.code, "422 Unprocessable Content"), str(error))
        except CalendarError as error:
            if error.code == "reconnect":
                common["account"], _ = identity.session(environ)
            statuses = {"unavailable": "503 Service Unavailable", "reconnect": "401 Unauthorized",
                        "permission": "403 Forbidden", "conflict": "409 Conflict",
                        "rate_limited": "429 Too Many Requests"}
            return view(statuses.get(error.code, "422 Unprocessable Content"), str(error))
        except ValueError as error:
            return view("422 Unprocessable Content", str(error))
