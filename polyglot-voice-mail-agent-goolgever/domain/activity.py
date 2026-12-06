"""계정별 실제 발송·일정 처리 이력의 데이터 계약."""

from dataclasses import dataclass


class ActivityUnavailable(Exception):
    """영구 이력 저장소 접근 실패."""


@dataclass(frozen=True)
class Activity:
    account: str
    kind: str
    intent: str
    title: str
    recipient: str
    recipient_name: str = ""
    date: str = ""
    time: str = ""
    zone: str = ""
    duration: str = ""
    fingerprint: str = ""
    calendar_id: str = ""
    recipient_key: str = ""


@dataclass(frozen=True)
class ActivityResult:
    status: str
    provider_id: str = ""
    claimed: bool = False


@dataclass(frozen=True)
class OperationResult:
    provider_id: str
    history_pending: bool = False
