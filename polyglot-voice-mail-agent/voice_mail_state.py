from typing import Required, TypedDict


class VoiceMailState(TypedDict, total=False):
    audio_path: Required[str]
    iteration_count: Required[int]
    transcript: str
    recipient_name: str
    subject: str
    body: str
