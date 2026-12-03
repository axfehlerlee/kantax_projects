from pathlib import Path
from base64 import b64encode
from voice_mail_state import VoiceMailState


def read_audio(state: VoiceMailState) -> bytes:
    return Path(state["audio_path"]).read_bytes()


def encode_audio(state: VoiceMailState) -> str:
    audio = read_audio(state)
    return b64encode(audio).decode()


def build_audio_input(state: VoiceMailState) -> dict:
    audio_format = Path(state["audio_path"]).suffix.lower().strip(".")
    if audio_format not in ("wav", "mp3"):
        raise ValueError("WAV 또는 MP3 파일을 선택해 주세요.")

    return {
        "type": "input_audio",
        "input_audio": {
            "data": encode_audio(state),
            "format": audio_format,
        },
    }


def build_audio_message(state: VoiceMailState) -> dict:
    instruction = (
        "녹음을 원래 언어로 받아쓰고 수신자 이름을 찾아 주세요. "
        "녹음 내용을 바탕으로 영어 메일 제목과 본문을 작성해 주세요. "
        "결과는 transcript, recipient_name, subject, body 네 필드를 가진 "
        "JSON 객체로 반환해 주세요."
    )
    return {
        "role": "user",
        "content": [
            {"type": "text", "text": instruction},
            build_audio_input(state),
        ],
    }
