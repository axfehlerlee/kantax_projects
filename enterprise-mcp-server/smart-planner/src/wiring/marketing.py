from fastapi import FastAPI
from marketing.application.service import MarketingApplicationService
from marketing.domain.service.workflow_service import SupervisorWorkflowEngine
from marketing.infrastructure.langgraph.engine import LangGraphMarketingSupervisorEngine
from marketing.presentation.dependencies import provide_marketing_service, provide_workflow_engine
from shared.infra.database import db_manager

marketing_adapter = LangGraphMarketingSupervisorEngine(db_manager=db_manager)

def create_workflow_engine() -> SupervisorWorkflowEngine:
    return marketing_adapter

def create_marketing_service() -> MarketingApplicationService:
    return MarketingApplicationService(workflow_engine=marketing_adapter)

def wire_marketing_dependencies(app: FastAPI) -> None:
    app.dependency_overrides.update({
        provide_workflow_engine: create_workflow_engine,
        provide_marketing_service: create_marketing_service,
    })