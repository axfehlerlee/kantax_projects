from fastapi import FastAPI
from shared.infra.database import db_manager
from wiring.business import wire_business_dependencies
from wiring.marketing import wire_marketing_dependencies
from wiring.planner import wire_planner_dependencies

async def init_infrastructure() -> None:
    """애플리케이션 기동 시 전역 인프라(DB 커넥션 풀 등) 초기화"""
    await db_manager.initialize()

async def shutdown_infrastructure() -> None:
    """애플리케이션 종료 시 전역 인프라 안전 해제"""
    await db_manager.close()

def wire_dependencies(app: FastAPI) -> None:
    """모든 도메인의 DI 의존성을 일괄 등록"""
    # 여행 플래너 도메인 와이어링
    wire_planner_dependencies(app)
    wire_marketing_dependencies(app)
    wire_business_dependencies(app)


__all__ = [
    "init_infrastructure",
    "shutdown_infrastructure",
    "wire_dependencies",
]