# 평가 1 | 기준 QA 데이터셋 준비 및 파이프라인 출력 수집
import json
import re
from pathlib import Path
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from shared.core.exceptions import SharedException
from shared.core.vector_store import get_llm
from src.evaluation.schemas import EvalQAItem
from src.recommend.hybrid_rrf import hybrid_rrf_search, search_vector_catalog
from src.recommend.query_rewriter import rewrite_query_from_activity
from src.recommend.reranker import rerank_and_compress_candidates
from src.recommend.schemas import UserActivityLog

EVAL_DATASET_PATH = Path("data/eval_golden_dataset.json")

# 상품 카탈로그 원문 기반 기준 QA 초기 데이터
DEFAULT_GOLDEN_QA: list[dict] = [{'question_id': 'QA-001', 'query_type': 'exact_keyword', 'question': '모델코드 16ZD90SP-KR0193 상품의 스펙과 가격은 무엇인가요?', 'ground_truth': 'LG전자 그램 프로 16 (코어 울트라7 / RTX4070 8GB / 64GB / 512GB NVMe) [16ZD90SP-KR0193]. 스펙: 1.19kg, 코어 울트라7, RTX4070 8GB, 64GB, 512GB NVMe. 가격: 1,500,000원.', 'category': '노트북', 'max_budget': 1500000, 'activity_keywords': ['16ZD90SP-KR0193']}, {'question_id': 'QA-002', 'query_type': 'single_hop', 'question': '모델코드 27UQ850V-KR0002 상품의 스펙과 가격은 무엇인가요?', 'ground_truth': 'LG전자 울트라파인 4K UHD (27인치 4K / KVM 스위치 내장 / DCI-P3 98% / 피벗/엘리베이션 스탠드) [27UQ850V-KR0002]. 스펙: IPS Black, 27인치 4K, KVM 스위치 내장, DCI-P3 98%, 피벗/엘리베이션 스탠드. 가격: 460,000원.', 'category': '모니터', 'max_budget': 460000, 'activity_keywords': ['27UQ850V-KR0002']}, {'question_id': 'QA-003', 'query_type': 'single_hop', 'question': '모델코드 TS4-US-AMZ-KR0032 상품의 스펙과 가격은 무엇인가요?', 'ground_truth': '칼디짓 TS4 썬더볼트4 독 (썬더볼트4 40Gbps / 98W PD 충전 / 듀얼 4K 60Hz 출력 / 알루미늄 스탠드형) [TS4-US-AMZ-KR0032]. 스펙: 18포트 확장, 썬더볼트4 40Gbps, 98W PD 충전, 듀얼 4K 60Hz 출력, 알루미늄 스탠드형. 가격: 399,000원.', 'category': '도킹스테이션', 'max_budget': 399000, 'activity_keywords': ['TS4-US-AMZ-KR0032']}]

