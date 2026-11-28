# 추천 2 | 상품 JSON 로딩·기존 상품 확인·신규 상품 배치 적재
import json
from pathlib import Path

from shared.core.exceptions import NotFoundException
from shared.core.logger import get_logger
from langchain_core.documents import Document
from src.recommend.schemas import KoreanProductMetadata
from shared.core.config import settings
from shared.core.vector_store import get_raw_db_connection, get_vector_store

logger = get_logger(__name__)

# 상품 JSON 파일 존재 확인 및 데이터 로딩
def load_catalog(file_path: str) -> list[dict]:
    path = Path(file_path)

    if not path.exists():
        raise NotFoundException(
            f"상품 데이터 파일을 찾을 수 없습니다: {file_path}"
        )

    return json.loads(path.read_text(encoding="utf-8"))

# 상품 한 건의 검색 본문 구성 및 메타데이터 변환
def _item_to_document(item: dict) -> Document:
    page_content = (
        f"[상품코드: {item['product_id']} | 모델코드: {item['model_code']}] {item['title']}\n"
        f"브랜드: {item['brand']} | 카테고리: {item['category']} | 가격: {item['price']:,}원\n"
        f"상세스펙: {item['specs']}\n"
        f"상품설명: {item['description']}\n"
        f"구매자리뷰: {item['reviews']}"
    )

    meta = KoreanProductMetadata(
        product_id=item["product_id"],
        model_code=item["model_code"],
        title=item["title"],
        brand=item["brand"],
        category=item["category"],
        price=int(item["price"]),
    )

    return Document(
        page_content=page_content,
        metadata=meta.model_dump(),
    )
# 추천 컬렉션에 저장된 기존 상품 ID 집합 조회
def _fetch_existing_product_ids() -> set[str]:
    query = """
        SELECT e.cmetadata->>'product_id'
        FROM langchain_pg_embedding e
        JOIN langchain_pg_collection c
            ON e.collection_id = c.uuid
        WHERE c.name = %s
    """

    with get_raw_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (settings.RECOMMEND_COLLECTION,))
            return {row[0] for row in cur.fetchall() if row[0]}

# 상품 로딩·기존 ID 비교·신규 적재 대상 구성
def sync_korean_products(
    file_path: str = "data/korean_products.json",
    batch_size: int = 100,
) -> dict:
    if batch_size <= 0:
        raise ValueError("배치 크기는 0보다 커야 합니다.")
    store = get_vector_store(settings.RECOMMEND_COLLECTION)
    raw_items = load_catalog(file_path)
    existing_ids = _fetch_existing_product_ids()

    unique_items = {item["product_id"]: item for item in raw_items}
    new_docs = [_item_to_document(item) for pid, item in unique_items.items() if pid not in existing_ids]
    skipped_count = len(raw_items) - len(new_docs)
    if new_docs:
        store = get_vector_store(settings.RECOMMEND_COLLECTION)

        for start in range(0, len(new_docs), batch_size):
            batch = new_docs[start : start + batch_size]
            batch_ids = [
                doc.metadata["product_id"]
                for doc in batch
            ]
            store.add_documents(batch, ids=batch_ids)

            logger.info(
                "상품 카탈로그 배치 적재 진행: %d / %d건 완료",
                start + len(batch),
                len(new_docs),
            )

    return {
        "file_path": file_path,
        "total_in_json": len(raw_items),
        "newly_inserted_count": len(new_docs),
        "skipped_existing_count": skipped_count,
    }
