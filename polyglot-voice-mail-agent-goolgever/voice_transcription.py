"""개인 대시보드의 한국어 음성 명령 받아쓰기."""

from http import HTTPStatus
import os

import requests


MAX_AUDIO_BYTES = 1_048_576
AUDIO_TYPES = {"audio/webm": "webm", "audio/mp4": "mp4", "audio/ogg": "ogg", "audio/wav": "wav"}


class VoiceError(Exception):
    def __init__(self, status: HTTPStatus, message: str):
        super().__init__(message)
        self.status = status


def transcribe_audio(audio, media_type):
    """OpenAI에 짧은 녹음 전송 후 확정된 텍스트 반환."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise VoiceError(HTTPStatus.SERVICE_UNAVAILABLE, "서버에 OpenAI API 키를 설정해 주세요.")
    try:
        response = requests.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {api_key}"},
            files={"file": (f"command.{AUDIO_TYPES[media_type]}", audio, media_type)},
            data={"model": "gpt-transcribe", "languages[]": "ko"},
            timeout=(5, 30), allow_redirects=False,
        )
    except requests.RequestException:
        raise VoiceError(HTTPStatus.BAD_GATEWAY, "OpenAI에 연결할 수 없어요. 잠시 후 다시 말해 주세요.") from None
    if response.status_code in (401, 403, 404):
        raise VoiceError(HTTPStatus.SERVICE_UNAVAILABLE, "OpenAI 프로젝트의 API 키와 gpt-transcribe 사용 권한을 확인해 주세요.")
    if response.status_code == 429:
        raise VoiceError(HTTPStatus.TOO_MANY_REQUESTS, "OpenAI 사용 한도에 도달했어요. 프로젝트의 잔액과 호출 한도를 확인해 주세요.")
    if response.status_code == 400:
        raise VoiceError(HTTPStatus.UNPROCESSABLE_ENTITY, "녹음을 읽을 수 없어요. 마이크를 눌러 다시 말해 주세요.")
    if response.status_code != 200:
        raise VoiceError(HTTPStatus.BAD_GATEWAY, "OpenAI가 녹음을 처리하지 못했어요. 잠시 후 다시 시도해 주세요.")
    try:
        result = response.json()
    except ValueError:
        result = None
    transcript = result.get("text") if isinstance(result, dict) else None
    if not isinstance(transcript, str) or not 0 < len(transcript.strip()) <= 500:
        raise VoiceError(HTTPStatus.UNPROCESSABLE_ENTITY, "짧은 명령 한 문장으로 다시 말해 주세요.")
    return transcript.strip()


def read_command_audio(environ):
    media_type = environ.get("CONTENT_TYPE", "").split(";", 1)[0].strip().lower()
    if media_type not in AUDIO_TYPES:
        raise VoiceError(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "브라우저의 녹음 형식을 지원하지 않아요.")
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    if length > MAX_AUDIO_BYTES:
        raise VoiceError(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "녹음이 너무 길어요. 짧게 나누어 말해 주세요.")
    if length <= 0:
        raise VoiceError(HTTPStatus.BAD_REQUEST, "녹음한 소리가 없어요. 마이크를 확인해 주세요.")
    audio = environ["wsgi.input"].read(length)
    if len(audio) != length:
        raise VoiceError(HTTPStatus.BAD_REQUEST, "녹음을 끝까지 받지 못했어요. 다시 말해 주세요.")
    return audio, media_type
