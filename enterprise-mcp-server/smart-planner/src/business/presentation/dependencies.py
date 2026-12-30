from business.application.service import BusinessApplicationService
from business.domain.service.workflow_service import HierarchicalWorkflowEngine


def provide_workflow_engine() -> HierarchicalWorkflowEngine:
    raise NotImplementedError


def provide_business_service() -> BusinessApplicationService:
    raise NotImplementedError
