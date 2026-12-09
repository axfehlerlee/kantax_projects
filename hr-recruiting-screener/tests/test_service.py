import json
import uuid
from collections import Counter
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application import workflow_nodes
from hr_screener.application.screening import run_screening
from hr_screener.domain import review as domain_review
from hr_screener.domain.state import make_initial_state, validate_thread_id
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import build_graph

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


@pytest.fixture
def thread_id():
    return str(uuid.uuid4())


def _owner_module(name):
    return workflow_nodes if hasattr(workflow_nodes, name) else domain_review


def count_calls(monkeypatch, name, counter):
    target = _owner_module(name)
    original = getattr(target, name)

    def wrapper(*args, **kwargs):
        counter[name] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(target, name, wrapper)


def break_once(monkeypatch, name, counter):
    """name 노드가 첫 호출에서만 실패하도록 교체 (중단 후 재개 시나리오)"""
    target = _owner_module(name)
    original = getattr(target, name)

    def flaky(*args, **kwargs):
        counter[name] += 1
        if counter[name] == 1:
            raise RuntimeError("일시적 오류")
        return original(*args, **kwargs)

    monkeypatch.setattr(target, name, flaky)


def fresh_card(candidate, bands):
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    return run_screening(graph, candidate, str(uuid.uuid4()), MemoryRunStore())


# ---------- 심사 ID 검증 ----------


def test_valid_uuid4_is_accepted(thread_id):
    assert validate_thread_id(thread_id) == thread_id


@pytest.mark.parametrize(
    "bad",
    [
        "not-a-uuid",
        "",
        "12345",
        str(uuid.uuid1()),
        "00000000-0000-0000-0000-000000000000",
    ],
    ids=["text", "empty", "digits", "uuid1", "nil"],
)
def test_invalid_thread_id_is_rejected(bad):
    with pytest.raises(ValueError):
        validate_thread_id(bad)


# ---------- 정상 실행 ----------


def test_run_completes_and_stores_dossier(candidate, bands, thread_id):
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    card = run_screening(graph, candidate, thread_id, store)
    row = store.load(thread_id)
    assert row["status"] == "completed"
    assert row["current_stage"] == "compose_card"
    assert row["target_role"] == "backend"
    assert row["dossier"] == card
    assert card["decision"]["final_decision"] == "조건부합격"


def test_stage_history_follows_graph_order(candidate, bands, thread_id):
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    run_screening(graph, candidate, thread_id, store)
    stages = [s for _, status, s in store.history if status == "running" and s]
    assert stages[0] == "main_supervisor"
    assert stages[-1] == "compose_card"
    assert "document_screening" in stages


def test_dossier_is_json_serializable(candidate, bands, thread_id):
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    card = run_screening(graph, candidate, thread_id, store)
    assert json.loads(json.dumps(card, ensure_ascii=False)) == card


def test_completed_thread_returns_stored_result_without_rerun(
    candidate, bands, thread_id, monkeypatch
):
    calls = Counter()
    count_calls(monkeypatch, "fake_opinion", calls)
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    first = run_screening(graph, candidate, thread_id, store)
    before = calls["fake_opinion"]
    second = run_screening(graph, candidate, thread_id, store)
    assert second == first
    assert calls["fake_opinion"] == before == 5


def test_different_thread_ids_are_independent(candidate, bands):
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    run_screening(graph, candidate, a, store)
    run_screening(graph, candidate, b, store)
    assert store.load(a)["status"] == store.load(b)["status"] == "completed"


# ---------- 중단과 재개 ----------


def test_failure_is_recorded_with_stage_and_error(
    candidate, bands, thread_id, monkeypatch
):
    break_once(monkeypatch, "generate_interview_questions", Counter())
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    with pytest.raises(RuntimeError):
        run_screening(graph, candidate, thread_id, store)
    row = store.load(thread_id)
    assert row["status"] == "failed"
    assert row["current_stage"] == "generate_interview_questions"
    assert "RuntimeError" in row["last_error"]
    assert row["dossier"] is None


