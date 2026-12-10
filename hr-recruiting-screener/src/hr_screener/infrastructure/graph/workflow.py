from functools import partial
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from hr_screener.application import workflow_nodes
from hr_screener.application.ports import (
    DocumentSource,
    NotionClient,
    PdfExtractor,
    RunStore,
    SalaryLookup,
    ScreeningTracer,
)
from hr_screener.domain import card as domain_card
from hr_screener.domain import review as domain_review
from hr_screener.domain.state import CandidateScreeningState
from hr_screener.infrastructure.graph.document_subgraph import build_document_subgraph
from hr_screener.infrastructure.graph.peer_review_subgraph import (
    build_peer_review_subgraph,
)

# 조정 상한: 이 횟수에 도달하면 합의 여부와 무관하게 위원장 판정 확정
MAX_RECONCILIATION = 2


# 팩트 확정 분기: 서류 확정 전이면 서류 검증, 확정 후(재심의)면 교차 평가로 이동
def route_after_supervisor(state: CandidateScreeningState) -> str:
    return "peer_review" if state["resume_facts"] is not None else "document_screening"


# 합의·조정 분기: 합의 도달 또는 조정 상한 도달 시 판정, 그 외 조정
def route_after_consensus(state: CandidateScreeningState) -> str:
    if state["is_consensus"] or state["reconciliation_attempts"] >= MAX_RECONCILIATION:
        return "supervisor_decide"
    return "reconcile"


# 메인 그래프 빌더: 노드·서브그래프·분기·선택적 Notion 자동 발행 노드의 연결과 컴파일
def build_graph(
    candidate: dict[str, Any],
    bands: dict[str, Any],
    checkpointer=None,
    salary_lookup: SalaryLookup | None = None,
    agent_provider=None,
    tracer: ScreeningTracer | None = None,
    notion_client: NotionClient | None = None,
    run_store: RunStore | None = None,
    document_source: DocumentSource | None = None,
    resume_file: str | None = None,
    pdf_extractor: PdfExtractor | None = None,
):
    graph = StateGraph(CandidateScreeningState)

    graph.add_node("main_supervisor", workflow_nodes.main_supervisor)
    graph.add_node(
        "document_screening",
        build_document_subgraph(
            candidate,
            bands,
            salary_lookup=salary_lookup,
            tracer=tracer,
            document_source=document_source,
            resume_file=resume_file,
            pdf_extractor=pdf_extractor,
        ),
    )
    graph.add_node(
        "peer_review",
        build_peer_review_subgraph(
            agent_provider.opinion if agent_provider else None,
            agent_provider.response if agent_provider else None,
            getattr(agent_provider, "max_workers", 1),
        ),
    )
    reconcile_node = domain_review.reconcile
    questions_node = domain_review.generate_interview_questions
    # AI 작성 설정: 조정안·면접 질문을 평가 측이 작성 (판정은 항상 코드 규칙)
    if getattr(agent_provider, "generates_text", False):
        reconcile_node = partial(reconcile_node, propose=agent_provider.propose)
        questions_node = partial(questions_node, draft=agent_provider.draft_questions)

    graph.add_node("check_consensus", domain_review.check_consensus)
    graph.add_node("reconcile", reconcile_node)
    graph.add_node("supervisor_decide", domain_review.supervisor_decide)
    graph.add_node("generate_interview_questions", questions_node)
    describe_run = getattr(agent_provider, "describe_run", None)

    def _compose_card(state: CandidateScreeningState) -> dict[str, Any]:
        update = domain_card.compose_card(state)
        if describe_run is not None:
            update["card"]["audit"] = describe_run(state)
        return update

    graph.add_node("compose_card", _compose_card)

    graph.add_edge(START, "main_supervisor")
    graph.add_conditional_edges(
        "main_supervisor",
        route_after_supervisor,
        ["document_screening", "peer_review"],
    )
    graph.add_edge("document_screening", "peer_review")
    graph.add_edge("peer_review", "check_consensus")
    graph.add_conditional_edges(
        "check_consensus",
        route_after_consensus,
        ["supervisor_decide", "reconcile"],
    )
    graph.add_edge("reconcile", "main_supervisor")
    graph.add_edge("supervisor_decide", "generate_interview_questions")
    graph.add_edge("generate_interview_questions", "compose_card")

    if notion_client is not None and run_store is not None:

        def _publish_node(
            state: CandidateScreeningState, config: RunnableConfig
        ) -> dict[str, Any]:
            thread_id = (config.get("configurable") or {}).get("thread_id")
            if not thread_id:
                raise ValueError("Notion 자동 발행에는 configurable.thread_id가 필요함")
            return workflow_nodes.publish_notion(
                state,
                thread_id=str(thread_id),
                notion_client=notion_client,
                store=run_store,
                tracer=tracer,
            )

        graph.add_node("publish_notion", _publish_node)
        graph.add_edge("compose_card", "publish_notion")
        graph.add_edge("publish_notion", END)
    else:
        graph.add_edge("compose_card", END)

    return graph.compile(checkpointer=checkpointer)
