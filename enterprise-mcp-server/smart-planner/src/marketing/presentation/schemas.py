from pydantic import BaseModel, Field

class PopupCampaignRequest(BaseModel):
    thread_id: str = Field(min_length=2, description="캠페인 세션 식별자")
    concept_theme: str = Field(min_length=2, description="팝업스토어 기획 컨셉 (예: '약과를 재해석한 레트로 디저트 팝업')")

class PopupCampaignResponse(BaseModel):
    thread_id: str
    status: str
    final_output: str
    execution_history: list[str]
