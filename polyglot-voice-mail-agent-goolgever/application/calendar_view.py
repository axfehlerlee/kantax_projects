"""월간 날짜·시간 범위와 선택한 날의 일정 구성."""

from calendar import Calendar
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import re
from zoneinfo import ZoneInfo
from application.ports import CalendarReader


SEOUL = ZoneInfo("Asia/Seoul")


@dataclass
class CalendarView:
    reader: CalendarReader

    def month(self, token, month="", selected="", *, today=None, calendar_id=""):
        today = today or datetime.now(SEOUL).date()
        month = month or today.strftime("%Y-%m")
        try:
            if not re.fullmatch(r"\d{4}-\d{2}", month):
                raise ValueError
            first = date.fromisoformat(month + "-01")
            if first.year < 2 or first.year > 9998:
                raise ValueError
            previous = (first - timedelta(days=1)).strftime("%Y-%m")
            after = date(first.year + first.month//12, first.month%12+1, 1)
            current = date.fromisoformat(selected) if selected else today if today.strftime("%Y-%m") == month else first
            if current < first or current >= after:
                raise ValueError
        except (ValueError, OverflowError):
            raise ValueError("조회할 달과 날짜를 다시 선택해 주세요.") from None
        appointments, truncated = self.reader(
            token, start=datetime.combine(first, time.min, SEOUL).isoformat(),
            end=datetime.combine(after, time.min, SEOUL).isoformat(), **({"calendar_id":calendar_id} if calendar_id else {}))
        days = {}
        for week in Calendar(firstweekday=6).monthdatescalendar(first.year, first.month):
            for day in week:
                days[day] = {"iso":day.isoformat(), "number":day.day, "in_month":day.month == first.month,
                             "today":day == today, "selected":day == current, "events":[]}
        for event in appointments:
            try:
                if event.all_day:
                    begins, ends = date.fromisoformat(event.start), date.fromisoformat(event.end)
                else:
                    start, end = datetime.fromisoformat(event.start), datetime.fromisoformat(event.end)
                    if start.tzinfo is None or end.tzinfo is None or end <= start:
                        continue
                    start, end = start.astimezone(SEOUL), end.astimezone(SEOUL)
                    begins, ends = start.date(), (end - timedelta(microseconds=1)).date() + timedelta(days=1)
                if ends <= begins:
                    continue
            except (TypeError, ValueError, OverflowError):
                continue
            for day, cell in days.items():
                if first <= day < after and begins <= day < ends:
                    label = "종일" if event.all_day else (
                        (start.strftime("%H:%M") if day == start.date() else "전날부터") + "–" +
                        (end.strftime("%H:%M") if day == end.date() else "다음날까지"))
                    cell["events"].append({"title":event.title or "제목 없는 일정", "time":label})
        cells = list(days.values())
        return {"month":month, "calendar_id":calendar_id, "title":f"{first.year}년 {first.month}월", "previous":previous,
                "next":after.strftime("%Y-%m"), "weeks":[cells[i:i+7] for i in range(0,len(cells),7)],
                "selected":current.isoformat(), "selected_label":f"{current.month}월 {current.day}일",
                "events":days[current]["events"], "total":len(appointments), "truncated":truncated}