# 상품 카탈로그 기준 평가셋 로딩 및 초기 생성
def load_or_create_golden_dataset() -> list[EvalQAItem]:
    EVAL_DATASET_PATH.parent.mkdir(exist_ok=True)
    if not EVAL_DATASET_PATH.exists():
        EVAL_DATASET_PATH.write_text(
            json.dumps(DEFAULT_GOLDEN_QA, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    raw_list = json.loads(EVAL_DATASET_PATH.read_text(encoding="utf-8"))
    if raw_list == []:
        raise SharedException(
            message="기준 평가셋에 질문을 한 개 이상 등록해야 합니다.",
            status_code=500,
            error_code="EMPTY_EVALUATION_DATASET",
        )
    return [EvalQAItem(**item) for item in raw_list]

# 코드가 포함된 가격·사양 조회는 검색 문서의 원문 필드만 사용합니다.
_MODEL_CODE = re.compile(r"(?<![A-Za-z0-9-])[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+(?![A-Za-z0-9-])")


def _exact_spec_answer(question: str, docs: list[Document]) -> str | None:
    if "가격" not in question or not any(word in question for word in ("스펙", "사양")):
        return None
    codes = {m.group().upper() for m in _MODEL_CODE.finditer(question) if any(c.isdigit() for c in m.group())}
    if len(codes) != 1:
        return None
    code = codes.pop()
    for doc in docs:
        meta = doc.metadata
        if str(meta.get("model_code", "")).upper() != code:
            continue
        spec = next((line.removeprefix("상세스펙: ").strip() for line in doc.page_content.splitlines()
                     if line.startswith("상세스펙: ")), "")
        price = meta.get("price")
        if spec and isinstance(price, int):
            return f"모델코드 {code}의 가격은 {price:,}원입니다. 주요 스펙: {spec}."
    return f"검색된 상품 문서에서 모델코드 {code}의 가격과 스펙을 확인할 수 없습니다."


# 그 외 질문도 같은 근거 기반 생성기를 사용해 검색 전략의 차이를 비교합니다.
def _answer_from_context(question: str, docs: list[Document]) -> str:
    exact_answer = _exact_spec_answer(question, docs)
    if exact_answer is not None:
        return exact_answer
    if not docs:
        return "검색 결과에서 요청한 상품 정보를 확인할 수 없습니다."
    prompt = ChatPromptTemplate.from_template(
        "아래 [상품 문맥]에 명시된 정보만 사용하여 [질문]에 직접 답하세요. "
        "질문에서 요청하지 않은 구매 리뷰, 추천 사유, 활동 이력은 제외하세요. "
        "근거가 없으면 정보를 확인할 수 없다고 답하세요.\n\n"
        "[상품 문맥]\n{context}\n\n[질문]: {question}"
    )
    return (prompt | get_llm() | StrOutputParser()).invoke({
        "context": "\n\n".join(doc.page_content for doc in docs),
        "question": question,
    })


# 평가 질문별 실제 검색 문맥·생성 답변 수집
def collect_pipeline_outputs(pipeline_mode: str, top_k: int = 3) -> list[dict]:
    if pipeline_mode not in {"vector_only", "hybrid_rerank"}:
        raise ValueError("지원하지 않는 파이프라인 모드")
    qa_items = load_or_create_golden_dataset()
    collected: list[dict] = []

    for item in qa_items:
        if pipeline_mode == "vector_only":
            # [Baseline] 활동 로그 변환 및 BM25 없이 순수 Vector 검색만 수행 (1,000개 중 파생 모델 구분 취약)
            vec_hits = search_vector_catalog(item.question, top_k=top_k, category=item.category, max_budget=item.max_budget)
            docs = [doc for doc, _ in vec_hits]
        else:
            # [Improved] 활동 로그 Query Rewrite + BM25/Vector 하이브리드 RRF + 메타데이터 필터 + Re-ranking
            log = UserActivityLog(
                recent_searches=item.activity_keywords,
                clicked_products=[],
                preferred_category=item.category,
                max_budget=item.max_budget,
            )
            rewritten = rewrite_query_from_activity(item.question, log)
            candidates = hybrid_rrf_search(
                keyword_query=rewritten.keyword_query,
                semantic_query=rewritten.semantic_query,
                bm25_weight=0.6,
                vector_weight=0.4,
                top_k=top_k * 2,
                category=log.preferred_category,
                max_budget=log.max_budget,
            )
            reranked = rerank_and_compress_candidates(
                user_request=item.question,
                intent_summary=rewritten.intent_summary,
                hybrid_candidates=candidates,
                top_k=top_k,
            )
            candidate_map = {c["document"].metadata["product_id"]: c["document"] for c in candidates}
            docs = [candidate_map[r["product_id"]] for r in reranked]

        answer = _answer_from_context(item.question, docs)
        contexts = [doc.page_content for doc in docs]
        collected.append({
            "question_id": item.question_id,
            "query_type": item.query_type,
            "question": item.question,
            "contexts": contexts,
            "answer": answer,
            "ground_truth": item.ground_truth,
        })

    return collected
