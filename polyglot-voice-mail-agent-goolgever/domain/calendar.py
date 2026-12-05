from __future__ import annotations

from dataclasses import dataclass, field
from secrets import token_urlsafe
from threading import Lock
from domain.mail_flow import MailFlow
from domain.shipping import MailContact

@dataclass
class ReviewedMeeting:
    values: dict
    email_subject: str
    recipient: MailContact
    times: dict
    intent_id: str = field(default_factory=lambda: token_urlsafe(24))
    # 재시도 시 고정할 계정 식별자·초대 여부·이메일
    booking: tuple | None = None
    saved: bool = False
    active: bool = True
    history_notice: str = ""
    duplicate: dict | None = None


@dataclass
class MeetingWorkspace:
    mail: MailFlow | None = None
    editor: dict = field(default_factory=dict)
    reviewed: ReviewedMeeting | None = None
    pending_review: str = ""
    lock: Lock = field(default_factory=Lock, repr=False)
