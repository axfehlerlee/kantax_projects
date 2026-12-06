"""유스케이스가 요구하는 외부 기능의 계약."""

from typing import Protocol
from domain.shipping import MailContact
from domain.activity import Activity, ActivityResult
from domain.calendar_view import CalendarAppointment


class CalendarReader(Protocol):
    def __call__(self, token: str, *, start: str, end: str, calendar_id: str = "primary") -> tuple[list[CalendarAppointment], bool]: ...


class ActivityRepository(Protocol):
    def reserve(self, entry: Activity) -> ActivityResult: ...
    def finish(self, entry: Activity, status: str, provider_id: str = "") -> None: ...
    def recent(self, account: str) -> dict: ...
    def duplicates(self, entry: Activity) -> int: ...
    def legacy_duplicates(self, entry: Activity) -> int: ...


class ContactRepository(Protocol):
    def __call__(self, *, include_samples: bool = False) -> list[MailContact]: ...


class MailTemplateRenderer(Protocol):
    def __call__(self, contact: MailContact, purpose: str, *, language: str,
                 cargo: str, slot: str) -> tuple[str, str]: ...


class MailSender(Protocol):
    def __call__(self, token: str, *, recipient: str, subject: str,
                 body: str, sender: str = "") -> str: ...


class CalendarWriter(Protocol):
    def __call__(self, token: str, *, intent_id: str, topic: str, zone: str,
                 date: str, time: str, duration: str, recipient_email: str,
                 invite: bool, calendar_id: str = "primary"): ...


class AudioTranscriber(Protocol):
    def __call__(self, audio: bytes, media_type: str) -> str: ...


class CalendarBindings(Protocol):
    def claim(self, account: str) -> tuple[str, str, bool]: ...
    def finish(self, account: str, status: str, calendar_id: str = "") -> None: ...


class CalendarCreator(Protocol):
    def __call__(self, token: str) -> str: ...
