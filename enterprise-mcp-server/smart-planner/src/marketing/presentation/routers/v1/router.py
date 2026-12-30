from fastapi import APIRouter, Depends, status
from marketing.application.service import MarketingApplicationService
from marketing.presentation.dependencies import provide_marketing_service
from marketing.presentation.schemas import PopupCampaignRequest, PopupCampaignResponse
from shared.core.schemas import APIResponse

router = APIRouter(prefix="/v1/marketing", tags=["Seongsu Popup Marketing (Supervisor)"])

@router.post("/campaigns", response_model=APIResponse[PopupCampaignResponse], status_code=status.HTTP_201_CREATED)
async def create_popup_campaign(
    req: PopupCampaignRequest,
    service: MarketingApplicationService = Depends(provide_marketing_service),
):
    result = await service.run_popup_campaign(req.thread_id, req.concept_theme)
    return APIResponse.ok(data=PopupCampaignResponse(
        thread_id=result.thread_id,
        status=result.status.value,
        final_output=result.final_output,
        execution_history=result.execution_history,
    ))
