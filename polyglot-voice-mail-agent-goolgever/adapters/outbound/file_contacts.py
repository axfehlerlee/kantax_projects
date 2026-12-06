"""JSON 파일·비공개 설정·합성 주소록의 읽기 어댑터."""

import json
import os
from dataclasses import replace
from pathlib import Path
from domain.shipping import _read_contact
from adapters.outbound.google_mail import deliverable_mailbox


def _test_inbox(entries):
    """원래 연락처 식별값을 유지한 명시적 테스트 수신함 연결."""
    try:
        countries = json.loads(os.getenv("VOICE_MAIL_CONTACT_COUNTRIES_JSON", "{}"))
        if not isinstance(countries, dict) or any(not isinstance(k, str) or v not in {"KR", "JP", "US", "DE", "FR", "ES"} for k, v in countries.items()):
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("연락처별 메일 언어 설정을 확인해 주세요.") from None
    entries = [replace(entry, country=countries.get(entry.key, entry.country)) for entry in entries]
    recipient = os.getenv("VOICE_MAIL_TEST_RECIPIENT", "").strip()
    if not recipient:
        return entries
    if not deliverable_mailbox(recipient):
        raise ValueError("실제 테스트 메일을 받을 단일 수신 주소를 설정해 주세요.")
    return [replace(entry, email=recipient, source_key=entry.key, test_delivery=True) for entry in entries]

def _sample_contacts():
    rows = json.loads((Path(__file__).resolve().parents[2] / "data" / "sample_contacts.json").read_text(encoding="utf-8"))
    return [_read_contact(row, sample=True) for row in rows]

def _address_book(*, include_samples=False):
    location = os.environ.get("VOICE_MAIL_CONTACTS_FILE", "").strip()
    configured_json = os.environ.get("VOICE_MAIL_CONTACTS_JSON", "").strip()
    if not location and not configured_json:
        return _test_inbox(_sample_contacts())

    try:
        if location:
            with Path(location).expanduser().open("rb") as source:
                raw = source.read(1_048_577)
        else:
            raw = configured_json.encode("utf-8")
        if len(raw) > 1_048_576:
            raise ValueError
        rows = json.loads(raw)
        if not isinstance(rows, list):
            raise ValueError
        result = [_read_contact(row) for row in rows]
        if len({entry.key for entry in result}) != len(result):
            raise ValueError
    except (OSError, UnicodeError, ValueError, KeyError, RecursionError, RuntimeError):
        raise ValueError("회사 주소록을 읽을 수 없어요. 주소록 파일 설정을 확인해 주세요.") from None
    if include_samples or os.getenv("VOICE_MAIL_TEST_RECIPIENT", "").strip():
        existing = {entry.key for entry in result}
        result.extend(entry for entry in _sample_contacts() if entry.key not in existing)
    return _test_inbox(result)
