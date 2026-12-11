import asyncio
from contextlib import nullcontext
from typing import Any

from hr_screener.application.ports import NotionClient, RunStore, ScreeningTracer
from hr_screener.application.publishing import CARD_VERSION, publish_card
from hr_screener.domain.state import make_initial_state, validate_thread_id


def _trace_output_summary(card: dict[str, Any]) -> dict[str, Any]:
    return {
        "final_decision": card["decision"]["final_decision"],
        "decision_reason": card["decision"]["decision_reason"],
        "interview_eligible": card.get("interview_eligible"),
        "vote_summary": card.get("vote_summary"),
        "score_summary": card.get("score_summary"),
        "reconciliation_attempts": card["reconciliation"]["attempts"],
        "is_consensus": card["reconciliation"]["is_consensus"],
        "special_notes_count": len(card.get("special_notes") or []),
        "interview_questions": card.get("interview_questions") or [],
    }


def _record_screening_scores(trace: Any, card: dict[str, Any]) -> None:
    rec = card["reconciliation"]
    trace.score(
        "consensus_reached",
        1.0 if rec["is_consensus"] else 0.0,
        data_type="BOOLEAN",
        comment=f"조정 {rec['attempts']}회",
    )
    trace.score(
        "reconciliation_attempts",
        float(rec["attempts"]),
        data_type="NUMERIC",
    )
    trace.score(
        "final_decision",
        card["decision"]["final_decision"],
        data_type="CATEGORICAL",
        comment=card["decision"]["decision_reason"],
    )
    scores = card.get("score_summary") or {}
    if scores.get("tech_avg") is not None:
        trace.score("tech_avg_score", float(scores["tech_avg"]), data_type="NUMERIC")
    if scores.get("hr_avg") is not None:
        trace.score("hr_avg_score", float(scores["hr_avg"]), data_type="NUMERIC")


# 감사 정보 보강: 재개 여부와 트레이서가 발급한 번호 추가 (감사 정보 없는 카드는 그대로)
def _complete_audit(card: dict[str, Any], trace: Any, resumed: bool) -> dict[str, Any]:
    if "audit" not in card:
        return card
    extra: dict[str, Any] = {}
    # 재개하면 프롬프트 버전을 다시 고정하므로 앞 단계와 다를 수 있음
    if resumed:
        extra["resumed"] = True
    trace_id = getattr(trace, "trace_id", None)
    if trace_id:
        extra["trace_id"] = trace_id
    return {**card, "audit": {**card["audit"], **extra}}


# 심사 실행·재개: 상태 저장·체크포인트·트레이서를 사용해 같은 심사 ID로 실행하고 카드 반환
def run_screening(
    graph: Any,
    candidate: dict[str, Any],
    thread_id: str,
    store: RunStore,
    tracer: ScreeningTracer | None = None,
    owner: str | None = None,
) -> dict[str, Any]:
    thread_id = validate_thread_id(thread_id)
    config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}

    # 완료 기록이 있으면 재실행 없이 저장된 결과 반환
    existing = store.load(thread_id)
    if existing and existing["status"] == "completed":
        return existing["dossier"]

    snapshot = graph.get_state(config)
    if snapshot.values and not snapshot.next:
        # 그래프는 끝났지만 완료 기록 전에 중단된 경우: 결과만 저장
        card = snapshot.values["card"]
        store.save(thread_id, "completed", "compose_card", dossier=card)
        return card

    # 체크포인트가 남은 실행이면 이어서, 없으면 처음부터 시작
    start_input = None if snapshot.next else make_initial_state(candidate)
    stage = snapshot.next[0] if snapshot.next else None
    store.save(thread_id, "running", stage, target_role=candidate["target_role"])

    trace_cm = (
        tracer.trace_screening(thread_id, candidate, owner=owner)
        if tracer is not None
        else nullcontext(None)
    )
    with trace_cm as trace:
        if trace is not None:
            callbacks = trace.callbacks()
            if callbacks:
                config["callbacks"] = callbacks
        try:
            for chunk in graph.stream(start_input, config, stream_mode="updates"):
                for node in chunk:
                    stage = node
                    store.save(thread_id, "running", stage)
        except Exception as exc:
            pending = graph.get_state(config).next
            failed_stage = pending[0] if pending else stage
            store.save(
                thread_id,
                "failed",
                failed_stage,
                last_error=f"{type(exc).__name__}: {exc}",
            )
            raise

        card = _complete_audit(
            graph.get_state(config).values["card"], trace, bool(snapshot.next)
        )
        if trace is not None:
            trace.set_output(_trace_output_summary(card))
            _record_screening_scores(trace, card)

    store.save(thread_id, "completed", stage or "compose_card", dossier=card)
    return card


