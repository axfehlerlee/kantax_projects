import uuid
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

import psycopg
import pytest
from langgraph.checkpoint.postgres import PostgresSaver

from hr_screener.application import workflow_nodes
from hr_screener.application.screening import run_screening
from hr_screener.domain import review as domain_review
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import build_graph
from hr_screener.infrastructure.persistence.postgres_store import PostgresRunStore

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def connect(test_database_url):
    # 독립 스키마의 저장소·체크포인터 접속 팩토리
    def open_connection():
        return psycopg.connect(test_database_url, autocommit=False, connect_timeout=3)

    return open_connection


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


@pytest.fixture
def store(connect):
    conn = connect()
    try:
        store = PostgresRunStore(conn)
        store.init_schema()
        created = []
        store.track = created.append
        yield store
    finally:
        conn.close()


def test_init_schema_is_idempotent(store):
    store.init_schema()
    store.init_schema()


def test_save_and_load_roundtrip(store):
    tid = str(uuid.uuid4())
    store.track(tid)
    store.save(tid, "running", "main_supervisor", target_role="backend")
    row = store.load(tid)
    assert row["status"] == "running"
    assert row["current_stage"] == "main_supervisor"
    assert row["target_role"] == "backend"
    assert row["dossier"] is None


def test_upsert_updates_and_keeps_existing_values(store):
    tid = str(uuid.uuid4())
    store.track(tid)
    store.save(tid, "running", "main_supervisor", target_role="backend")
    store.save(tid, "completed", "compose_card", dossier={"ok": True})
    store.save(tid, "completed", "compose_card")  # dossier 없이 저장해도 기존 값 유지
    row = store.load(tid)
    assert row["target_role"] == "backend"
    assert row["dossier"] == {"ok": True}


def test_load_missing_returns_none(store):
    assert store.load(str(uuid.uuid4())) is None


def test_run_completes_with_postgres_store_and_checkpointer(
    store, candidate, bands, connect
):
    tid = str(uuid.uuid4())
    store.track(tid)
    with connect() as saver_conn:
        saver_conn.autocommit = True
        saver = PostgresSaver(saver_conn)
        saver.setup()
        graph = build_graph(candidate, bands, checkpointer=saver)
        card = run_screening(graph, candidate, tid, store)
    row = store.load(tid)
    assert row["status"] == "completed"
    assert row["dossier"] == card


def test_resume_after_restart_uses_saved_checkpoint(
    store, candidate, bands, monkeypatch, connect
):
    # 첫 연결에서 중단, 새 연결(재시작 가정)에서 같은 심사 ID로 재개
    tid = str(uuid.uuid4())
    store.track(tid)
    calls = Counter()
    original_opinion = workflow_nodes.fake_opinion
    original_questions = domain_review.generate_interview_questions

    def counted_opinion(*args, **kwargs):
        calls["fake_opinion"] += 1
        return original_opinion(*args, **kwargs)

    def flaky_questions(state):
        calls["questions"] += 1
        if calls["questions"] == 1:
            raise RuntimeError("일시적 오류")
        return original_questions(state)

    monkeypatch.setattr(workflow_nodes, "fake_opinion", counted_opinion)
    monkeypatch.setattr(domain_review, "generate_interview_questions", flaky_questions)

    with connect() as conn1:
        conn1.autocommit = True
        saver1 = PostgresSaver(conn1)
        saver1.setup()
        graph1 = build_graph(candidate, bands, checkpointer=saver1)
        with pytest.raises(RuntimeError):
            run_screening(graph1, candidate, tid, store)
    assert store.load(tid)["status"] == "failed"

    with connect() as conn2:
        conn2.autocommit = True
        graph2 = build_graph(candidate, bands, checkpointer=PostgresSaver(conn2))
        card = run_screening(graph2, candidate, tid, store)

    assert store.load(tid)["status"] == "completed"
    assert calls["fake_opinion"] == 5  # 재개 후 평가를 다시 하지 않음
    reasons = card["reconciliation"]["reasons"]
    assert len(reasons) == len(set(reasons)) == 4


def test_claim_is_atomic_across_connections(store, connect):
    tid = str(uuid.uuid4())
    store.track(tid)
    created, row = store.claim(tid, "alice", "hash-a", "backend")
    assert created and row["status"] == "pending"
    other = connect()
    try:
        created2, row2 = PostgresRunStore(other).claim(tid, "bob", "hash-b", "backend")
    finally:
        other.close()
    assert not created2
    assert row2["owner"] == "alice" and row2["input_hash"] == "hash-a"


def test_save_keeps_owner_and_input_hash(store):
    tid = str(uuid.uuid4())
    store.track(tid)
    store.claim(tid, "alice", "hash-a")
    store.save(tid, "running", "main_supervisor")
    row = store.load(tid)
    assert (row["owner"], row["input_hash"]) == ("alice", "hash-a")


def test_list_runs_by_owner(store):
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    store.track(a)
    store.track(b)
    owner = f"owner-{uuid.uuid4()}"
    store.claim(a, owner, "h")
    store.claim(b, "someone-else", "h")
    assert [r["thread_id"] for r in store.list_runs(owner)] == [a]


def test_publication_claim_and_save(store):
    tid = str(uuid.uuid4())
    store.track(tid)
    key = f"{tid}:1"
    created, row = store.claim_publication(key, tid, 1)
    assert created and row["status"] == "pending"
    created2, _ = store.claim_publication(key, tid, 1)
    assert not created2
    store.save_publication(key, "published", "page-1", "https://notion.example/x")
    row = store.load_publication(key)
    assert (row["status"], row["page_id"], row["url"]) == (
        "published",
        "page-1",
        "https://notion.example/x",
    )


def test_init_schema_upgrades_old_table(store):
    store.conn.execute("alter table screening_runs drop column if exists owner")
    store.conn.commit()
    store.init_schema()  # 열이 없으면 다시 추가
    tid = str(uuid.uuid4())
    store.track(tid)
    assert store.claim(tid, "alice", "h")[0] is True


@pytest.mark.parametrize(
    "test_url, error",
    [
        (None, pytest.skip.Exception),
        ("dbname=application", pytest.fail.Exception),
        ("invalid-connection-setting", pytest.fail.Exception),
    ],
)
def test_database_settings_stop_before_unsafe_connection(
    test_url, error, request, monkeypatch
):
    monkeypatch.setenv("HR_SCREENER_DATABASE_URL", "dbname=application")
    monkeypatch.delenv("HR_SCREENER_TEST_DATABASE_URL", raising=False)
    if test_url is not None:
        monkeypatch.setenv("HR_SCREENER_TEST_DATABASE_URL", test_url)
    connect = Mock()
    monkeypatch.setattr(psycopg, "connect", connect)
    with pytest.raises(error):
        request.getfixturevalue("test_database_url")
    connect.assert_not_called()


def test_configured_test_database_connection_failure_is_not_skipped(
    request, monkeypatch
):
    monkeypatch.setenv("HR_SCREENER_TEST_DATABASE_URL", "dbname=screening_test")
    monkeypatch.setattr(
        psycopg,
        "connect",
        Mock(side_effect=psycopg.OperationalError("synthetic failure")),
    )
    with pytest.raises(pytest.fail.Exception, match="명시된 테스트 DB 연결 실패"):
        request.getfixturevalue("test_database_url")
