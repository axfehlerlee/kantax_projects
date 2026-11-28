# 챗봇 2 | 문서를 읽고 청킹을 비교하며 각 청크에 메타데이터와 SHA-256 해시를 붙입니다.
import hashlib
from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from shared.core.exceptions import NotFoundException
from src.chatbot.schemas import PolicyMetadata


# 문자열 → UTF-8 바이트 → SHA-256 계산 → 16진수 문자열
# 문자열의 UTF-8 바이트로 SHA-256 해시 문자열을 계산합니다.
def compute_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# 파일 존재를 확인하고 PDF 또는 텍스트를 Document 목록으로 읽습니다.
def load_document(file_path: str) -> list[Document]:
    path = Path(file_path)

    if not path.exists():
        raise NotFoundException(f"지정한 문서 파일을 찾을 수 없습니다: {file_path}")

    loader = (
        PyPDFLoader(str(path))
        if path.suffix.lower() == ".pdf"
        else TextLoader(str(path), encoding="utf-8")
    )
    return loader.load()


# 같은 문서를 두 크기로 나눠 청크 개수와 첫 본문을 비교합니다.
def preview_chunking(
    file_path: str,
    small_size: int,
    large_size: int,
    overlap: int,
) -> dict:
    raw_docs = load_document(file_path)
    separators = ["\n\n", "\n", ". ", " ", ""]

    small_chunks = RecursiveCharacterTextSplitter(
        chunk_size=small_size,
        chunk_overlap=min(20, overlap),
        separators=separators,
    ).split_documents(raw_docs)

    large_chunks = RecursiveCharacterTextSplitter(
        chunk_size=large_size,
        chunk_overlap=overlap,
        separators=separators,
    ).split_documents(raw_docs)

    return {
        "small_strategy": {
            "chunk_size": small_size,
            "count": len(small_chunks),
            "sample": small_chunks[0].page_content if small_chunks else "",
        },
        "large_strategy": {
            "chunk_size": large_size,
            "count": len(large_chunks),
            "sample": large_chunks[0].page_content if large_chunks else "",
        },
    }


# 문서를 분할하고 각 청크에 검증된 메타데이터와 내용 해시를 붙입니다.
def split_and_enrich(
    file_path: str,
    doc_id: str,
    department: str,
    chunk_size: int,
    chunk_overlap: int,
) -> list[Document]:
    raw_docs = load_document(file_path)

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks = splitter.split_documents(raw_docs)
    enriched: list[Document] = []

    for idx, chunk in enumerate(chunks):
        text = chunk.page_content.strip()
        if not text:
            continue

        meta = PolicyMetadata(
            doc_id=doc_id,
            department=department,
            page=chunk.metadata.get("page", 0) + 1,
            chunk_index=idx,
            content_hash=compute_sha256(text),
        )
        enriched.append(
            Document(
                page_content=text,
                metadata=meta.model_dump(),
            )
        )

    return enriched
