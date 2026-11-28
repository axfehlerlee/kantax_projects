# 챗봇 6 | 청킹 비교·문서 적재·질의응답 함수를 HTTP API로 연결합니다.
from fastapi import APIRouter

from shared.core.schemas import APIResponse
from src.chatbot.chunker import preview_chunking
from src.chatbot.generator import ask_policy_chatbot
from src.chatbot.indexer import index_policy_document
from src.chatbot.schemas import (
    ChatbotAskRequest,
    ChunkPreviewRequest,
    IndexDocumentRequest,
)

router = APIRouter(
    prefix="/v1/chatbot",
    tags=["[실습 1] 사내 규정 챗봇"],
)


# POST /v1/chatbot/chunks/preview
#  → ChunkPreviewRequest로 입력 검증
#  → preview_chunking() 실행
#  → APIResponse.ok()로 결과 반환


# 요청받은 청킹 설정으로 분할 결과를 비교하고 표준 성공 응답으로 반환합니다.
@router.post("/chunks/preview", response_model=APIResponse[dict])
def preview_chunks_endpoint(req: ChunkPreviewRequest):
    data = preview_chunking(
        req.file_path,
        req.small_chunk_size,
        req.large_chunk_size,
        req.chunk_overlap,
    )
    return APIResponse.ok(
        data=data,
        message="청킹 전략 비교 실험이 완료되었습니다.",
    )


# 문서를 청킹하고 기존 해시와 비교해 새 청크만 임베딩·저장합니다.
@router.post("/documents/index", response_model=APIResponse[dict])
def index_document_endpoint(req: IndexDocumentRequest):
    data = index_policy_document(
        req.file_path,
        req.doc_id,
        req.department,
        req.chunk_size,
        req.chunk_overlap,
    )
    return APIResponse.ok(
        data=data,
        message="사내 규정 문서 증분 인덱싱이 완료되었습니다.",
    )


# 질문에 관련된 규정을 검색하고 답변과 출처를 표준 응답으로 반환합니다.
# router → generator → retriever → 규정 검색 → LLM 답변 생성 → 출처 연결
@router.post("/ask", response_model=APIResponse[dict])
def ask_chatbot_endpoint(req: ChatbotAskRequest):
    data = ask_policy_chatbot(
        req.question,
        req.department,
        req.top_k,
        req.score_threshold,
    )
    return APIResponse.ok(
        data=data,
        message="사내 규정 질의응답 생성이 완료되었습니다.",
    )
