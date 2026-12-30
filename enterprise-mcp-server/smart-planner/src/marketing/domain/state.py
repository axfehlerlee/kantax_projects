from typing import Annotated, TypedDict

def merge_campaign_records(current: list[str], update: list[str] | str) -> list[str]:
    """팀원들의 작업 기록을 누적 보관하는 리듀서"""
    if isinstance(update, str):
        return current + [update]
    return current + update if update else current

class MarketingTeamState(TypedDict):
    """바이럴 마케팅팀 공유 상태 스키마"""
    concept_theme: str                                     # 팝업스토어 기획 컨셉/주제
    history: Annotated[list[str], merge_campaign_records]  # 트렌드 분석 및 카피라이팅 누적 이력
    next_worker: str                                       # 팀장이 지정한 다음 작업자
    final_output: str                                      # 최종 완성된 바이럴 마케팅 기획서
    iteration_count: int                                   # 무한 루프 방지용 계수기
