"""실제 발송 내용의 지문과 중복 확인 상태."""

from hashlib import sha256
import json
import unicodedata


def content_fingerprint(*parts):
    values = [unicodedata.normalize("NFC", str(part).replace("\r\n", "\n")) for part in parts]
    return sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


class DuplicateFound(Exception):
    def __init__(self, kind, fingerprint, count):
        self.details = dict(kind=kind, fingerprint=fingerprint, count=count)


def require_duplicate_confirmation(kind, fingerprint, count, approved=""):
    if count and approved != fingerprint:
        raise DuplicateFound(kind, fingerprint, count)
