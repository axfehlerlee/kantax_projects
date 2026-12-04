from http import HTTPStatus
from domain.errors import VoiceError

MAX_AUDIO_BYTES = 1_048_576
AUDIO_TYPES = {"audio/webm", "audio/mp4", "audio/ogg", "audio/wav"}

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
