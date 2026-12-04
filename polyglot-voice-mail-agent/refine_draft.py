from pydantic import BaseModel, ConfigDict, Field

from process_audio import build_audio_model
from voice_mail_state import VoiceMailState


# 2-4 · 보완한 영문 메일의 응답 형식
class ReviseDraft(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)


# 2-4 · 평가 피드백 반영 및 보완 횟수 증가
async def refine_draft(state: VoiceMailState) -> VoiceMailState:
    subject = state.get("subject", "").strip()
    body = state.get("body", "").strip()
    feedback = state.get("feedback", "").strip()
    if not subject or not body or not feedback:
        raise ValueError("초안을 보완하려면 제목, 본문, 평가 피드백이 필요합니다.")

    model = build_audio_model().with_structured_output(ReviseDraft, method="json_schema")
    instruction = (
        "피드백을 반영해 영문 메일의 제목과 본문을 다듬으세요. "
        "수신자와 요청의 의미를 유지하세요. "
        "마감은 원문이나 초안에 명시된 경우에만 쓰세요. "
        "마감 정보가 없으면 상대에게 가능한 일정을 정중히 물어보세요."
    )
    message = (
        f"전사 원문: {state.get('transcript', '')}\n"
        f"제목: {subject}\n본문: {body}\n"
        f"평가 피드백: {feedback}"
    )
    revised = await model.ainvoke([("system", instruction), ("user", message)])
    # 보완 전 초안의 평가 초기화
    updated_state = state.copy()
    updated_state.pop("quality_score", None)
    updated_state.pop("feedback", None)
    return {
        **updated_state,
        **revised.model_dump(),
        "iteration_count": state["iteration_count"] + 1,
    }
