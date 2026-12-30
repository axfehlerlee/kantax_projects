from dataclasses import dataclass
from typing import Protocol, runtime_checkable
from marketing.domain.enums import CampaignStatus

@dataclass(frozen=True)
class SupervisorExecutionResult:
    """오케스트레이션 결과를 응용 서비스로 전달하는 도메인 결과 객체"""
    thread_id: str
    status: CampaignStatus
    final_output: str
    execution_history: list[str]

@runtime_checkable
class SupervisorWorkflowEngine(Protocol):
    """마케팅 팀장(Supervisor) 멀티 에이전트 워크플로우 엔진 포트"""
    async def execute_campaign(
        self,
        thread_id: str,
        concept_theme: str,
    ) -> SupervisorExecutionResult: ...
