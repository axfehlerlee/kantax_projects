from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from hr_screener.application import workflow_nodes
from hr_screener.application.ports import SalaryLookup, ScreeningTracer
from hr_screener.domain.state import CandidateScreeningState


# 서류 검증 서브그래프 출력: 부모에 돌려줄 필드 (누적 필드 중복 방지를 위해 제한)
class DocumentScreeningOutput(TypedDict):
    resume_facts: dict[str, Any] | None


# 서류 검증 서브그래프 빌더: 서류 검증 노드와 입력·처우 조회·트레이서의 결합·컴파일
def build_document_subgraph(
    candidate: dict[str, Any],
    bands: dict[str, Any],
    salary_lookup: SalaryLookup | None = None,
    tracer: ScreeningTracer | None = None,
):
    graph = StateGraph(CandidateScreeningState, output_schema=DocumentScreeningOutput)
    graph.add_node(
        "verify_documents",
        lambda state: workflow_nodes.verify_documents(
            state, candidate, bands, salary_lookup, tracer=tracer
        ),
    )
    graph.add_edge(START, "verify_documents")
    graph.add_edge("verify_documents", END)
    return graph.compile()
