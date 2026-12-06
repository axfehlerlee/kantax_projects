"""계정별 음성 일정 캘린더의 생성·재사용 제어."""

from dataclasses import dataclass
from application.ports import CalendarBindings, CalendarCreator
from domain.errors import CalendarError


@dataclass
class VoiceCalendar:
    bindings: CalendarBindings
    creator: CalendarCreator

    def ensure(self, token, account):
        status, calendar_id, claimed = self.bindings.claim(account)
        if status == "ready" and calendar_id and calendar_id != "primary":
            return calendar_id
        if not claimed:
            raise CalendarError("setup_pending")
        try:
            calendar_id = self.creator(token)
            if not isinstance(calendar_id, str) or not calendar_id or calendar_id == "primary":
                raise CalendarError("unavailable")
        except CalendarError as error:
            self.bindings.finish(account, "uncertain" if error.code in {"unavailable", "conflict"} else "failed")
            raise
        self.bindings.finish(account, "ready", calendar_id)
        return calendar_id