# 비동기 심사 전체 범위의 취소 처리
async def arun_screening(
    graph: Any,
    candidate: dict[str, Any],
    thread_id: str,
    store: RunStore,
    tracer: ScreeningTracer | None = None,
    owner: str | None = None,
) -> dict[str, Any]:
    thread_id = validate_thread_id(thread_id)
    try:
        return await _arun_screening(graph, candidate, thread_id, store, tracer, owner)
    except asyncio.CancelledError:
        row = store.load(thread_id)
        if row and row["status"] in ("pending", "running"):
            store.save(
                thread_id,
                "failed",
                row["current_stage"],
                last_error="CancelledError: 비동기 심사 실행 취소",
            )
        raise


# 비동기 심사 실행·재개: AsyncPostgresSaver·FastAPI 비동기 서빙용 astream 파이프라인
async def _arun_screening(
    graph: Any,
    candidate: dict[str, Any],
    thread_id: str,
    store: RunStore,
    tracer: ScreeningTracer | None = None,
    owner: str | None = None,
) -> dict[str, Any]:
    thread_id = validate_thread_id(thread_id)
    config: dict[str, Any] = {"configurable": {"thread_id": thread_id}}

    existing = store.load(thread_id)
    if existing and existing["status"] == "completed":
        return existing["dossier"]

    snapshot = await graph.aget_state(config)
    if snapshot.values and not snapshot.next:
        card = snapshot.values["card"]
        store.save(thread_id, "completed", "compose_card", dossier=card)
        return card

    start_input = None if snapshot.next else make_initial_state(candidate)
    stage = snapshot.next[0] if snapshot.next else None
    store.save(thread_id, "running", stage, target_role=candidate["target_role"])

    trace_cm = (
        tracer.trace_screening(thread_id, candidate, owner=owner)
        if tracer is not None
        else nullcontext(None)
    )
    with trace_cm as trace:
        if trace is not None:
            callbacks = trace.callbacks()
            if callbacks:
                config["callbacks"] = callbacks
        try:
            async for chunk in graph.astream(
                start_input, config, stream_mode="updates"
            ):
                for node in chunk:
                    stage = node
                    store.save(thread_id, "running", stage)

        except Exception as exc:
            pending = (await graph.aget_state(config)).next
            failed_stage = pending[0] if pending else stage
            store.save(
                thread_id,
                "failed",
                failed_stage,
                last_error=f"{type(exc).__name__}: {exc}",
            )
            raise

        card = _complete_audit(
            (await graph.aget_state(config)).values["card"], trace, bool(snapshot.next)
        )
        if trace is not None:
            trace.set_output(_trace_output_summary(card))
            _record_screening_scores(trace, card)

    store.save(thread_id, "completed", stage or "compose_card", dossier=card)
    return card


# 완료 심사 발행: 저장된 카드를 Notion에 발행하고, 발행 주소를 dossier에 기록
def publish_run(
    thread_id: str,
    store: RunStore,
    client: NotionClient,
    card_version: int = CARD_VERSION,
    tracer: ScreeningTracer | None = None,
) -> dict[str, Any]:
    thread_id = validate_thread_id(thread_id)
    row = store.load(thread_id)
    if row is None or row["status"] != "completed" or not row["dossier"]:
        raise ValueError("완료된 심사만 발행할 수 있음")
    result = publish_card(
        row["dossier"], thread_id, client, store, card_version, tracer=tracer
    )
    if result["status"] == "published" and result["url"]:
        dossier = {**row["dossier"], "notion_url": result["url"]}
        store.save(thread_id, "completed", row["current_stage"], dossier=dossier)
    return result
