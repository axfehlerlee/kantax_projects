def build_drafts(recipient, email, topic, start, end):
    calendar = f"[일정] {topic}\n{start} – {end}"
    mail = (
        f"[메일] {topic}\n"
        f"To: {email}\n"
        f"Dear {recipient},\n"
        f"Could we meet from {start} to {end} to discuss {topic.lower()}?\n\n"
        "I look forward to hearing from you.\n"
        "Best regards,\n"
        "Shipping Team"
    )
    return calendar, mail


def make_drafts(recipient, email, topic, start, end):
    calendar, mail = build_drafts(recipient, email, topic, start, end)
    print(calendar, mail, sep="\n\n")


if __name__ == "__main__":
    from meeting_time import meeting_times, tokyo

    start, end = meeting_times(tokyo)
    make_drafts(
        "Yuki Sato",
        "yuki@aoba.example",
        "Shipping schedule",
        start,
        end,
    )
