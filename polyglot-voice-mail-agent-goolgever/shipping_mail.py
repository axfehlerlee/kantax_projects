"""선적 미팅 메일의 수신자 조회와 용건별 초안 생성."""

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize

from contacts import _is_single_mailbox, contacts
from meeting_time import meeting_times, seoul, tokyo


purpose_labels = {"time": "약속 시간", "cargo": "추가 선적 물품"}


@dataclass(frozen=True)
class MailContact:
    name: str
    company: str
    title: str
    email: str
    aliases: tuple[str, ...] = ()
    company_aliases: tuple[str, ...] = ()
    country: str = ""
    ja_name: str = ""

    @property
    def key(self):
        return sha256(self.email.casefold().encode()).hexdigest()[:24]


# 합성 주소록용 예시 직함과 회사 별칭
_SAMPLE_DETAILS = {
    "Aoba Trading": ("무역 담당", ("아오바", "아오바무역", "Aoba")),
    "Hoshi Logistics": ("물류 담당", ("호시", "호시물류", "호시로지스틱스", "Hoshi")),
}
_SAMPLE_NAMES = ("사토 유키", "유키 사토", "Sato Yuki", "サトウ ユキ")


def _clean_field(value, *, required=True, limit=180):
    if not isinstance(value, str) or not all(c.isprintable() for c in value):
        raise ValueError
    result = value.strip()
    if (required and not result) or len(result) > limit:
        raise ValueError
    return result


def _aliases(row, field):
    names = row.get(field, [])
    if not isinstance(names, list) or len(names) > 40:
        raise ValueError
    return tuple(_clean_field(n) for n in names)


def _read_contact(row):
    if not isinstance(row, dict):
        raise ValueError
    values = {k: _clean_field(row[k], limit=254) for k in ("name", "company", "title", "email")}
    if not _is_single_mailbox(values["email"]):
        raise ValueError
    country = _clean_field(row.get("country", ""), required=False).upper()
    if country and not re.fullmatch(r"[A-Z]{2}", country):
        raise ValueError
    return MailContact(
        **values, aliases=_aliases(row, "aliases"), company_aliases=_aliases(row, "company_aliases"),
        country=country, ja_name=_clean_field(row.get("ja_name", ""), required=False),
    )


def _address_book():
    location = os.environ.get("VOICE_MAIL_CONTACTS_FILE", "").strip()
    if not location:
        result = []
        for name, company, email in contacts:
            title, companies = _SAMPLE_DETAILS[company]
            result.append(MailContact(name, company, title, email, _SAMPLE_NAMES, companies, "JP"))
        return result

    try:
        with Path(location).expanduser().open("rb") as source:
            raw = source.read(1_048_577)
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
    return result


def _mentioned(alias, text):
    # 발화 중 이름의 띄어쓰기 차이와 이름 뒤 호칭·조사 허용
    key = "".join(normalize("NFKC", alias).casefold().split())
    if not key:
        return False
    pattern = r"\s*".join(re.escape(c) for c in key)
    return re.search(
        r"(?<![\w])" + pattern
        + r"(?=$|[^\w]|(?:상|씨|님|さん|様|에게서|한테서|에게|한테|께|소속|의|담당자|과장|대리|부장)(?=$|[^\w]|에게|한테|께|님))",
        text,
    ) is not None


