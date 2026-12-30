from typing import TypedDict


class FnbProductTeamState(TypedDict):
    """[하위 F&B 상품기획팀 격리 상태] 메뉴 개발 팀 내부에서만 소비되는 스키마"""
    menu_task: str             # 상위 본부로부터 위임받은 메뉴 기획 과업
    recipe_and_costing: str    # 팀원들이 도출한 시그니처 메뉴 스펙 및 원가율


class PopupHeadquarterState(TypedDict):
    """[상위 신사업본부 전역 상태] 총괄 본부장이 지휘하는 거시 프로젝트 스키마"""
    project_vision: str        # 전사 팝업스토어 런칭 비전 및 컨셉
    assigned_division: str     # 본부장이 작업을 위임할 전문 하위 부서
    final_launch_spec: str     # 최종 확정된 런칭 스펙 보고서
