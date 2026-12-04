from mail.email_topics import english_email_topic, english_title_input


def build_drafts(recipient, email, topic, start, end, *, email_subject=None):
    subject = english_email_topic(topic) if email_subject is None else english_title_input(email_subject)
    if not subject:
        raise ValueError("영문 메일 제목을 입력해 주세요.")
    discussion = {
        "Shipping meeting": "the shipment",
        "Shipping schedule": "the shipping schedule",
        "Delivery schedule": "the delivery schedule",
        "Contract review": "the contract",
        "Quotation": "the quotation",
    }.get(subject, subject)
    # 2-1 연계 · 미팅 주제와 시각으로 일정·메일 초안 작성
    calendar = f"[일정] {topic}\n{start} – {end}"
    # 2-3 연계 · 정중한 미팅 요청 문구와 맺음말 적용
    mail = (
        f"[메일] {subject}\n"
        f"To: {email}\n"
        f"Dear {recipient},\n"
        f"Could we meet from {start} to {end} to discuss {discussion}?\n\n"
        "I look forward to hearing from you.\n"
        "Best regards,\n"
        "Shipping Team"
    )
    return calendar, mail


def make_drafts(recipient, email, topic, start, end):
    calendar, mail = build_drafts(recipient, email, topic, start, end)
    print(calendar, mail, sep="\n\n")


if __name__ == "__main__":
    from meetings.meeting_time import meeting_times, tokyo

    start, end = meeting_times(tokyo)
    make_drafts(
        "Yuki Sato",
        "yuki@aoba.example",
        "Shipping schedule",
        start,
        end,
    )
