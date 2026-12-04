"""음성 전사 포트 실행과 응답 검증."""

from dataclasses import dataclass
from http import HTTPStatus
from application.ports import AudioTranscriber
from domain.errors import VoiceError


@dataclass
class Transcription:
    transcriber: AudioTranscriber

    def transcribe(self, audio, media_type):
        text = self.transcriber(audio, media_type)
        if not isinstance(text, str) or not 0 < len(text.strip()) <= 500:
            raise VoiceError(HTTPStatus.UNPROCESSABLE_ENTITY, "짧은 명령 한 문장으로 다시 말해 주세요.")
        return text.strip()
