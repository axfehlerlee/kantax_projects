# 평가 3 | RAGAS 평가 데이터 변환 및 네 가지 지표 측정
import math

from ragas import EvaluationDataset, evaluate
from ragas.embeddings import LangchainEmbeddingsWrapper
from ragas.llms import LangchainLLMWrapper
# 현재 설치 버전의 evaluate 호환 지표 클래스 사용
from ragas.metrics._context_precision import ContextPrecision
from ragas.metrics._context_recall import ContextRecall
from ragas.metrics._faithfulness import Faithfulness
from ragas.metrics._answer_relevance import AnswerRelevancy

from shared.core.vector_store import get_embeddings, get_llm

METRIC_NAMES = ('context_precision', 'context_recall', 'faithfulness', 'answer_relevancy')


# 실제 질문·검색 문맥·생성 답변·기준 답변의 RAGAS 입력 구성 및 점수 검증
# run_ragas_metrics 처리
def run_ragas_metrics(collected_samples: list[dict]) -> list[dict]:
    if not collected_samples:
        return []
    dataset = EvaluationDataset.from_list([
        {
            'user_input': s['question'],
            'retrieved_contexts': s['contexts'],
            'response': s['answer'],
            'reference': s['ground_truth'],
        }
        for s in collected_samples
    ])
    llm = LangchainLLMWrapper(get_llm(), bypass_temperature=True)
    embeddings = LangchainEmbeddingsWrapper(get_embeddings())
    metrics = [ContextPrecision(llm=llm), ContextRecall(llm=llm),
               Faithfulness(llm=llm), AnswerRelevancy(llm=llm, embeddings=embeddings)]
    frame = evaluate(dataset=dataset, metrics=metrics, raise_exceptions=True).to_pandas()
    results = []
    for index, sample in enumerate(collected_samples):
        scores = {}
        for name in METRIC_NAMES:
            value = float(frame.iloc[index][name])
            if not math.isfinite(value):
                raise ValueError(f'평가 점수 산출 실패: {sample["question_id"]} / {name}')
            scores[name] = round(value, 4)
        results.append({**sample, **scores})
    return results
