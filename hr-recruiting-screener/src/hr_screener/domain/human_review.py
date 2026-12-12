from typing import Any

from hr_screener.domain.briefing import is_interview_candidate

# HR 공개 검토 상태: 이전 카드의 누락 기록도 검토 대기로 취급


def review_state(card: dict[str, Any] | None) -> dict[str, Any]:
    return (card or {}).get("human_review") or {
        "status": "pending",
        "version": 0,
        "history": [],
    }


# 면접관 공개 조건: AI 면접 후보이면서 HR 공개 승인 완료


def can_share_briefing(card: dict[str, Any] | None) -> bool:
    return is_interview_candidate(card) and review_state(card)["status"] == "approved"
