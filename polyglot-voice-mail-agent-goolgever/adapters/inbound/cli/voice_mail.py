import argparse
import asyncio
from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from adapters.outbound.langgraph_workflow import build_mail_graph


def _choose_recipient(candidates: list[dict]) -> str | None:
    """후보 목록 표시 및 선택된 이메일 반환."""
    for number, candidate in enumerate(candidates, 1):
        company = candidate["company"] or "소속 미확인"
        print(f"{number}. {candidate['name']} · {company} · {candidate['email']}")
    choices = {str(i): contact["email"] for i, contact in enumerate(candidates, 1)}
    while True:
        choice = input("수신자 번호를 선택하세요 (Enter로 취소): ").strip()
        if not choice:
            return None
        if choice in choices:
            return choices[choice]
        print("목록에 있는 번호를 입력해 주세요.")


def _approve(draft: dict) -> bool:
    """최종 초안 표시 및 명시적인 모의 발송 승인 확인."""
    print(f"받는 사람: {draft['recipient_email']}\n제목: {draft['subject']}\n\n{draft['body']}\n")
    print(f"평가: {draft['quality_score']}점 · {draft['feedback']}")
    while True:
        answer = input("이 초안을 모의 발송할까요? (y/n, Enter로 거절): ").strip().casefold()
        if answer in {"y", "yes"}:
            return True
        if answer in {"", "n", "no"}:
            return False
        print("y 또는 n을 입력해 주세요.")


async def run_voice_mail(audio_path: str):
    """음성 메일 그래프 실행 및 사용자 선택을 통한 재개."""
    graph = build_mail_graph(InMemorySaver())
    config = {"configurable": {"thread_id": uuid4().hex}}
    state = await graph.ainvoke({"audio_path": audio_path, "iteration_count": 0}, config)
    while interrupts := state.get("__interrupt__"):
        request = interrupts[0].value
        try:
            if request["kind"] == "recipient":
                decision = _choose_recipient(request["candidates"])
                if decision is None:
                    print("수신자 선택을 취소했습니다.")
                    return
            elif request["kind"] == "approval":
                decision = _approve(request)
            else:
                raise ValueError("알 수 없는 확인 단계입니다.")
        except EOFError:
            print("입력이 종료되어 모의 발송을 취소했습니다.")
            return
        state = await graph.ainvoke(Command(resume=decision), config)
    print(state["send_status"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("audio_path")
    args = parser.parse_args()
    asyncio.run(run_voice_mail(args.audio_path))


if __name__ == "__main__":
    main()
