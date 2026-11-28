# 챗봇 4 | 부서 필터와 관련도 임계치를 적용해 질문에 관련된 규정 청크를 검색합니다.
from langchain_core.documents import Document

from shared.core.config import settings
from shared.core.logger import get_logger
from shared.core.vector_store import get_vector_store

logger = get_logger(__name__)


# 질문과 검색 조건을 받아 임계치를 통과한 규정 청크를 최대 top_k개 반환합니다.
def retrieve_policy_chunks(
    question: str,
    department: str | None = None,
    top_k: int = 4,
    score_threshold: float = 0.35,
) -> list[Document]:
    vector_store = get_vector_store(settings.CHATBOT_COLLECTION)

    search_kwargs: dict = {
        "k": top_k,
        "score_threshold": score_threshold,
    }

    if department:
        search_kwargs["filter"] = {"department": {"$eq": department}}  # $eq는 “같다”

    retriever = vector_store.as_retriever(
        search_type="similarity_score_threshold",
        search_kwargs=search_kwargs,
    )
    docs = retriever.invoke(question)

    logger.info(
        "질의 검색 완료: question='%s', department='%s' -> %d건",
        question,
        department or "전체",
        len(docs),
    )
    return docs
