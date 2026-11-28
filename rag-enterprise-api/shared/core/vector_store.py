# 공통 3 | 설정을 받아 LLM·임베딩·PGVector 객체와 직접 SQL용 DB 연결을 생성합니다.
from typing import Protocol, Any
import psycopg
from langchain.chat_models import init_chat_model
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.vectorstores import VectorStore
from langchain_openai import OpenAIEmbeddings
from langchain_postgres import PGVector
from langchain_postgres.vectorstores import DistanceStrategy
from shared.core.config import settings
from shared.core.logger import get_logger

# get_vector_store("company_policies")
#  → get_embeddings()
#  → PGVector에 임베딩 모델·컬렉션명·DB 주소 전달

logger = get_logger(__name__)

# settings의 모델 설정으로 채팅 모델 객체를 생성합니다.
def get_llm() -> BaseChatModel:
    """설정된 프로바이더에 맞는 채팅 모델 인스턴스를 추상 타입으로 반환합니다."""
    return init_chat_model(
        model=settings.LLM_MODEL,
        model_provider=settings.LLM_PROVIDER,
        api_key=settings.API_KEY,
        reasoning_effort=settings.REASONING_EFFORT,
    )

# settings의 임베딩 모델 설정으로 임베딩 객체를 생성합니다.
def get_embeddings() -> Embeddings:
    """임베딩 모델 인스턴스를 공통 Embeddings 인터페이스로 반환합니다."""
    return OpenAIEmbeddings(
        model=settings.EMBEDDING_MODEL,
        api_key=settings.API_KEY,
    )

# 임베딩 객체와 DB 설정을 연결해 지정 컬렉션의 저장소를 생성합니다.
def get_vector_store(collection_name: str) -> VectorStore:
    """지정된 컬렉션 이름의 벡터 스토어를 공통 VectorStore 인터페이스로 반환합니다."""
    return PGVector(
        embeddings=get_embeddings(),
        collection_name=collection_name,
        connection=settings.DATABASE_URL,
        distance_strategy=DistanceStrategy.COSINE,
        use_jsonb=True,
    )

# 직접 SQL용 DB 연결이 제공해야 할 메서드 형태를 정의합니다.
class DBConnection(Protocol):
    def cursor(self) -> Any: ...
    def commit(self) -> None: ...
    def rollback(self) -> None: ...
    def close(self) -> None: ...

# SQLAlchemy용 접속 주소를 변환해 psycopg 연결을 엽니다.
def get_raw_db_connection() -> DBConnection:
    """증분 해시 조회 및 BM25 코퍼스 로드를 위한 DB 커넥션을 반환합니다."""
    raw_dsn = settings.DATABASE_URL.replace("postgresql+psycopg://", "postgresql://")
    return psycopg.connect(raw_dsn)
