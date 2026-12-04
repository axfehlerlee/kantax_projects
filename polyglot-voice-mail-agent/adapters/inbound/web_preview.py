from datetime import date, datetime, time
from json import dumps
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import parse_qs
from wsgiref.simple_server import WSGIServer, make_server
from domain.voice_mail_state import VoiceMailState

from jinja2 import Environment, FileSystemLoader, select_autoescape

from domain.contacts import contact_from_choice, contacts
from domain.drafts import build_drafts
from domain.email_topics import english_email_topic, english_title_input
from domain.meeting_time import meeting, meeting_times, seoul, tokyo

templates = Environment(
    loader=FileSystemLoader((Path(__file__).resolve().parents[2] / "templates")),
    autoescape=select_autoescape(),
)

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
    values, *, dialog=None, times=None, reviewed_schedule="", email_subject=None
):
    return templates.get_template("meeting.html").render(
        contacts=contacts,
        values=values,
        dialog=dialog,
        times=times or {},
        reviewed_schedule=reviewed_schedule,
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


def render_request(path, method, fields):
    values = {
        key: fields.get(key, default).strip() for key, default in FORM_DEFAULTS.items()
    }
    if path in ("/", "/edit"):
        return meeting_page(values)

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
            return meeting_page(
                values,
                dialog=dialog,
                times=times,
                email_subject=email_subject,
                reviewed_schedule=schedule_key if dialog["kind"] == "confirm" else "",
            )

    drafts = ()
    if contact and times and email_subject:
        start, end = times[ZONE_LABELS[tokyo.key]]
        # 2-2 연계 · 선택한 사람의 이름과 이메일을 수동 초안에 반영
        drafts = build_drafts(
            contact[0], contact[2], topic, start, end, email_subject=email_subject
        )
    return templates.get_template("preview.html").render(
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


def app(environ, start_response):
    path = environ.get("PATH_INFO") or "/"
    method = environ.get("REQUEST_METHOD", "GET").upper()
    status = "200 OK"
    if (method, path) not in {
        ("GET", "/"),
        ("GET", "/preview"),
        ("POST", "/preview"),
        ("POST", "/edit"),
        ("POST", "/review"),
    }:
        status, page = "404 Not Found", "페이지를 찾을 수 없어요."
    else:
        try:
            if method == "POST":
                length = int(environ.get("CONTENT_LENGTH") or 0)
                if not 0 <= length <= 65536:
                    raise ValueError
                encoded = environ["wsgi.input"].read(length).decode("utf-8")
            else:
                encoded = environ.get("QUERY_STRING", "")
            data = parse_qs(encoded, keep_blank_values=True, max_num_fields=24)
        except ValueError:
            status, page = "400 Bad Request", "입력한 내용을 확인해 주세요."
        else:
            page = render_request(path, method, {k: v[-1] for k, v in data.items()})
    start_response(
        status,
        [("Content-Type", "text/html; charset=utf-8"), ("Cache-Control", "no-store")],
    )
    return [page.encode("utf-8")]


class PreviewServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def main():
    with make_server("127.0.0.1", 8000, app, server_class=PreviewServer) as server:
        print("브라우저에서 http://127.0.0.1:8000 을 열어주세요.")
        server.serve_forever()
