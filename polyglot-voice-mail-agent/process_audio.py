from base64 import b64encode
from pathlib import Path

from langchain.chat_models import init_chat_model
from pydantic import BaseModel

from voice_mail_state import VoiceMailState


# 전사 원문·수신자 정보·메일 제목·본문의 응답 형식
class AudioDraft(BaseModel):
    # 2-2 연계 · 녹음에 명시된 수신자 이메일
    spoken_email: str | None = None
    transcript: str
    recipient_name: str
    subject: str
    body: str


def read_audio(state: VoiceMailState) -> bytes:
    # 녹음 파일의 원본 바이트 읽기
    return Path(state["audio_path"]).read_bytes()


def encode_audio(state: VoiceMailState) -> str:
    # 모델에 전달할 Base64 문자열로 변환
    audio = read_audio(state)
    return b64encode(audio).decode()


def build_audio_input(state: VoiceMailState) -> dict:
    # 녹음 형식에 맞는 MIME 타입 선택
    extension = Path(state["audio_path"]).suffix.lower()
    mime_types = {".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/m4a"}
    if extension not in mime_types:
        raise ValueError("WAV, MP3 또는 M4A 파일을 선택해 주세요.")

    return {
        "type": "audio",
        "base64": encode_audio(state),
        "mime_type": mime_types[extension],
    }


def build_audio_message(state: VoiceMailState) -> dict:
    # 녹음과 메일 작성 지시를 한 메시지로 구성
    instruction = (
        "녹음을 원래 언어로 받아쓰고 수신자 이름을 찾아 주세요. "
        "녹음 내용을 바탕으로 영어 메일 제목과 본문을 작성해 주세요. "
        "녹음에서 수신자의 이메일 주소를 직접 말한 경우에만 spoken_email에 넣어 주세요. "
        "주소를 말하지 않았거나 불분명하면 spoken_email은 null로 반환해 주세요."
    )
    return {
        "role": "user",
        "content": [
            {"type": "text", "text": instruction},
            build_audio_input(state),
        ],
    }


def build_audio_model():
    # 오디오 입력용 Gemini 모델 초기화
    return init_chat_model("google_genai:gemini-3.5-flash-lite", vertexai=False)


# 2-1. 오디오 분석 및 엔티티 추출
async def process_audio(state: VoiceMailState) -> VoiceMailState:
    message = build_audio_message(state)
    model = build_audio_model().with_structured_output(AudioDraft, method="json_schema")
    draft = await model.ainvoke([message])
    # 새 녹음에 대한 이전 평가 및 수신자 선택 초기화
    updated_state = state.copy()
    updated_state.pop("quality_score", None)
    updated_state.pop("feedback", None)
    return {
        **updated_state,
        **draft.model_dump(),
        "contact_candidates": [],
        "recipient_email": None,
    }
