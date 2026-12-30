from marketing.application.service import MarketingApplicationService
from marketing.domain.service.workflow_service import SupervisorWorkflowEngine

def provide_workflow_engine() -> SupervisorWorkflowEngine:
    raise NotImplementedError

def provide_marketing_service() -> MarketingApplicationService:
    raise NotImplementedError
