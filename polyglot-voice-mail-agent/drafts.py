def make_drafts(recipient, email, topic, start, end):
    print(f"[일정] {topic}")
    print(f"{start} – {end}")
    print()
    print(f"[메일] {topic}")
    print(f"To: {email}")
    print(f"Dear {recipient},")
    print(f"Could we meet from {start} to {end} to discuss {topic.lower()}?")
    print()
    print(f"I look forward to hearing from you.")
    print(f"Best regards,")
    print("Shipping Team")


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
