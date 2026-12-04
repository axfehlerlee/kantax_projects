from unicodedata import category, name, normalize


# 2-1 연계 · 한글 미팅 주제에 대응하는 영문 메일 제목
TOPIC_ALIASES = {
    "선적 일정 미팅": "Shipping schedule",
    "선적 일정 회의": "Shipping schedule",
    "선적 일정": "Shipping schedule",
    "선적 미팅": "Shipping meeting",
    "선적 회의": "Shipping meeting",
    "선적": "Shipping schedule",
    "납기 일정 미팅": "Delivery schedule",
    "납기 일정 회의": "Delivery schedule",
    "납기 일정": "Delivery schedule",
    "납기": "Delivery schedule",
    "계약 검토": "Contract review",
    "견적": "Quotation",
}


def english_title_input(text: str) -> str | None:
    """사용자가 입력한 영문 제목의 한 줄 표기 검증."""
    if any(category(char) in {"Cc", "Cf", "Zl", "Zp"} for char in text):
        return None
    title = " ".join(normalize("NFC", text).split())
    letters = [char for char in title if char.isalpha()]
    if letters and all("LATIN" in name(char, "") for char in letters):
        return title
    return None


def english_email_topic(topic: str) -> str | None:
    """메일에 표시할 영문 주제 또는 영문 입력이 필요한 경우 None 반환."""
    compact = "".join(char for char in normalize("NFC", topic) if category(char) != "Zs")
    for alias, english in TOPIC_ALIASES.items():
        if compact == alias.replace(" ", ""):
            return english
    return english_title_input(topic)
