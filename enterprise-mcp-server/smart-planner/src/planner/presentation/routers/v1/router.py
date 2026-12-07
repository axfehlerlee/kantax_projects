from fastapi import APIRouter, Depends, status
from planner.application.service import PlannerApplicationService
from planner.domain.plan import ApprovalDecision
from planner.presentation.dependencies import provide_planner_service
from planner.presentation.schemas import (
    CreatePlanRequest,
    ManualApprovalRequest,
    PlanWorkflowResponse,
    RollbackRequest,
)
from shared.core.schemas import APIResponse

router = APIRouter(prefix="/v1/planner", tags=["Planner API"])

@router.post("/plans", response_model=APIResponse[PlanWorkflowResponse], status_code=status.HTTP_201_CREATED)
async def create_plan(
    req: CreatePlanRequest,
    service: PlannerApplicationService = Depends(provide_planner_service),
):
    res = await service.create_initial_plan(req.thread_id, req.city, req.max_budget, req.prompt)
    return APIResponse.ok(
        data=PlanWorkflowResponse(
            thread_id=res.thread_id,
            status=res.status.value,
            current_plan=res.plan_content,
            is_interrupted=res.is_interrupted,
        )
    )

@router.post("/plans/{thread_id}/approval", response_model=APIResponse[PlanWorkflowResponse])
async def submit_approval(
    thread_id: str,
    req: ManualApprovalRequest,
    service: PlannerApplicationService = Depends(provide_planner_service),
):
    decision = ApprovalDecision(action=req.action, comment=req.comment, override_budget=req.override_budget)
    res = await service.resume_hitl_approval(thread_id, decision)
    return APIResponse.ok(
        data=PlanWorkflowResponse(
            thread_id=res.thread_id,
            status=res.status.value,
            current_plan=res.plan_content,
            is_interrupted=res.is_interrupted,
        )
    )

@router.post("/plans/{thread_id}/rollback", response_model=APIResponse[dict])
async def rollback_plan(
    thread_id: str,
    req: RollbackRequest,
    service: PlannerApplicationService = Depends(provide_planner_service),
):
    res = await service.rollback_and_fork(thread_id, req.steps_back, req.override_instruction)
    return APIResponse.ok(
        data={
            "thread_id": res.thread_id,
            "status": res.status.value,
            "forked_plan": res.plan_content,
            "is_interrupted": res.is_interrupted,
            "metadata": res.interrupt_payload,
        }
    )