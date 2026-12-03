from drafts import make_drafts
from meeting_time import meeting_times, resolve_time_zone, seoul, tokyo

contacts = [
    ("Yuki Sato", "Aoba Trading", "yuki@aoba.example"),
    ("Yuki Sato", "Hoshi Logistics", "sato@hoshi.example"),
]
if __name__ == "__main__":
    for number, (name, company, email) in enumerate(contacts, start=1):
        print(f"{number}. {name} | {company} | {email}")

    choice = input("수신자 번호를 선택하세요 (1 또는 2): ").strip()

    if choice in ("1", "2"):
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
