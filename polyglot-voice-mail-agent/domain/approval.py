from domain.voice_mail_state import VoiceMailState


def current_version(state: VoiceMailState) -> int:
    return state.get("draft_version", 1)


def revised(state: VoiceMailState) -> dict:
    return {"draft_version": current_version(state) + 1, "approved_version": None,
            "approved": None, "send_status": None}


def decide(state: VoiceMailState, approved: bool) -> dict:
    return {"draft_version": current_version(state), "approved": approved,
            "approved_version": current_version(state) if approved else None,
            "send_status": None if approved else "발송 거절"}


def require_approval(state: VoiceMailState) -> None:
    if state.get("approved") is not True or state.get("approved_version") != current_version(state):
        raise ValueError("현재 버전의 초안을 먼저 승인해 주세요.")
