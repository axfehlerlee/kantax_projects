"""JSON 파일·비공개 설정·합성 주소록의 읽기 어댑터."""

import json
import os
from pathlib import Path
from domain.shipping import _read_contact

def _sample_contacts():
    rows = json.loads((Path(__file__).resolve().parents[2] / "data" / "sample_contacts.json").read_text(encoding="utf-8"))
    return [_read_contact(row, sample=True) for row in rows]

def _address_book(*, include_samples=False):
    location = os.environ.get("VOICE_MAIL_CONTACTS_FILE", "").strip()
    configured_json = os.environ.get("VOICE_MAIL_CONTACTS_JSON", "").strip()
    if not location and not configured_json:
        return _sample_contacts()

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
    if include_samples:
        existing = {entry.key for entry in result}
        result.extend(entry for entry in _sample_contacts() if entry.key not in existing)
    return result
