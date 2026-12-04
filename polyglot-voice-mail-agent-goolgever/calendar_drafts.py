from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from secrets import token_urlsafe
from threading import Lock
from time import monotonic
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from mail_workspace import MailFlow


@dataclass
class ReviewedMeeting:
    values: dict
    email_subject: str
    recipient: tuple
    times: dict
    intent_id: str = field(default_factory=lambda: token_urlsafe(24))
    # 재시도 시 고정할 계정 식별자·초대 여부·이메일
    booking: tuple | None = None
    saved: bool = False
    active: bool = True


@dataclass
class MeetingWorkspace:
    mail: MailFlow | None = None
    editor: dict = field(default_factory=dict)
    reviewed: ReviewedMeeting | None = None
    pending_review: str = ""
    lock: Lock = field(default_factory=Lock, repr=False)


class BrowserMeetings:
    """브라우저 세션별 미팅 편집 및 확정본의 한시적 보관."""

    def __init__(self):
        self._items = OrderedDict()
        self._lock = Lock()

    def for_owner(self, owner):
        now = monotonic()
        with self._lock:
            while self._items and next(iter(self._items.values()))[0] <= now:
                self._items.popitem(last=False)
            existing = self._items.pop(owner, None)
            workspace = existing[1] if existing else MeetingWorkspace()
            self._items[owner] = now + 3600, workspace
            if len(self._items) > 512:
                self._items.popitem(last=False)
            return workspace
