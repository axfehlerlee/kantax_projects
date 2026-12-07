"""작성 중인 메일과 승인·발송·일정 상태."""

from dataclasses import dataclass, field
from datetime import date as Date, time as Time
from secrets import token_urlsafe
from domain.shipping import MailContact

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
    sender_email: str = ""
    history_notice: str = ""
    calendar_attempt: tuple | None = None
    calendar_oauth_state: str = ""
    duplicate: dict | None = None
    event_id: str = field(default_factory=lambda: token_urlsafe(24))
    calendar_id: str = ""
    checkpoint_thread: str = ""
    checkpoint_head: str = ""
    checkpoint_owner: str = ""
    checkpoint_demo: bool | None = None

    def advance(self, stage):
        self.stage = stage
        self.duplicate = None
        self.calendar_oauth_state = ""
        self.rev = token_urlsafe(18)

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
