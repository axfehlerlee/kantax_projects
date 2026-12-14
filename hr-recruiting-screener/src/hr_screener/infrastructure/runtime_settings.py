"""배포 모드 경계: 공개 데모 격리 및 파일럿 설정의 시작 전 검증."""

import os
from urllib.parse import urlsplit

RUNTIME_MODE_ENV = "HR_SCREENER_RUNTIME_MODE"
RUNTIME_MODES = {"public_demo", "pilot", "development"}


def get_runtime_mode(value: str | None = None) -> str:
    raw = value if value is not None else os.environ.get(RUNTIME_MODE_ENV, "pilot")
    mode = raw.strip().lower()
    if mode not in RUNTIME_MODES:
        raise ValueError(
            f"{RUNTIME_MODE_ENV}는 public_demo, pilot, development 중 하나여야 함"
        )
    return mode


def parse_pilot_keys(raw: str | None, name: str) -> dict[str, str]:
    """잘못된 항목을 무시해 일부 계정만 활성화하지 않음. 비밀값은 오류에 제외."""
    if not raw or not raw.strip():
        return {}
    keys: dict[str, str] = {}
    for item in raw.split(","):
        owner, separator, key = item.strip().partition(":")
        if not separator or not owner.strip() or not key.strip() or owner in keys:
            raise ValueError(f"{name} 형식 확인 필요: 고유한 그룹:키 목록")
        if owner != owner.strip() or key != key.strip():
            raise ValueError(f"{name}의 그룹·키 앞뒤 공백 제거 필요")
        keys[owner] = key
    return keys


def validate_pilot_settings(
    database_url: str | None,
    hr_keys: dict[str, str],
    interviewer_keys: dict[str, str],
) -> None:
    """외부 연결을 만들기 전에 파일럿의 필수 설정을 검사."""
    try:
        parsed = urlsplit((database_url or "").strip())
        valid_db = (
            parsed.scheme in {"postgres", "postgresql"}
            and bool(parsed.hostname)
            and bool(parsed.path.strip("/"))
        )
        parsed.port  # 잘못된 포트도 비밀값 없는 오류로 바꿈
    except ValueError:
        valid_db = False
    if not valid_db:
        raise ValueError("pilot: HR_SCREENER_DATABASE_URL에 PostgreSQL URL 필요")
    if not hr_keys or not interviewer_keys:
        raise ValueError(
            "pilot: HR_SCREENER_API_KEYS·HR_SCREENER_INTERVIEWER_KEYS 필요"
        )
    if set(hr_keys) != set(interviewer_keys):
        raise ValueError("pilot: HR·면접관 키의 소유 그룹이 일치해야 함")
    secrets = [*hr_keys.values(), *interviewer_keys.values()]
    if (
        not all(
            isinstance(key, str) and key == key.strip() and len(key) >= 32
            for key in secrets
        )
        or len(set(secrets)) != len(secrets)
        or not all(isinstance(owner, str) and owner.strip() for owner in hr_keys)
    ):
        raise ValueError("pilot: 역할별 서로 다른 32자 이상 API 키 필요")
    if (os.environ.get("HR_SCREENER_EVALUATOR") or "").strip().lower() != "cli":
        raise ValueError("pilot: HR_SCREENER_EVALUATOR=cli 명시 필요")
