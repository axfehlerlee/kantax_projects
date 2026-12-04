from pydantic import BaseModel, ConfigDict, Field

from process_audio import build_audio_model
from voice_mail_state import VoiceMailState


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
    instruction = (
        "영문 업무 메일을 평가하세요. 공손한 어조, 마감 기한의 명확성, "
        "요청의 간결성을 보고 종합 점수 1~5점을 주세요. "
        "구체적인 근거나 개선점 한 가지를 한국어로 쓰세요. "
        "기한이 빠졌다면 그 점을 짚고 임의의 날짜를 제안하지 마세요."
    )
    review = await model.ainvoke(
        [
            ("system", instruction),
            ("user", f"제목: {subject}\n본문: {body}"),
        ]
    )
    return {**state, **review.model_dump()}
