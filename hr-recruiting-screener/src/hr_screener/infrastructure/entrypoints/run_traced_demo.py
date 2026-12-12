import json
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application.ingestion import ingest_candidate
from hr_screener.application.screening import run_screening
from hr_screener.infrastructure.clients.langfuse_prompt_store import LangfusePromptStore
from hr_screener.infrastructure.clients.langfuse_tracer import (
    LangfuseTracer,
    create_langfuse_client,
)
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.entrypoints.web import FIXTURES_DIR, make_agent_provider
from hr_screener.infrastructure.files.local_source import LocalDocumentSource
from hr_screener.infrastructure.files.pdf_reader import extract_pages
from hr_screener.infrastructure.graph.workflow import build_graph


# 트레이스 자가 감사: Langfuse v5 observations/scores API로 생성된 트레이스를 되읽어 점검
def audit_trace(
    lf_client: Any, trace_id: str, wait_seconds: float = 10.0
) -> dict[str, Any]:
    deadline = time.time() + wait_seconds
    obs_list: list[Any] = []
    score_list: list[Any] = []

    while time.time() < deadline:
        obs_resp = lf_client.api.observations.get_many(
            trace_id=trace_id,
            fields="core,basic,io,model,prompt,metadata,usage,trace_context",
            limit=100,
        )
        obs_list = list(getattr(obs_resp, "data", None) or [])
        scores_resp = lf_client.api.scores.get_many(trace_id=trace_id, limit=50)
        score_list = list(getattr(scores_resp, "data", None) or [])
        if obs_list and score_list:
            break
        time.sleep(0.6)

    raw_text = json.dumps(
        [o.model_dump(mode="json") for o in obs_list], ensure_ascii=False
    )
    leaked_pii = "sample.candidate@kant.test" in raw_text or "010-9876-5432" in raw_text

    by_id = {o.id: o for o in obs_list}
    obs_summary = []
    for o in obs_list:
        parent = by_id.get(o.parent_observation_id) if o.parent_observation_id else None
        obs_summary.append(
            {
                "name": o.name,
                "type": o.type,
                "parent": parent.name if parent else None,
                "model": o.model,
                "prompt_name": getattr(o, "prompt_name", None),
                "prompt_version": getattr(o, "prompt_version", None),
                "level": o.level,
                "has_input": o.input is not None,
                "has_output": o.output is not None,
            }
        )

    root = next((o for o in obs_list if o.parent_observation_id is None), None)
    scores_summary = [
        {
            "name": s.name,
            "value": s.value,
            "string_value": getattr(s, "string_value", None),
            "data_type": getattr(s, "data_type", None),
        }
        for s in score_list
    ]
    return {
        "observation_count": len(obs_summary),
        "observations": obs_summary,
        "scores": scores_summary,
        "leaked_pii": leaked_pii,
        "root_name": root.name if root else None,
        "root_type": root.type if root else None,
        "root_has_io": bool(
            root and root.input is not None and root.output is not None
        ),
        "session_id": getattr(root, "session_id", None) if root else None,
        "user_id": getattr(root, "user_id", None) if root else None,
        "tags": getattr(root, "tags", None) if root else None,
    }


# 실트레이스 실행 및 자가 감사: Langfuse에 S1 심사를 전송하고 API로 되읽어 품질 점검
def run_and_audit(
    fixtures_dir: Path = FIXTURES_DIR,
    owner: str = "kant-hr",
) -> dict[str, Any]:
    lf_client, lf_public_key = create_langfuse_client()
    prompt_store = LangfusePromptStore(lf_client)
    tracer = LangfuseTracer(lf_client, lf_public_key)

    bands = load_json(fixtures_dir / "salary_bands.json")
    rubrics = load_json(fixtures_dir / "role_rubrics.json")
    application = load_json(fixtures_dir / "candidate_backend.json")
    # 민감정보 마스킹 실검증용 합성 연락처 포함 (트레이스에 노출되지 않아야 함)
    application["resume_facts"][0][
        "statement"
    ] = "좌석 예약 API를 구현했다 (문의: sample.candidate@kant.test / 010-9876-5432)"

    doc_source = LocalDocumentSource(fixtures_dir)
    candidate = ingest_candidate(
        application, doc_source, "resume_backend.pdf", extract_pages
    )
    provider = make_agent_provider(
        rubrics, "backend", prompt_store=prompt_store, tracer=tracer
    )
    graph = build_graph(
        candidate,
        bands,
        checkpointer=InMemorySaver(),
        agent_provider=provider,
        tracer=tracer,
    )

    thread_id = str(uuid.uuid4())
    store = MemoryRunStore()
    store.claim(thread_id, owner, "live-trace-audit", "backend")

    captured_trace_id: dict[str, str | None] = {"id": None}
    orig_trace_screening = tracer.trace_screening

    @contextmanager
    def capture_wrapper(*args, **kwargs):
        with orig_trace_screening(*args, **kwargs) as handle:
            captured_trace_id["id"] = handle.trace_id
            yield handle

    tracer.trace_screening = capture_wrapper  # type: ignore[method-assign]
    card = run_screening(graph, candidate, thread_id, store, tracer=tracer, owner=owner)
    tracer.flush()

    trace_id = captured_trace_id["id"]
    trace_url = tracer.get_trace_url(trace_id)
    audit = audit_trace(lf_client, trace_id) if trace_id else {}
    return {
        "thread_id": thread_id,
        "trace_id": trace_id,
        "trace_url": trace_url,
        "final_decision": card["decision"]["final_decision"],
        **audit,
    }


def main() -> None:
    report = run_and_audit()
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
