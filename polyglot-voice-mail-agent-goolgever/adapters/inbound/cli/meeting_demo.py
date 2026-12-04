from domain.meeting_time import meeting_times, seoul, tokyo

def resolve_time_zone(stated_zone=None):
    if stated_zone is not None:
        return stated_zone

    choice = input("기준 시간대를 설정해주세요. (1: 서울, 2: 도쿄): ").strip()
    if choice == "1":
        return seoul
    elif choice == "2":
        return tokyo

    print("잘못된 입력입니다. 기준 시간대를 설정해주세요.")
    return None


if __name__ == "__main__":
    base_zone = resolve_time_zone()
    if base_zone is not None:
        print("수신지(도쿄):", " – ".join(meeting_times(tokyo, base_zone)))
        print("발신지(서울):", " – ".join(meeting_times(seoul, base_zone)))