def test_resume_continues_from_last_successful_step(
    candidate, bands, thread_id, monkeypatch
):
    calls = Counter()
    count_calls(monkeypatch, "fake_opinion", calls)
    count_calls(monkeypatch, "fake_response", calls)
    break_once(monkeypatch, "generate_interview_questions", calls)
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())

    with pytest.raises(RuntimeError):
        run_screening(graph, candidate, thread_id, store)
    card = run_screening(graph, candidate, thread_id, store)

    assert store.load(thread_id)["status"] == "completed"
    assert calls["fake_opinion"] == 5  # 평가는 다시 호출되지 않음
    assert calls["fake_response"] == 15
    assert calls["generate_interview_questions"] == 2  # 실패 1회 + 재개 1회
    assert card["decision"]["final_decision"] == "조건부합격"


def test_resume_does_not_duplicate_accumulated_fields(
    candidate, bands, thread_id, monkeypatch
):
    break_once(monkeypatch, "generate_interview_questions", Counter())
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    with pytest.raises(RuntimeError):
        run_screening(graph, candidate, thread_id, store)
    card = run_screening(graph, candidate, thread_id, store)
    reasons = card["reconciliation"]["reasons"]
    assert len(reasons) == len(set(reasons)) == 4


def test_resumed_result_equals_uninterrupted_result(
    candidate, bands, thread_id, monkeypatch
):
    expected = fresh_card(candidate, bands)
    break_once(monkeypatch, "generate_interview_questions", Counter())
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    with pytest.raises(RuntimeError):
        run_screening(graph, candidate, thread_id, store)
    assert run_screening(graph, candidate, thread_id, store) == expected


def test_failure_in_middle_resumes_from_that_node(
    candidate, bands, thread_id, monkeypatch
):
    # 조정 단계에서 중단: 서류 검증과 첫 평가·토론은 다시 실행되지 않아야 함
    calls = Counter()
    count_calls(monkeypatch, "verify_documents", calls)
    count_calls(monkeypatch, "fake_opinion", calls)
    break_once(monkeypatch, "reconcile", calls)
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())

    with pytest.raises(RuntimeError):
        run_screening(graph, candidate, thread_id, store)
    assert store.load(thread_id)["current_stage"] == "reconcile"

    card = run_screening(graph, candidate, thread_id, store)
    assert calls["verify_documents"] == 1
    assert calls["fake_opinion"] == 5
    assert card["reconciliation"]["attempts"] == 2


def test_graph_finished_before_completion_record(candidate, bands, thread_id):
    # 그래프는 끝났지만 완료 기록 전에 프로세스가 끊긴 상황
    store = MemoryRunStore()
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    card = run_screening(graph, candidate, thread_id, store)
    store.save(thread_id, "running", "compose_card")  # 완료 기록이 사라진 상태를 재현
    assert run_screening(graph, candidate, thread_id, store) == card
    assert store.load(thread_id)["status"] == "completed"


def test_graph_without_checkpointer_still_runs(candidate, bands):
    out = build_graph(candidate, bands).invoke(make_initial_state(candidate))
    assert out["card"] is not None


# ---------- 저장소 선점·목록 ----------


def test_claim_is_atomic_and_first_owner_wins():
    store = MemoryRunStore()
    tid = str(uuid.uuid4())
    created, row = store.claim(tid, "alice", "hash-a", "backend")
    assert created and row["status"] == "pending" and row["owner"] == "alice"
    created, row = store.claim(tid, "bob", "hash-b", "backend")
    assert not created
    assert row["owner"] == "alice" and row["input_hash"] == "hash-a"


def test_save_keeps_owner_and_input_hash():
    store = MemoryRunStore()
    tid = str(uuid.uuid4())
    store.claim(tid, "alice", "hash-a")
    store.save(tid, "running", "main_supervisor")
    row = store.load(tid)
    assert (row["owner"], row["input_hash"]) == ("alice", "hash-a")


def test_list_runs_is_filtered_by_owner_and_newest_first():
    store = MemoryRunStore()
    a1, a2, b1 = (str(uuid.uuid4()) for _ in range(3))
    store.claim(a1, "alice", "h")
    store.claim(b1, "bob", "h")
    store.claim(a2, "alice", "h")
    store.save(a1, "completed")
    assert [r["thread_id"] for r in store.list_runs("alice")] == [a1, a2]
    assert [r["thread_id"] for r in store.list_runs("bob")] == [b1]
    assert store.list_runs("carol") == []
