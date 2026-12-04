from typing import Literal

from pipeline.voice_mail_state import VoiceMailState


# 3 · 평가 점수와 보완 횟수에 따른 다음 노드 선택
def route_after_critique(
    state: VoiceMailState,
) -> Literal["send_email", "refine_draft"]:
    score = state.get("quality_score")
    if score is None:
        raise ValueError("현재 초안을 먼저 평가해 주세요.")

    if score >= 4 or state["iteration_count"] >= 2:
        return "send_email"
    return "refine_draft"
