# 챗봇 5 | 검색된 규정 청크를 근거로 답변을 생성하고 인용 번호를 출처와 연결합니다.
from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate

from shared.core.logger import get_logger
from shared.core.vector_store import get_llm
from src.chatbot.retriever import retrieve_policy_chunks
from src.chatbot.schemas import CitedAnswerOutput

logger = get_logger(__name__)

SYSTEM_PROMPT = """당신은 사내 규정을 안내하는 AI 어시스턴트입니다.
반드시 아래 제공된 [참고 규정 문맥]에 포함된 사실만을 근거로 답변하세요.

[작성 규칙]
1. 문맥에 근거가 없다면 answer에 "제공된 사내 규정에서 관련 내용을 찾을 수 없습니다."라고 작성하고 cited_numbers는 빈 리스트([])로 반환하세요.
2. 근거가 있는 답변의 문장 끝에는 문맥 번호(예: [1], [2])를 표기하세요.
3. 실제 인용한 문맥 번호만 cited_numbers에 정수로 포함하세요.

[참고 규정 문맥]
{context}
"""


# 검색된 청크에 번호와 출처 정보를 붙여 하나의 문맥 문자열로 만듭니다.
def _format_numbered_context(docs: list[Document]) -> str:
    blocks = []

    for idx, doc in enumerate(docs, start=1):
        meta = doc.metadata
        header = (
            f"[{idx}] 문서ID: {meta.get('doc_id')} | "
            f"부서: {meta.get('department')} | "
            f"페이지: {meta.get('page')}p"
        )
        blocks.append(f"{header}\n{doc.page_content}")

    return "\n\n---\n\n".join(blocks)


# 규정을 검색하고 근거가 없으면 모델 호출 없이 안내를 반환합니다.
def ask_policy_chatbot(
    question: str,
    department: str | None = None,
    top_k: int = 4,
    score_threshold: float = 0.35,
) -> dict:
    docs = retrieve_policy_chunks(question, department, top_k, score_threshold)

    if not docs:
        return {
            "question": question,
            "answer": "제공된 사내 규정에서 관련 내용을 찾을 수 없습니다.",
            "citations": [],
            "retrieved_count": 0,
        }

    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SYSTEM_PROMPT),
            ("human", "{question}"),
        ]
    )
    structured_llm = get_llm().with_structured_output(CitedAnswerOutput)
    chain = prompt | structured_llm

    result: CitedAnswerOutput = chain.invoke(
        {
            "context": _format_numbered_context(docs),
            "question": question,
        }
    )

    citations = []

    for num in result.cited_numbers:
        if 1 <= num <= len(docs):
            meta = docs[num - 1].metadata
            citations.append(
                {
                    "ref_number": num,
                    "doc_id": meta.get("doc_id"),
                    "department": meta.get("department"),
                    "page": meta.get("page"),
                }
            )

    return {
        "question": question,
        "answer": result.answer,
        "citations": citations,
        "retrieved_count": len(docs),
    }
