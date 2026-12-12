from datetime import datetime, timezone
from typing import Any

from hr_screener.application.ports import NotionClient, RunStore, ScreeningTracer
from hr_screener.application.screening import publish_run
from hr_screener.domain.briefing import is_interview_candidate
from hr_screener.domain.human_review import review_state


class ReviewConflict(ValueError):
    pass


# HR 공개 검토: 원문·AI 의견 보존 및 검토 버전 비교 저장 후 승인된 결과만 발행


def review_run(
    thread_id: str,
    store: RunStore,
    reviewer: str,
    action: str,
    expected_version: int,
    note: str = "",
    confirmed: bool = False,
    client: NotionClient | None = None,
    tracer: ScreeningTracer | None = None,
) -> dict[str, Any]:
    row = store.load(thread_id)
    if (
        not row
        or row["owner"] != reviewer
        or row["status"] != "completed"
        or not row["dossier"]
    ):
        raise ReviewConflict("완료된 본인 그룹의 심사만 검토할 수 있음")
    card = row["dossier"]
    current = review_state(card)
    if current["status"] == "approved" or current["version"] != expected_version:
        raise ReviewConflict("검토 상태가 변경됨. 새로 고침 후 확인 필요")
    note = note.strip()
    if action not in ("approve", "hold") or len(note) > 1000:
        raise ValueError("검토 동작 또는 사유 형식 오류")
    if action == "approve" and (not confirmed or not is_interview_candidate(card)):
        raise ValueError("면접 후보의 원문·확인 조건·질문 검토 확인 필요")
    if action == "hold" and not note:
        raise ValueError("보류 사유 입력 필요")
    event = {
        "status": "approved" if action == "approve" else "held",
        "reviewer": reviewer,
        "note": note,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
    }
    review = {
        **event,
        "version": expected_version + 1,
        "history": [*current["history"], event],
    }
    if not store.save_review(thread_id, expected_version, review):
        raise ReviewConflict("검토 상태가 변경됨. 새로 고침 후 확인 필요")
    publication = None
    if action == "approve" and client is not None:
        publication = publish_run(thread_id, store, client, tracer=tracer)
    return {"review": review, "publication": publication}
