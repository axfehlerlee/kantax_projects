from dataclasses import dataclass
from typing import Protocol, runtime_checkable
from business.domain.enums import ProjectStatus


@dataclass(frozen=True)
class HierarchicalExecutionResult:
    project_id: str
    status: ProjectStatus
    final_output: str


@runtime_checkable
class HierarchicalWorkflowEngine(Protocol):
    """계층적 신사업 추진본부 워크플로우 엔진 포트"""
    async def run_popup_project(
        self,
        project_id: str,
        project_vision: str,
    ) -> HierarchicalExecutionResult: ...
