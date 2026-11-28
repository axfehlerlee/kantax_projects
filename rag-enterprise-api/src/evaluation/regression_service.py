# 평가 5 | 지표 평균 집계 및 파이프라인 회귀 비교
from shared.core.exceptions import SharedException
from src.evaluation.dataset_builder import collect_pipeline_outputs
from src.evaluation.failure_analyzer import diagnose_sample_failure
from src.evaluation.metrics_runner import run_ragas_metrics

# 지표별 평균 점수 집계
def _summarize_averages(results: list[dict]) -> dict[str, float]:
    if not results:
        raise SharedException(
            message="채점 결과가 없어 평가 지표를 계산할 수 없습니다.",
            status_code=500,
            error_code="EMPTY_EVALUATION_RESULTS",
        )
    count = len(results)
    return {
        "context_precision": round(sum(r["context_precision"] for r in results) / count, 4),
        "context_recall": round(sum(r["context_recall"] for r in results) / count, 4),
        "faithfulness": round(sum(r["faithfulness"] for r in results) / count, 4),
        "answer_relevancy": round(sum(r["answer_relevancy"] for r in results) / count, 4),
    }

# 단일 파이프라인 평가·실패 진단
def evaluate_single_pipeline(pipeline_mode: str, threshold: float = 0.7) -> dict:
    samples = collect_pipeline_outputs(pipeline_mode=pipeline_mode)
    scored = run_ragas_metrics(samples)
    diagnosed = [diagnose_sample_failure(s, threshold=threshold).model_dump() for s in scored]

    return {
        "pipeline_mode": pipeline_mode,
        "average_metrics": _summarize_averages(scored),
        "sample_details": diagnosed,
    }

# 동일 평가셋 기반 기본·개선 파이프라인 점수 비교
def run_regression_comparison(top_k: int = 3) -> dict:
    base_samples = collect_pipeline_outputs("vector_only", top_k=top_k)
    hybrid_samples = collect_pipeline_outputs("hybrid_rerank", top_k=top_k)

    base_scored = run_ragas_metrics(base_samples)
    hybrid_scored = run_ragas_metrics(hybrid_samples)

    base_avg = _summarize_averages(base_scored)
    hybrid_avg = _summarize_averages(hybrid_scored)

    improvement_delta = {
        metric: round(hybrid_avg[metric] - base_avg[metric], 4)
        for metric in base_avg
    }

    return {
        "baseline_vector_only": base_avg,
        "improved_hybrid_rerank": hybrid_avg,
        "improvement_delta": improvement_delta,
        "regression_passed": all(delta >= -0.02 for delta in improvement_delta.values()),
    }
