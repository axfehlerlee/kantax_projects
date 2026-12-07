from fastapi import FastAPI
from planner.application.service import PlannerApplicationService
from planner.domain.service.notification_service import NotificationDomainService
from planner.domain.service.workflow_service import PlannerWorkflowEngine
from planner.infrastructure.langgraph.engine import LangGraphPlannerEngine
from planner.infrastructure.slack.slack_sse_adapter import SlackSSEMCPNotificationAdapter
from planner.presentation.dependencies import (
    provide_notification_service,
    provide_planner_service,
    provide_workflow_engine,
)
from shared.infra.database import db_manager

# 인프라 어댑터 인스턴스화
workflow_adapter = LangGraphPlannerEngine(db_manager=db_manager)
slack_mcp_adapter = SlackSSEMCPNotificationAdapter()

def create_workflow_engine() -> PlannerWorkflowEngine:
    return workflow_adapter

def create_notification_service() -> NotificationDomainService:
    return slack_mcp_adapter

def create_planner_service() -> PlannerApplicationService:
    return PlannerApplicationService(
        workflow_engine=workflow_adapter,
        notification_service=slack_mcp_adapter,
    )

def wire_planner_dependencies(app: FastAPI) -> None:
    app.dependency_overrides.update({
        provide_workflow_engine: create_workflow_engine,
        provide_notification_service: create_notification_service,
        provide_planner_service: create_planner_service,
    })