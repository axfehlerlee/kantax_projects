from pipeline.routing import route_after_critique
from pipeline.voice_mail_state import VoiceMailState


# 2-5 · 검증된 메일의 콘솔 출력 및 모의 발송 상태 기록
def send_email(state: VoiceMailState) -> VoiceMailState:
    recipient = (state.get("recipient_email") or "").strip()
    subject = state.get("subject", "").strip()
    body = state.get("body", "").strip()
    if not recipient or not subject or not body:
        raise ValueError("확정된 수신자와 메일 제목, 본문이 필요합니다.")

    if route_after_critique(state) == "refine_draft":
        raise ValueError("현재 초안을 먼저 보완해 주세요.")

    print(f"[모의 발송] 처리 완료 · 품질 {state['quality_score']}점 · 보완 {state['iteration_count']}회")
    return {**state, "send_status": "모의 발송 완료"}