def contact_candidates(command: str) -> list[MailContact]:
    """선적 미팅 메일 작성 요청과 일치하는 회사 주소록 후보 반환."""
    if not isinstance(command, str) or len(command) > 800:
        raise ValueError("수신자 이름과 작성할 메일의 용건을 말해 주세요.")
    text = normalize("NFKC", " ".join(command.split())).casefold()
    compact = "".join(text.split())
    negative = (
        re.search(r"취소|말고|지(?:는|도)?(?:마|말|않)|(?:면|서는|서도)안(?:돼|되|됩|됨)|필요(?:가|는)?없|보내는(?:게|거|건)아니", compact)
        or re.search(r"(?:^|\s|메일[을은]?)안\s*(?:보내|써|쓰|작성|발송|준비|만들)", text)
        or re.search(r"\b(?:cancel|never|do\s+not|don[’']t)\b", text)
    )
    if (negative or not re.search(r"선적|출하|shipment|shipping", compact)
            or not re.search(r"미팅|회의|meeting", compact)
            or not re.search(r"메일|e-?mail", compact)
            or not re.search(r"보내|보낼|발송|작성|써|쓰|만들|준비|부탁|열어|띄워|send|write|compose|draft", compact)
            or re.search(r"찾아|검색|조회|전달|답장|삭제|forward|delete|search", compact)):
        raise ValueError("‘사토 유키상에게 선적 관련 미팅 메일을 보내 줘’처럼 요청해 주세요.")

    matched = []
    for entry in _address_book():
        if any(_mentioned(alias, text) for alias in (entry.name, entry.email, entry.ja_name, *entry.aliases)):
            matched.append(entry)
    companies = [entry for entry in matched if any(
        _mentioned(alias, text) for alias in (entry.company, *entry.company_aliases)
    )]
    return companies or matched


def _schedule(day, clock, zone, duration, japanese):
    if not day and not clock:
        return ""
    try:
        start = datetime.fromisoformat(f"{day}T{clock}")
        if start.tzinfo is not None or start.isoformat(timespec="minutes") != f"{day}T{clock}":
            raise ValueError
        base = {tokyo.key: tokyo, seoul.key: seoul}[zone]
        if type(duration) not in (str, int):
            raise ValueError
        minutes = int(duration)
        if not 1 <= minutes <= 1440:
            raise ValueError
        first, last = meeting_times(tokyo if japanese else base, base, start_at=start, duration_minutes=minutes)
    except (KeyError, TypeError, ValueError, OverflowError):
        raise ValueError("기준 지역과 미팅 날짜, 시작 시각, 소요 시간을 확인해 주세요.") from None
    return f"{first} – {last}"


def make_draft(contact, purpose, *, date="", time="", zone="Asia/Tokyo", duration="30", cargo=""):
    """선택한 용건과 수신 국가에 맞는 메일 제목·본문 반환."""
    if purpose not in purpose_labels:
        raise ValueError("메일에 넣을 용건을 선택해 주세요.")
    try:
        cargo = _clean_field(cargo, required=False, limit=400)
    except ValueError:
        raise ValueError("추가 선적 물품은 한 줄로 400자 이내로 입력해 주세요.") from None
    japanese = contact.country == "JP"
    slot = _schedule(date, time, zone, duration, japanese)
    if purpose == "time":
        subject = "Meeting request to discuss the shipment"
        en = "I would like to arrange a meeting to discuss the shipment."
        ja = "船積みの件につきまして、お打ち合わせをお願い申し上げます。"
    else:
        subject = "Additional items for shipment"
        en = "I would like to discuss adding items to the shipment at our meeting."
        ja = "お打ち合わせの際に、追加で船積みする品目についてご相談させていただけますでしょうか。"
        if cargo:
            en += f"\nCould you confirm whether the following can be included?\n{cargo}"
            ja += f"\n以下の品目を追加できるか、ご確認いただけますと幸いです。\n{cargo}"
        else:
            en += "\nCould you let me know which additional items and quantities should be included?"
            ja += "\n追加をご希望の品目と数量をお知らせいただけますと幸いです。"
    if slot:
        en += f"\nWould {slot} work for you?"
        ja += f"\n{slot} のご都合はいかがでしょうか。"
    elif purpose == "time":
        en += "\nCould you let me know a few dates and times that would work for you?"
        ja += "\nご都合のよい候補日時をいくつかお知らせいただけますでしょうか。"

    body = f"Dear {contact.name},\n\n{en}\n\nThank you for your time.\nBest regards,\nShipping Team"
    if japanese:
        body += (f"\n\n{contact.company}\n{contact.ja_name or contact.name} 様\n\n"
                 f"いつもお世話になっております。\n{ja}\n\nどうぞよろしくお願いいたします。")
    return subject, body
