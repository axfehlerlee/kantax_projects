# 챗봇 1 | 규정 메타데이터·API 요청·LLM 답변의 데이터 형식을 정의합니다.
from typing import Self

from pydantic import BaseModel, Field, model_validator


# 청크의 출처·부서·순번·내용 해시를 검증하는 모델입니다.
class PolicyMetadata(BaseModel):
    """각 규정 청크에 붙일 메타데이터"""

    doc_id: str = Field(description="원본 문서 고유 식별자")
    department: str = Field(description="소관 부서")
    page: int = Field(default=1, description="원본 문서 페이지 번호")
    chunk_index: int = Field(description="문서 내 청크 순번")
    content_hash: str = Field(description="내용 비교용 SHA-256 해시")


# 청킹 비교에 사용할 파일 경로와 분할 크기를 받습니다.
class ChunkPreviewRequest(BaseModel):
    file_path: str = Field(default="data/hr_policy.txt")
    small_chunk_size: int = Field(default=100, ge=50, le=1000)
    large_chunk_size: int = Field(default=500, ge=100, le=2000)
    chunk_overlap: int = Field(default=50, ge=0, le=500)

    @model_validator(mode="after")
    def validate_chunk_overlap(self) -> Self:
        if self.chunk_overlap > self.large_chunk_size:
            raise ValueError("chunk_overlap은 large_chunk_size 이하여야 합니다.")
        return self


# 문서 적재에 사용할 문서 식별 정보와 청킹 설정을 받습니다.
class IndexDocumentRequest(BaseModel):
    file_path: str = Field(default="data/hr_policy.txt")
    doc_id: str = Field(default="hr_policy_2026")
    department: str = Field(default="인사팀")
    chunk_size: int = Field(default=500, ge=100, le=2000)
    chunk_overlap: int = Field(default=50, ge=0, le=500)

    @model_validator(mode="after")
    def validate_chunk_overlap(self) -> Self:
        if self.chunk_overlap > self.chunk_size:
            raise ValueError("chunk_overlap은 chunk_size 이하여야 합니다.")
        return self


# 질문·부서 필터·검색 개수·관련도 임계치를 받습니다.
class ChatbotAskRequest(BaseModel):
    question: str = Field(default="재택근무 코어타임은 몇 시부터 몇 시까지인가요?")
    department: str | None = Field(default="인사팀")
    top_k: int = Field(default=4, ge=1, le=10)
    score_threshold: float = Field(default=0.35, ge=0.0, le=1.0)

# LLM이 반환할 답변과 인용 번호의 구조를 정의합니다.
class CitedAnswerOutput(BaseModel):
    """LLM의 답변과 인용 번호"""

    answer: str = Field(description="제공된 문맥에 근거한 답변. 문장 끝에 [1], [2] 인용 표기")
    cited_numbers: list[int] = Field(
        default_factory=list,
        description="답변에서 실제 인용한 문맥 번호 목록"
    )
