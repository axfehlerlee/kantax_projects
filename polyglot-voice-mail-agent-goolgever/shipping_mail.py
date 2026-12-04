"""선적 미팅 메일의 수신자 조회와 용건별 초안 생성."""

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from unicodedata import normalize

from contacts import _is_single_mailbox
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
    sample_nationality: str = ""

    @property
    def key(self):
        return sha256(self.email.casefold().encode()).hexdigest()[:24]


_COUNTRIES = {"KR":"한국", "JP":"일본", "US":"미국", "DE":"독일", "FR":"프랑스", "ES":"스페인"}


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


def _read_contact(row, *, sample=False):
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
        sample_nationality=_COUNTRIES[row["nationality"]] if sample else "",
        country=country, ja_name=_clean_field(row.get("ja_name", ""), required=False),
    )


def _sample_contacts():
    rows = json.loads(Path(__file__).with_name("sample_contacts.json").read_text(encoding="utf-8"))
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


def dashboard_contacts():
    """업무 주소록과 합성 연락처의 선택 목록 반환."""
    return _address_book(include_samples=True)


def dashboard_example():
    """연결한 주소록의 이름으로 구성한 음성 요청 예문."""
    try:
        book = _address_book()
    except ValueError:
        book = []
    if not book:
        return "주소록에 있는 이름과 선적 미팅 용건을 말해 주세요"
    entry = book[0]
    name = next((a for a in (entry.name, *entry.aliases) if re.search(r"[가-힣]", a)), entry.name)
    return f"{name}에게 메일"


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


def interpret_mail_request(command: str, *, include_samples=True):
    """원문에서 작성 의도와 수신자 후보 추출, 불확실한 의도는 확인 대상으로 반환."""
    if not isinstance(command, str) or not command.strip() or len(command) > 800:
        raise ValueError("어떤 메일을 작성할지 말해 주세요.")
    text = normalize("NFKC", " ".join(command.split())).casefold()
    compact = "".join(text.split())
    negative = (
        re.search(r"취소|말고|지(?:는|도)?(?:마|말|않)|(?:면|서는|서도)안(?:돼|되|됩|됨)|필요(?:가|는)?없|보내는(?:게|거|건)아니", compact)
        or re.search(r"(?:^|\s|메일[을은]?)안\s*(?:보내|써|쓰|작성|발송|준비|만들)", text)
        or re.search(r"\b(?:cancel|never|not|don[’']t)\b", text)
    )
    if negative:
        raise ValueError("메일 작성을 시작하지 않았어요.")
    if re.search(r"찾아|검색|조회|전달|답장|삭제|forward|reply|delete|search", compact):
        raise ValueError("여기에서는 새 메일을 작성할 수 있어요.")
    book = _address_book(include_samples=include_samples)
    matches = _matching_contacts(book, text)
    mail = re.search(r"메일|전자우편|편지|서신|초안|e-?mail|letter", compact)
    topic = re.search(r"선적|출하|출고|발송일|물류|화물|배송|선박|짐|미팅|회의|약속|shipment|shipping|meeting|cargo", compact)
    compose = re.search(r"보내|보낼|발송|작성|써|쓰|적어|만들|준비|부탁|열어|띄워|부쳐|쓸|열자|잡아|send|write|compose|draft", compact)
    outreach = re.search(r"연락|알려|안내|문의|물어|여쭤|여쭙|전해|의논|조율|논의|상의|초대|reachout|let.{0,12}know|ask|invite", compact)
    addressee = re.search(r"(?:에게|한테|께)(?:요)?|[가-힣]{2,}(?:상|님|씨)(?:이요|요)?[.!?]?$", text)
    short_topic = re.fullmatch(r"(?:선적|출하|출고|배송|화물|미팅|회의)(?:관련|건|문의|안내|일정|요|이요)*[.!?]?", compact)
    short_name = any(_mentioned(alias, text) and len(compact) <= len(alias.replace(" ", "")) + 3
                     for entry in matches for alias in (entry.name, *entry.aliases))
    explicit = bool(short_topic or short_name or (matches and len(compact) <= 4) or (addressee and (mail or topic or outreach or len(compact) <= 14))
                    or (matches and mail) or (mail and (compose or outreach or topic)) or
                    (topic and (outreach or (compose and matches))) or
                    (matches and outreach))
    return book, matches, explicit


def contact_candidates(command: str) -> list[MailContact]:
    """명시적인 메일 작성 요청에 일치하는 연락처 반환."""
    _, matches, explicit = interpret_mail_request(command, include_samples=False)
    if not explicit:
        raise ValueError("어떤 메일을 작성할지 확인해 주세요.")
    return matches


def _matching_contacts(book, text):
    matched = []
    for entry in book:
        if any(_mentioned(alias, text) for alias in (entry.name, entry.email, entry.ja_name, *entry.aliases)):
            matched.append(entry)
    if not matched:
        # 성·이름 단독 호칭에 해당하는 전체 후보 유지
        for entry in book:
            parts = {part for name in (entry.name, *entry.aliases) for part in name.split()
                     if len(part) >= 2 and len(name.split()) > 1}
            if any(text.strip(" .!?") == part.casefold() or re.search(r"(?<![\w])" + re.escape(part.casefold())
                             + r"\s*(?:상|씨|님|에게|한테|께|さん|様)(?=$|[^\w]|에게|한테|께)", text)
                   for part in parts):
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
