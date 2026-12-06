"""확인한 미팅 정보로 지정한 Google Calendar에 일정 등록.

https://developers.google.com/workspace/calendar/api/v3/reference/events/insert
https://developers.google.com/workspace/calendar/api/v3/reference/events/get
https://developers.google.com/workspace/calendar/api/guides/errors
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode, quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from domain.contacts import _is_single_mailbox
from domain.calendar_view import CalendarAppointment


EVENTS_PATH = "/calendar/v3/calendars/primary/events"
INTENT_PROPERTY = "polyglotCalendarIntent"
SOURCE_PROPERTY = "polyglotSource"
VOICE_CALENDAR_NAME = "Polyglot 음성 일정"
from domain.errors import CalendarError


def _events_path(calendar_id):
    if not isinstance(calendar_id, str) or not calendar_id or len(calendar_id) > 1024:
        raise CalendarError("invalid_meeting")
    return "/calendar/v3/calendars/" + quote(calendar_id, safe="") + "/events"


def create_voice_calendar(access_token):
    """음성 일정 전용 보조 캘린더 생성과 Google 식별값 반환."""
    if not isinstance(access_token, str) or not access_token or not access_token.isascii() or not access_token.isprintable() or " " in access_token:
        raise CalendarError("reconnect")
    status, resource = _request(access_token, "POST", "/calendar/v3/calendars", {
        "summary": VOICE_CALENDAR_NAME, "timeZone": "Asia/Seoul",
        "description": "Meeting events created with the Polyglot voice mail dashboard.",
    })
    _require_success(status, resource)
    calendar_id = resource.get("id")
    if not isinstance(calendar_id, str) or not calendar_id or calendar_id == "primary":
        raise CalendarError("unavailable")
    return calendar_id


def list_calendar_events(access_token, *, start, end, calendar_id="primary"):
    """지정한 캘린더의 조회 범위 내 반복·종일 일정 읽기.

    https://developers.google.com/workspace/calendar/api/v3/reference/events/list
    """
    if not isinstance(access_token, str) or not access_token or not access_token.isascii() or not access_token.isprintable() or " " in access_token:
        raise CalendarError("reconnect")
    result, page = [], ""
    for _ in range(10):
        query = {"timeMin":start, "timeMax":end, "timeZone":"Asia/Seoul", "singleEvents":"true",
                 "orderBy":"startTime", "maxResults":"250", "showDeleted":"false",
                 "fields":"items(summary,start,end,status),nextPageToken"}
        if page:
            query["pageToken"] = page
        if calendar_id != "primary":
            query["privateExtendedProperty"] = SOURCE_PROPERTY + "=voice-mail"
        status, payload = _request(access_token, "GET", _events_path(calendar_id) + "?" + urlencode(query))
        _require_success(status, payload)
        items = payload.get("items", [])
        if not isinstance(items, list):
            raise CalendarError("unavailable")
        for item in items:
            if not isinstance(item, dict) or item.get("status") == "cancelled":
                continue
            first, last = item.get("start"), item.get("end")
            title = item.get("summary", "제목 없는 일정")
            if not isinstance(first, dict) or not isinstance(last, dict) or not isinstance(title, str):
                continue
            all_day = "date" in first
            key = "date" if all_day else "dateTime"
            if not isinstance(first.get(key), str) or not isinstance(last.get(key), str):
                continue
            result.append(CalendarAppointment(title[:500], first[key], last[key], all_day))
        page = payload.get("nextPageToken", "")
        if not page:
            return result, False
        if not isinstance(page, str):
            raise CalendarError("unavailable")
    return result, True

@dataclass(frozen=True)
class CalendarEventResult:
    event_id: str
    reconciled: bool


def _event_times(zone, date, time, duration):
    try:
        tz = ZoneInfo(zone)
        local = datetime.fromisoformat(f"{date}T{time}")
        if local.tzinfo or local.isoformat(timespec="minutes") != f"{date}T{time}":
            raise ValueError
        if type(duration) not in (int, str) or not 1 <= (minutes := int(duration)) <= 1440:
            raise ValueError
        start = local.replace(tzinfo=tz)
        # 서머타임 전환 시 생략되거나 두 번 나타나는 현지 시각 판별
        if start.utcoffset() != start.replace(fold=1).utcoffset():
            raise ValueError
        end = (start.astimezone(UTC) + timedelta(minutes=minutes)).astimezone(tz)
    except (ValueError, TypeError, OverflowError, ZoneInfoNotFoundError):
        raise CalendarError("invalid_meeting") from None
    return (
        {"dateTime": start.isoformat(), "timeZone": zone},
        {"dateTime": end.isoformat(), "timeZone": zone},
    )


def _request(access_token, method, path, body=None):
    headers = {"Authorization": "Bearer " + access_token, "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    connection = HTTPSConnection("www.googleapis.com", timeout=10)
    try:
        connection.request(method, path, body=data, headers=headers)
        response = connection.getresponse()
        status = response.status
        raw = response.read(1024 * 1024)
    except (OSError, HTTPException):
        raise CalendarError("unavailable") from None
    finally:
        connection.close()
    try:
        resource = json.loads(raw)
    except (ValueError, RecursionError):
        resource = {}
    return status, resource if isinstance(resource, dict) else {}


def _require_success(status, resource):
    if 200 <= status < 300:
        return
    if status == 401:
        raise CalendarError("reconnect")
    if status == 403:
        error = resource.get("error")
        reasons = error.get("errors") if isinstance(error, dict) else None
        if isinstance(reasons, list) and any(
            isinstance(item, dict) and item.get("reason") in
            ("rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded")
            for item in reasons
        ):
            raise CalendarError("rate_limited")
        raise CalendarError("permission")
    if status == 429:
        raise CalendarError("rate_limited")
    if status in (404, 408) or status >= 500:
        raise CalendarError("unavailable")
    raise CalendarError("rejected")


def _same_event(existing, expected):
    if (existing.get("id") != expected["id"] or existing.get("summary") != expected["summary"]
            or existing.get("status") == "cancelled" or existing.get("attendeesOmitted")
            or existing.get("recurrence")):
        return False
    try:
        marker = existing["extendedProperties"]["private"][INTENT_PROPERTY]
        if marker != expected["extendedProperties"]["private"][INTENT_PROPERTY]:
            return False
        for key in ("start", "end"):
            returned = existing[key]
            if returned.get("timeZone", expected[key]["timeZone"]) != expected[key]["timeZone"]:
                return False
            if datetime.fromisoformat(returned["dateTime"]) != datetime.fromisoformat(expected[key]["dateTime"]):
                return False
        actual = [guest["email"].casefold() for guest in existing.get("attendees", [])]
        wanted = [guest["email"].casefold() for guest in expected.get("attendees", [])]
        return actual == wanted
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def create_calendar_event(
    access_token: str, *, intent_id: str, topic: str, zone: str, date: str, time: str,
    duration: int | str, recipient_email: str, invite: bool, calendar_id="primary",
) -> CalendarEventResult:
    """확정한 미팅 1건 등록. 동일 작업 재시도 시 동일한 서버 발급 intent_id 사용."""
    if (not isinstance(access_token, str) or not access_token.isascii()
            or not access_token.isprintable() or " " in access_token or not access_token):
        raise CalendarError("reconnect")
    if (not isinstance(intent_id, str) or not intent_id.strip() or type(invite) is not bool
            or not isinstance(topic, str) or not topic.strip()
            or not isinstance(recipient_email, str) or not _is_single_mailbox(recipient_email)):
        raise CalendarError("invalid_meeting")
    start, end = _event_times(zone, date, time, duration)
    event_id = sha256(("polyglot-calendar-v1/" + intent_id).encode()).hexdigest()
    event = {"id": event_id, "summary": topic, "start": start, "end": end}
    if invite:
        event["attendees"] = [{"email": recipient_email}]
    # 재시도 시 원래 작업과 참석자 선택 대조용 비공개 속성
    fingerprint = json.dumps([intent_id, recipient_email, event], sort_keys=True).encode()
    event["extendedProperties"] = {"private": {INTENT_PROPERTY: sha256(fingerprint).hexdigest(), SOURCE_PROPERTY:"voice-mail"}}
    updates = "all" if invite else "none"
    events_path = _events_path(calendar_id)
    status, resource = _request(access_token, "POST", f"{events_path}?sendUpdates={updates}", event)
    if status == 409:
        query = urlencode({"timeZone": zone})
        status, resource = _request(access_token, "GET", f"{events_path}/{event_id}?{query}")
        _require_success(status, resource)
        if not _same_event(resource, event):
            raise CalendarError("conflict")
        return CalendarEventResult(event_id, reconciled=True)
    _require_success(status, resource)
    if resource.get("id") != event_id:
        raise CalendarError("unavailable")
    return CalendarEventResult(event_id, reconciled=False)


def count_duplicate_events(access_token, *, intent_id, topic, zone, date, time, duration, recipient_email, invite, calendar_id="primary"):
    """같은 제목·시각·참석자·설명·장소의 기존 일정 확인."""
    start, end = _event_times(zone, date, time, duration)
    own_id = sha256(("polyglot-calendar-v1/" + intent_id).encode()).hexdigest()
    expected_guests = {recipient_email.casefold()} if invite else set()
    page, count = "", 0
    for _ in range(10):
        query = {"timeMin":start["dateTime"], "timeMax":end["dateTime"], "singleEvents":"true",
                 "showDeleted":"false", "maxResults":"250",
                 "fields":"items(id,summary,start,end,attendees(email),attendeesOmitted,description,location,status),nextPageToken"}
        if page:
            query["pageToken"] = page
        status, payload = _request(access_token, "GET", _events_path(calendar_id) + "?" + urlencode(query))
        _require_success(status, payload)
        items = payload.get("items", [])
        if not isinstance(items, list):
            raise CalendarError("unavailable")
        for item in items:
            if not isinstance(item, dict) or item.get("id") == own_id or item.get("status") == "cancelled":
                continue
            try:
                matching = (item.get("summary") == topic and not item.get("description") and not item.get("location")
                            and not item.get("attendeesOmitted")
                            and datetime.fromisoformat(item["start"]["dateTime"]) == datetime.fromisoformat(start["dateTime"])
                            and datetime.fromisoformat(item["end"]["dateTime"]) == datetime.fromisoformat(end["dateTime"])
                            and {guest["email"].casefold() for guest in item.get("attendees", [])} == expected_guests)
            except (KeyError, TypeError, ValueError, AttributeError):
                matching = False
            count += bool(matching)
        page = payload.get("nextPageToken", "")
        if not page:
            return count
        if not isinstance(page, str):
            raise CalendarError("unavailable")
    raise CalendarError("unavailable")
