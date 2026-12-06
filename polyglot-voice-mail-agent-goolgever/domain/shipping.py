"""연락처·작성 의도·일정의 도메인 규칙."""

import re
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from domain.contacts import _is_single_mailbox
from domain.meeting_time import meeting_times, seoul, tokyo

purpose_labels = {"time": "약속 시간", "cargo": "추가 선적 물품"}
_COUNTRIES = {"KR":"한국", "JP":"일본", "US":"미국", "DE":"독일", "FR":"프랑스", "ES":"스페인"}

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
    given_name: str = ""
    family_name: str = ""
    source_key: str = ""
    test_delivery: bool = False

    @property
    def spoken_names(self):
        """전체 이름·별칭·성·이름의 고유 발화 목록 반환."""
        names = [self.name, self.ja_name, *self.aliases, self.given_name, self.family_name]
        parts = [part for name in names for part in name.split()]
        # 성과 이름이 붙은 기존 한글 세 글자 이름의 단독 호칭 지원
        for name in names:
            if not self.given_name and not self.family_name and re.fullmatch(r"[가-힣]{3}", name):
                parts.extend((name[:1], name[1:]))
        return tuple(dict.fromkeys(name for name in [*names, *parts] if name))

    @property
    def key(self):
        return self.source_key or sha256(self.email.casefold().encode()).hexdigest()[:24]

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
        given_name=_clean_field(row.get("given_name", ""), required=False),
        family_name=_clean_field(row.get("family_name", ""), required=False),
        country=country, ja_name=_clean_field(row.get("ja_name", ""), required=False),
    )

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

def interpret_mail_request(command: str, book: list[MailContact]):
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
    matches = _matching_contacts(book, text)
    mail = re.search(r"메일|전자우편|편지|서신|초안|e-?mail|letter", compact)
    topic = re.search(r"선적|출하|출고|발송일|물류|화물|배송|선박|짐|미팅|회의|약속|shipment|shipping|meeting|cargo", compact)
    compose = re.search(r"보내|보낼|발송|작성|써|쓰|적어|만들|준비|부탁|열어|띄워|부쳐|쓸|열자|잡아|send|write|compose|draft", compact)
    outreach = re.search(r"연락|알려|안내|문의|물어|여쭤|여쭙|전해|의논|조율|논의|상의|초대|reachout|let.{0,12}know|ask|invite", compact)
    addressee = re.search(r"(?:에게|한테|께)(?:요)?|[가-힣]{2,}(?:상|님|씨)(?:이요|요)?[.!?]?$", text)
    short_topic = re.fullmatch(r"(?:선적|출하|출고|배송|화물|미팅|회의)(?:관련|건|문의|안내|일정|요|이요)*[.!?]?", compact)
    short_name = any(_mentioned(alias, text) and len(compact) <= len(alias.replace(" ", "")) + 3
                     for entry in matches for alias in entry.spoken_names)
    explicit = bool(short_topic or short_name or (matches and len(compact) <= 4) or (addressee and (mail or topic or outreach or len(compact) <= 14))
                    or (matches and mail) or (mail and (compose or outreach or topic)) or
                    (topic and (outreach or (compose and matches))) or
                    (matches and outreach))
    return book, matches, explicit

def _spoken_name_mentioned(alias, text):
    # 한 글자 성과 일반 단어 '이메일'의 오인식 방지
    ending = (r"(?=$|[.!?,]|\s*(?:상|씨|님|에게|한테|께|さん|様)|\s+(?:메일|이메일|선적|관련))"
              if len(alias) == 1 else r"(?=$|[.!?,]|\s*(?:상|씨|님|에게|한테|께|さん|様|메일|이메일|선적|관련))")
    return re.search(r"(?<![\w])" + re.escape(alias.casefold()) + ending, text) is not None


def _matching_contacts(book, text):
    matched = [entry for entry in book if any(
        _mentioned(alias, text) for alias in (entry.name, entry.ja_name, entry.email, *entry.aliases)
    )]
    if not matched:
        matched = [entry for entry in book if any(
            _spoken_name_mentioned(alias, text)
            for alias in entry.spoken_names
        )]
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
