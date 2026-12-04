from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

seoul = ZoneInfo("Asia/Seoul")
tokyo = ZoneInfo("Asia/Tokyo")
munich = ZoneInfo("Europe/Berlin")
london = ZoneInfo("Europe/London")
newyork = ZoneInfo("America/New_York")

meeting = datetime(2026, 12, 10, 15, 0)


# 2-1 연계 · 메일 본문에 표시할 현지 미팅 시각 계산
def meeting_times(zone, base_zone=tokyo, *, start_at=None, duration_minutes=30):
    start = (start_at or meeting).replace(tzinfo=base_zone)
    end = start + timedelta(minutes=duration_minutes)
    return (
        start.astimezone(zone).strftime("%Y-%m-%d %H:%M %Z"),
        end.astimezone(zone).strftime("%Y-%m-%d %H:%M %Z"),
    )


def resolve_time_zone(stated_zone=None):
    if stated_zone is not None:
        return stated_zone

    choice = input("기준 시간대를 설정해주세요. (1: 서울, 2: 도쿄): ").strip()
    if choice == "1":
        return seoul
    elif choice == "2":
        return tokyo

    print("잘못된 입력입니다. 기준 시간대를 설정해주세요.")
    return None


if __name__ == "__main__":
    base_zone = resolve_time_zone()
    if base_zone is not None:
        print("수신지(도쿄):", " – ".join(meeting_times(tokyo, base_zone)))
        print("발신지(서울):", " – ".join(meeting_times(seoul, base_zone)))
