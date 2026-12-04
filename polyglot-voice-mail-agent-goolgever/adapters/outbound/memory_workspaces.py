from collections import OrderedDict
from threading import Lock
from time import monotonic
from domain.calendar import MeetingWorkspace, ReviewedMeeting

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
