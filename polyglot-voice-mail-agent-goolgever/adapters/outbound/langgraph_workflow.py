from typing import Literal

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from domain.contacts import sync_contacts
from adapters.outbound.gemini_critique import critique_draft
from adapters.outbound.gemini_audio import process_audio
from adapters.outbound.gemini_refine import refine_draft
from domain.routing import route_after_critique
from adapters.outbound.console_mail import send_email
from domain.voice_mail_state import VoiceMailState


# 초안 평가와 보완 반복, 모의 발송 연결
def build_review_graph(checkpointer=None):
    """단독 평가·보완 확인용 콘솔 모의 그래프. CLI와 API는 build_mail_graph 사용."""
    graph = StateGraph(VoiceMailState)
    graph.add_node("critique_draft", critique_draft)
    graph.add_node("refine_draft", refine_draft)
    graph.add_node("send_email", send_email)

    graph.add_edge(START, "critique_draft")
    graph.add_conditional_edges("critique_draft", route_after_critique)
    graph.add_edge("refine_draft", "critique_draft")
    graph.add_edge("send_email", END)
    return graph.compile(checkpointer=checkpointer)


# 녹음 분석과 수신자 후보 조회 연결
def build_intake_graph():
    graph = StateGraph(VoiceMailState)
    graph.add_node("process_audio", process_audio)
    graph.add_node("sync_contacts", sync_contacts)

    graph.add_edge(START, "process_audio")
    graph.add_edge("process_audio", "sync_contacts")
    graph.add_edge("sync_contacts", END)
    return graph.compile()


def _after_contacts(
    state: VoiceMailState,
) -> Literal["critique_draft", "select_recipient", "unresolved_recipient"]:
    if state.get("recipient_email"):
        return "critique_draft"
    if state["contact_candidates"]:
        return "select_recipient"
    return "unresolved_recipient"


def select_recipient(state: VoiceMailState) -> dict:
    """동명이인 후보 표시 및 선택한 이메일 검증."""
    candidates = [
        {"name": name, "company": company, "email": email}
        for name, company, email in state["contact_candidates"]
    ]
    emails = {candidate["email"] for candidate in candidates}
    payload = {"kind": "recipient", "candidates": candidates}
    while True:
        choice = interrupt(payload)
        if isinstance(choice, str) and choice in emails:
            return {"recipient_email": choice}
        payload = {**payload, "error": "목록에 있는 수신자 이메일을 선택해 주세요."}


def request_approval(state: VoiceMailState) -> dict:
    """최종 초안의 수신자와 내용 표시 및 발송 승인 확인."""
    payload = {
        "kind": "approval",
        "recipient_email": state["recipient_email"],
        "subject": state["subject"],
        "body": state["body"],
        "quality_score": state["quality_score"],
        "feedback": state["feedback"],
        "iteration_count": state["iteration_count"],
    }
    while True:
        approved = interrupt(payload)
        if approved is True:
            return {"approved": True}
        if approved is False:
            return {"approved": False, "send_status": "발송 거절"}
        payload = {**payload, "error": "발송 승인 여부를 선택해 주세요."}


def _after_approval(state: VoiceMailState) -> Literal["send_email", "__end__"]:
    return "send_email" if state.get("approved") is True else END


def dispatch_approved_email(state: VoiceMailState) -> VoiceMailState:
    """체크포인트에서 재개한 모의 발송의 승인 상태 재확인."""
    if state.get("approved") is not True:
        raise ValueError("모의 발송 전에 최종 초안 승인이 필요합니다.")
    return send_email(state)


def build_mail_graph(checkpointer):
    """체크포인트 기반 음성 분석, 수신자 확정, 초안 보완 및 승인 후 모의 발송."""
    graph = StateGraph(VoiceMailState)
    graph.add_node("process_audio", process_audio)
    graph.add_node("sync_contacts", sync_contacts)
    graph.add_node("select_recipient", select_recipient)
    graph.add_node("unresolved_recipient", lambda _: {"send_status": "수신자 확인 불가"})
    graph.add_node("critique_draft", critique_draft)
    graph.add_node("refine_draft", refine_draft)
    graph.add_node("request_approval", request_approval)
    graph.add_node("send_email", dispatch_approved_email)

    graph.add_edge(START, "process_audio")
    graph.add_edge("process_audio", "sync_contacts")
    graph.add_conditional_edges("sync_contacts", _after_contacts)
    graph.add_edge("unresolved_recipient", END)
    graph.add_edge("select_recipient", "critique_draft")
    graph.add_conditional_edges(
        "critique_draft",
        route_after_critique,
        {"refine_draft": "refine_draft", "send_email": "request_approval"},
    )
    graph.add_edge("refine_draft", "critique_draft")
    graph.add_conditional_edges("request_approval", _after_approval)
    graph.add_edge("send_email", END)
    return graph.compile(checkpointer=checkpointer)
