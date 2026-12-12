from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from hr_screener.application import workflow_nodes
from hr_screener.domain.state import CandidateScreeningState


# 협업 평가 서브그래프 출력: 부모에 돌려줄 필드 (누적 필드 중복 방지를 위해 제한)
class PeerReviewOutput(TypedDict):
    tech_review: dict[str, Any] | None
    hr_review: dict[str, Any] | None


# 시작 분기: 최초에는 독립 평가 후 토론, 재심의에서는 기존 평가를 사용해 토론만 진행
def route_peer_start(state: CandidateScreeningState) -> list[str]:
    if state["tech_review"] is None or state["hr_review"] is None:
        return ["review_tech", "review_hr"]
    return ["debate_tech", "debate_hr"]


# 협업 평가 서브그래프 빌더: 독립 평가(병렬) 후 상호 응답(병렬)의 컴파일 (평가·응답 제공자 교체 가능)
def build_peer_review_subgraph(opinion_fn=None, response_fn=None, max_workers=1):
    graph = StateGraph(CandidateScreeningState, output_schema=PeerReviewOutput)
    graph.add_node(
        "review_tech", lambda s: workflow_nodes.review_tech(s, opinion_fn, max_workers)
    )
    graph.add_node(
        "review_hr", lambda s: workflow_nodes.review_hr(s, opinion_fn, max_workers)
    )
    graph.add_node(
        "debate_tech", lambda s: workflow_nodes.debate_tech(s, response_fn, max_workers)
    )
    graph.add_node(
        "debate_hr", lambda s: workflow_nodes.debate_hr(s, response_fn, max_workers)
    )

    graph.add_conditional_edges(
        START,
        route_peer_start,
        ["review_tech", "review_hr", "debate_tech", "debate_hr"],
    )
    # 두 독립 평가가 모두 끝난 뒤에 토론 시작: 서로의 최신 의견을 읽기 위함
    graph.add_edge(["review_tech", "review_hr"], "debate_tech")
    graph.add_edge(["review_tech", "review_hr"], "debate_hr")
    graph.add_edge("debate_tech", END)
    graph.add_edge("debate_hr", END)
    return graph.compile()
