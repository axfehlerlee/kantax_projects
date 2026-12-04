from pydantic import BaseModel, ConfigDict, Field

from adapters.outbound.process_audio import build_audio_model
from adapters.outbound.prompts import CRITIQUE_INPUT, CRITIQUE_INSTRUCTION
from domain.voice_mail_state import VoiceMailState


# 2-3 · 메일 초안 평가 결과
class DraftReview(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    quality_score: int = Field(strict=True, ge=1, le=5)
    feedback: str = Field(min_length=1)


# 2-3 · 영문 메일 초안 평가 및 결과 저장
async def critique_draft(state: VoiceMailState) -> VoiceMailState:
    subject = state.get("subject", "").strip()
    body = state.get("body", "").strip()
    if not subject or not body:
        raise ValueError("평가할 메일 제목과 본문이 필요합니다.")

    model = build_audio_model().with_structured_output(
        DraftReview, method="json_schema"
    )
    review = await model.ainvoke(
        [
            ("system", CRITIQUE_INSTRUCTION),
            ("user", CRITIQUE_INPUT.format(subject=subject, body=body)),
        ]
    )
    return {**state, **review.model_dump()}
