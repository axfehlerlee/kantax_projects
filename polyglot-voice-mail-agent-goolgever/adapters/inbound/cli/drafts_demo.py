from domain.drafts import build_drafts

def make_drafts(recipient, email, topic, start, end):
    calendar, mail = build_drafts(recipient, email, topic, start, end)
    print(calendar, mail, sep="\n\n")


if __name__ == "__main__":
    from domain.meeting_time import meeting_times, tokyo

    start, end = meeting_times(tokyo)
    make_drafts(
        "Yuki Sato",
        "yuki@aoba.example",
        "Shipping schedule",
        start,
        end,
    )
