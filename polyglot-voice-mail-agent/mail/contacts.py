from email.errors import HeaderParseError, NonASCIILocalPartDefect
from email.policy import default

from pipeline.voice_mail_state import VoiceMailState
from mail.drafts import make_drafts
from meetings.meeting_time import meeting_times, resolve_time_zone, seoul, tokyo

contacts = [
    ("Yuki Sato", "Aoba Trading", "yuki@aoba.example"),
    ("Yuki Sato", "Hoshi Logistics", "sato@hoshi.example"),
]

name_aliases = {
    "사토 유키": "yuki sato",
    "사토유키": "yuki sato",
    "sato yuki": "yuki sato",
}


def _name_key(name: str) -> str:
    normalized = " ".join(name.split()).casefold()
    return name_aliases.get(normalized, normalized)


def find_contacts(recipient_name: str, address_book=None) -> list[tuple[str, str, str]]:
    # 2-2 연계 · 지정한 주소록에서 수신자 후보 조회
    if address_book is None:
        address_book = contacts

    name = _name_key(recipient_name)
    return [
        contact for contact in address_book
        if name and _name_key(contact[0]) == name and _is_single_mailbox(contact[2])
    ]


def _is_single_mailbox(email: str) -> bool:
    if not email.isprintable() or len(email) > 254:
        return False
    try:
        header = default.header_factory("To", email)
    except (ValueError, HeaderParseError, IndexError):
        return False
    # 국제화 주소의 유니코드 로컬 파트 허용
    if any(not isinstance(defect, NonASCIILocalPartDefect) for defect in header.defects):
        return False
    if len(header.addresses) != 1:
        return False
    address = header.addresses[0]
    return bool(address.username and address.domain and address.addr_spec == email)


def new_contact_candidate(state: VoiceMailState) -> tuple[str, str, str] | None:
    # 2-2 연계 · 녹음에 나온 이름과 이메일로 신규 연락처 후보 구성
    name = state.get("recipient_name", "").strip()
    email = (state.get("spoken_email") or "").strip()

    book = state.get("contacts_db", contacts)
    if not name or not _is_single_mailbox(email) or find_contacts(name, book):
        return None

    # 다른 이름으로 이미 등록된 주소 확인
    if any(address.casefold() == email.casefold() for _, _, address in book):
        return None

    return (name, "", email)


# 2-2 연계 · 화면에서 선택한 번호로 연락처 조회
def contact_from_choice(choice: str) -> tuple[str, str, str] | None:
    for number, contact in enumerate(contacts, start=1):
        if str(number) == choice:
            return contact
    return None


# 2-2. 주소록 동기화를 위한 수신자 후보 조회
def sync_contacts(
    state: VoiceMailState, *, selected_email: str | None = None
) -> VoiceMailState:
    # 2-2 · 현재 주소록에 신규 후보 등록
    book = state.get("contacts_db", contacts).copy()
    candidate = new_contact_candidate(state)
    if candidate is not None:
        book.append(candidate)

    candidates = find_contacts(state.get("recipient_name", ""), book)
    emails = {email for _, _, email in candidates}

    # 선택한 주소가 현재 후보에 있는지 확인
    if selected_email is not None and selected_email not in emails:
        raise ValueError("수신자 후보에 없는 이메일입니다.")

    # 유일한 후보의 자동 확정 및 동명이인 선택 유지
    email = (
        selected_email if selected_email is not None else state.get("recipient_email")
    )
    if len(candidates) == 1:
        email = candidates[0][2]
    return {
        **state,
        "contacts_db": book,
        "contact_candidates": candidates,
        "recipient_email": email if email in emails else None,
    }


if __name__ == "__main__":
    for number, (name, company, email) in enumerate(contacts, start=1):
        print(f"{number}. {name} | {company} | {email}")

    choice = input("수신자 번호를 선택하세요 (1 또는 2): ").strip()

    if choice in ("1", "2"):
        # 2-2 연계 · 선택한 번호로 수신 회사와 이메일 확인
        name, company, email = contacts[int(choice) - 1]
        print(f"선택한 수신자: {name} | {company} | {email}")

        base_zone = resolve_time_zone()
        if base_zone is not None:
            tokyo_start, tokyo_end = meeting_times(tokyo, base_zone)
            seoul_start, seoul_end = meeting_times(seoul, base_zone)
            print(f"수신지(도쿄): {tokyo_start} – {tokyo_end}")
            print(f"발신지(서울): {seoul_start} – {seoul_end}")
            make_drafts(name, email, "Shipping schedule", tokyo_start, tokyo_end)
    else:
        print("수신자를 선택해주세요.")
