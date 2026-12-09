from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from hr_screener.application import workflow_nodes
from hr_screener.application.ports import (
    DocumentSource,
    PdfExtractor,
    SalaryLookup,
    ScreeningTracer,
)
from hr_screener.domain.state import CandidateScreeningState


# 서류 검증 서브그래프 내부 상태: 파싱·처우 워커 결과를 부모 상태에 노출하지 않고 내부에서 조율
class DocumentScreeningState(CandidateScreeningState, total=False):
    parsed_resume: dict[str, Any] | None
    salary_result: dict[str, Any] | None


# 서류 검증 서브그래프 출력: 부모에 돌려줄 필드 (누적 필드 중복 방지를 위해 제한)
class DocumentScreeningOutput(TypedDict):
    resume_facts: dict[str, Any] | None


# 하위 스크리닝 리드 분기: 파싱 → 처우 조회 → 최종 팩트 확정 순으로 워커 지휘
def route_document_lead(state: DocumentScreeningState) -> str:
    if state.get("parsed_resume") is None:
        return "parse_resume_facts"
    if state.get("salary_result") is None:
        return "verify_salary_band"
    return "verify_documents"


# 계층형 서류 검증 서브그래프 빌더: 하위 스크리닝 리드(Sub-Supervisor)가 파싱·처우 워커를 조율
def build_document_subgraph(
    candidate: dict[str, Any],
    bands: dict[str, Any],
    salary_lookup: SalaryLookup | None = None,
    tracer: ScreeningTracer | None = None,
    document_source: DocumentSource | None = None,
    resume_file: str | None = None,
    pdf_extractor: PdfExtractor | None = None,
):
    graph = StateGraph(DocumentScreeningState, output_schema=DocumentScreeningOutput)
    graph.add_node("document_lead", workflow_nodes.document_lead)
    graph.add_node(
        "parse_resume_facts",
        lambda state: workflow_nodes.parse_resume_facts(
            state,
            candidate,
            source=document_source,
            file_ref=resume_file,
            extract_pages=pdf_extractor,
            tracer=tracer,
        ),
    )
    graph.add_node(
        "verify_salary_band",
        lambda state: workflow_nodes.verify_salary_band(
            state, candidate, bands, salary_lookup=salary_lookup, tracer=tracer
        ),
    )
    graph.add_node(
        "verify_documents",
        lambda state: workflow_nodes.verify_documents(
            state, candidate, bands, salary_lookup=salary_lookup, tracer=tracer
        ),
    )

    graph.add_edge(START, "document_lead")
    graph.add_conditional_edges(
        "document_lead",
        route_document_lead,
        ["parse_resume_facts", "verify_salary_band", "verify_documents"],
    )
    graph.add_edge("parse_resume_facts", "document_lead")
    graph.add_edge("verify_salary_band", "document_lead")
    graph.add_edge("verify_documents", END)
    return graph.compile()
