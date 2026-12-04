from typing import Required, TypedDict


# 1-2. 노드 간에 전달할 상태 정의
class VoiceMailState(TypedDict, total=False):
    workflow_version: int
    # 녹음 경로와 초안 보완 횟수
    audio_path: Required[str]
    iteration_count: Required[int]
    transcript: str
    recipient_name: str
    spoken_email: str | None

    # 2-2 · 현재 초안에서 사용하는 주소록
    contacts_db: list[tuple[str, str, str]]
    contact_candidates: list[tuple[str, str, str]]
    recipient_email: str | None
    subject: str
    body: str

    # 2-3 · 초안 품질 점수와 개선 피드백
    quality_score: int | None
    feedback: str | None

    # 발송 승인 여부와 최종 처리 결과
    draft_version: int
    approved_version: int | None
    approved: bool | None
    send_status: str | None
