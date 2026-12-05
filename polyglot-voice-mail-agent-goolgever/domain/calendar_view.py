"""조회용 Google 일정의 공통 데이터 계약."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CalendarAppointment:
    title: str
    start: str
    end: str
    all_day: bool = False
