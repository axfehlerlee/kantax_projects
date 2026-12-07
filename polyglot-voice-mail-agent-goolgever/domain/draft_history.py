"""초안 저장 상태·형식 검사·복원 명령의 순수 규칙."""

import re
from typing import TypedDict
from domain.activity import ActivityUnavailable


class CheckpointConflict(ActivityUnavailable):
    """변경된 저장 지점 또는 복원 불가 상태."""


class CheckpointMissing(ActivityUnavailable):
    """현재 계정에서 조회할 수 없는 작업."""


class DraftState(TypedDict, total=False):
    subject: str
    body: str
    recipient_key: str
    recipient_name: str
    revision: int
    approved: bool | None
    subject_edit: str
    body_edit: str
    review_checks: list[str]
    task_id: str
    purpose: str
    date: str
    time: str
    zone: str
    duration: str
    cargo: str
    demo: bool


def refine_draft(state):
    """사용자가 명시한 제목·본문 수정 적용과 승인 초기화."""
    return {"subject": state.get("subject_edit") or state["subject"],
            "body": state.get("body_edit") or state["body"],
            "subject_edit": "", "body_edit": "", "approved": None}


def critique_draft(state):
    """수신자·제목·본문의 형식 검사와 검토 대기 정보 생성."""
    subject, body = state.get("subject", ""), state.get("body", "")
    if (not state.get("recipient_key") or not subject.strip() or len(subject) > 240
            or any(ord(c) < 32 or ord(c) == 127 for c in subject)
            or not body.strip() or len(body) > 12000 or "\x00" in body):
        raise ValueError("확정한 수신자와 메일 제목·본문을 확인해 주세요.")
    return {"approved": None, "review_checks": ["수신자 확정", "제목 형식 확인", "본문 형식 확인"]}


def restore_command(text):
    """한 번의 복원 요청과 선택적 제목·본문 수정 추출."""
    if not isinstance(text, str) or not text.strip() or len(text) > 14000:
        raise ValueError("복원할 초안이나 수정할 내용을 말해 주세요.")
    compact = re.sub(r"[\s.,!?。]", "", text)
    if re.search(r"지마|지말|말아|말고|취소|보내|발송|전송|저장해", compact):
        raise ValueError("복원과 발송은 나누어 요청해 주세요. 복원 후 초안을 다시 확인해 주세요.")
    if not re.search(r"돌아|되돌|복원|롤백|직전|초안으로", compact):
        raise ValueError("예: 이전 초안으로 돌아가 줘, 평가 직전으로 돌아가 줘.")
    node = "refine_draft" if "보완" in compact else "critique_draft"
    revision = None
    for word, number in [("첫번째", 1), ("첫째", 1), ("첫초안", 1), ("두번째", 2), ("둘째", 2), ("세번째", 3), ("셋째", 3)]:
        if word in compact:
            revision = number
            break
    number = re.search(r"(\d+)(?:번째|번|판)", compact)
    if number:
        revision = int(number.group(1))
    previous = bool(re.search(r"이전|직전초안|한단계|바로전", compact))
    changes = {}
    match = re.search(r"(제목|본문)(?:을|를|은|는)?\s*[‘'\"]?(.+?)[’'\"]?(?:으로|로)?\s*(?:바꿔\s*줘|바꿔\s*주세요|변경해\s*줘|수정해\s*줘|변경해\s*주세요)[.!?]?\s*$", text)
    if match:
        value = match.group(2).strip(" ‘'\"’")
        if not value or value in {"을", "를", "은", "는", "으로", "로"}:
            raise ValueError("수정할 제목이나 본문을 끝까지 말해 주세요.")
        changes["subject" if match.group(1) == "제목" else "body"] = value
    elif "제목" in compact or "본문" in compact:
        raise ValueError("수정할 제목이나 본문을 끝까지 말해 주세요.")
    return {"node": node, "revision": revision, "previous": previous, "changes": changes}
