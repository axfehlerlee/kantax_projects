from pydantic import BaseModel, Field


class BusinessProjectRequest(BaseModel):
    project_id: str = Field(min_length=2, description="신사업 프로젝트 고유 식별자")
    project_vision: str = Field(min_length=2, description="팝업스토어 전사 런칭 비전")


class BusinessProjectResponse(BaseModel):
    project_id: str
    status: str
    final_output: str
