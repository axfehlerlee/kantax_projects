# 챗봇 3 | 기존 해시와 비교해 새로운 내용의 청크만 임베딩·저장하며 이전 청크 삭제는 하지 않습니다.
from shared.core.config import settings
from shared.core.logger import get_logger
from shared.core.vector_store import get_raw_db_connection, get_vector_store
from src.chatbot.chunker import split_and_enrich

logger = get_logger(__name__)


# 해당 컬렉션과 문서 ID에 저장된 기존 내용 해시를 조회합니다.
def _fetch_existing_hashes(doc_id: str) -> set[str]:
    query = """
        SELECT e.cmetadata->>'content_hash'
        FROM langchain_pg_embedding e
        JOIN langchain_pg_collection c
            ON e.collection_id = c.uuid
        WHERE c.name = %s
          AND e.cmetadata->>'doc_id' = %s
    """

    with get_raw_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (settings.CHATBOT_COLLECTION, doc_id))
            return {row[0] for row in cur.fetchall() if row[0]}


# 기존 해시에 없는 청크만 임베딩·저장하고 처리 개수를 반환합니다.
def index_policy_document(
    file_path: str,
    doc_id: str,
    department: str,
    chunk_size: int = 500,
    chunk_overlap: int = 50,
) -> dict:
    chunks = split_and_enrich(file_path, doc_id, department, chunk_size, chunk_overlap)
    existing_hashes = _fetch_existing_hashes(doc_id)

    new_chunks = [
        chunk
        for chunk in chunks
        if chunk.metadata["content_hash"] not in existing_hashes
    ]
    skipped_count = len(chunks) - len(new_chunks)
    if new_chunks:
        vector_store = get_vector_store(settings.CHATBOT_COLLECTION)
        custom_ids = [
            f"{doc_id}_{chunk.metadata['chunk_index']}_{chunk.metadata['content_hash'][:8]}"
            for chunk in new_chunks
        ]
        vector_store.add_documents(new_chunks, ids=custom_ids)

        logger.info(
            "[%s] 신규 청크 %d건 적재 완료 (스킵: %d건)",
            doc_id,
            len(new_chunks),
            skipped_count,
        )

    return {
        "doc_id": doc_id,
        "department": department,
        "total_chunks": len(chunks),
        "inserted_chunks": len(new_chunks),
        "skipped_chunks": skipped_count,
    }
