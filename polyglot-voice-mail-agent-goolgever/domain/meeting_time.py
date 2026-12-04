from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

seoul = ZoneInfo("Asia/Seoul")
tokyo = ZoneInfo("Asia/Tokyo")
munich = ZoneInfo("Europe/Berlin")
london = ZoneInfo("Europe/London")
newyork = ZoneInfo("America/New_York")

meeting = datetime(2026, 12, 10, 15, 0)


# 메일 본문에 표시할 현지 미팅 시각 계산
def meeting_times(zone, base_zone=tokyo, *, start_at=None, duration_minutes=30):
    start = (start_at or meeting).replace(tzinfo=base_zone)
    end = start + timedelta(minutes=duration_minutes)
    return (
        start.astimezone(zone).strftime("%Y-%m-%d %H:%M %Z"),
        end.astimezone(zone).strftime("%Y-%m-%d %H:%M %Z"),
    )
