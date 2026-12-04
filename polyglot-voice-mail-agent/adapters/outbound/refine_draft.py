from pydantic import BaseModel, ConfigDict, Field

from adapters.outbound.process_audio import build_audio_model
from adapters.outbound.prompts import REFINE_INPUT, REFINE_INSTRUCTION
from domain.voice_mail_state import VoiceMailState


# 2-4 · 보완한 영문 메일의 응답 형식
class ReviseDraft(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)


# 2-4 · 평가 피드백 반영 및 보완 횟수 증가
async def refine_draft(state: VoiceMailState) -> VoiceMailState:
    subject = state.get("subject", "").strip()
    body = state.get("body", "").strip()
    feedback = (state.get("feedback") or "").strip()
    if not subject or not body or not feedback:
        raise ValueError("초안을 보완하려면 제목, 본문, 평가 피드백이 필요합니다.")

    model = build_audio_model().with_structured_output(ReviseDraft, method="json_schema")
    message = REFINE_INPUT.format(
        transcript=state.get("transcript", ""), subject=subject, body=body, feedback=feedback
    )
    revised = await model.ainvoke([("system", REFINE_INSTRUCTION), ("user", message)])
    # 보완 전 초안에 연결된 평가 및 승인 초기화
    return {
        **state,
        **revised.model_dump(),
        "iteration_count": state["iteration_count"] + 1,
        "quality_score": None,
        "feedback": None,
        "approved": None,
        "send_status": None,
    }
