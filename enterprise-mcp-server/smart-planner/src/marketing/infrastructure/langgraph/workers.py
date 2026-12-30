from shared.core.exceptions import SharedException
from typing import Any
from marketing.domain.state import MarketingTeamState
from shared.core.logger import get_logger
from shared.infra.llm import get_llm

logger = get_logger(__file__)

def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(str(item.get("text", item)) if isinstance(item, dict) else str(item) for item in content)
    return str(content)

def trend_researcher_node(state: MarketingTeamState) -> dict:
    """트렌드 분석가 노드: 성수동 2030 타겟 핫플/디저트 트렌드 2가지 수집"""
    llm = get_llm()
    prompt = f"""
        당신은 성수동 트렌드 분석 전문가입니다.
        팝업 컨셉: '{state['concept_theme']}'

        현재 성수동 2030 세대가 열광하는 최신 F&B/굿즈 트렌드 2가지를 분석하고 팝업스토어에 접목할 수 있는 핵심 요소를 간결하게 정리하세요."""

    response = llm.invoke(prompt)
    result_text = _extract_text(response.content).strip()
    if not result_text:
        raise SharedException("마케팅 작업 결과가 비어 있습니다.", 502, "MARKETING_EMPTY")

    logger.info("[Worker: Trend Researcher] 트렌드 분석 완료")
    return {"history": [f"[성수동 트렌드 분석]:\n{result_text}"]}

def copywriter_node(state: MarketingTeamState) -> dict:
    """카피라이터 노드: 트렌드 분석 결과를 바탕으로 인스타 릴스 후킹 카피와 슬로건 도출"""
    llm = get_llm()
    history_context = "\n\n".join(state.get("history", []))
    prompt = f"""
        당신은 바이럴 마케팅 카피라이터입니다.
        팝업 컨셉: {state['concept_theme']}

        선행 조사된 트렌드 분석 내역:\n{history_context}

        위 트렌드를 녹여 성수동 팝업스토어를 위한 다음 산출물을 완성하세요:
        1. 인스타그램 릴스/쇼츠 후킹 썸네일 카피 (3개)
        2. 팝업스토어 메인 슬로건 (1줄)
        3. 방문 인증샷 바이럴 해시태그 (#...)"""

    response = llm.invoke(prompt)
    result_text = _extract_text(response.content).strip()
    if not result_text:
        raise SharedException("마케팅 작업 결과가 비어 있습니다.", 502, "MARKETING_EMPTY")

    logger.info("[Worker: Copywriter] 바이럴 카피 작성 완료")
    return {
        "history": [f"[바이럴 카피 기획]:\n{result_text}"],
        "final_output": result_text,
    }
