import json
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application.publishing import (
    build_notion_payload,
    publish_card,
    publish_key,
)
from hr_screener.application.screening import publish_run, run_screening
from hr_screener.application.human_review import review_run
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import build_graph

FIXTURES = Path(__file__).parent.parent / "fixtures"


class FakeNotion:
    """발행 식별자로 중복을 확인할 수 있는 가짜 Notion (실패·응답 유실 재현용)"""

    def __init__(
        self, fail_before_create=False, lose_response=False, find_fails=False, delay=0.0
    ):
        self.pages: dict[str, dict] = {}
        self.fail_before_create = fail_before_create
        self.lose_response = lose_response
        self.find_fails = find_fails
        self.delay = delay
        self.create_calls = 0
        self._lock = threading.Lock()

    def find_page(self, key):
        if self.find_fails:
            raise ConnectionError("조회 실패")
        return self.pages.get(key)

    def create_page(self, payload):
        with self._lock:
            self.create_calls += 1
        if self.fail_before_create:
            raise ConnectionError("생성 전 연결 끊김")
        time.sleep(self.delay)
        page = {
            "page_id": f"page-{len(self.pages) + 1}",
            "url": f"https://notion.example/{payload['key']}",
        }
        self.pages[payload["key"]] = page
        if self.lose_response:
            raise TimeoutError("응답 유실")
        return page


@pytest.fixture
def completed():
    candidate = load_json(FIXTURES / "candidate_backend.json")
    bands = load_json(FIXTURES / "salary_bands.json")
    store = MemoryRunStore()
    thread_id = str(uuid.uuid4())
    store.claim(thread_id, "synthetic-hr", "synthetic-input")
    graph = build_graph(candidate, bands, checkpointer=InMemorySaver())
    run_screening(graph, candidate, thread_id, store)
    review_run(thread_id, store, "synthetic-hr", "approve", 0, confirmed=True)
    return store, thread_id, store.load(thread_id)["dossier"]


# ---------- 발행 데이터 ----------


def test_payload_properties_and_key(completed):
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    assert payload["key"] == publish_key(thread_id, 1) == f"{thread_id}:1"
    props = payload["properties"]
    assert props["심사 ID"] == thread_id
    assert props["서류 심사 의견"] == "조건 확인 후 면접 진행"
    assert "최종 판정" not in props
    assert props["면접 대상"] is True
    assert props["합의 여부"] is False
    assert props["조정 횟수"] == 2
    assert props["직무"] == "backend"


def test_payload_blocks_cover_card_sections(completed):
    _, thread_id, card = completed
    blocks = build_notion_payload(card, thread_id)["children"]
    headings = [b["text"] for b in blocks if b["type"] == "heading_2"]
    assert headings == [
        "서류 심사 결과 (채용 결정 아님)",
        "만나는 이유 · 원문 근거",
        "사람이 확인할 조건",
        "면접 질문 3개",
        "특이사항 · 면접관 브리핑",
        "확인한 사실",
        "처우 조회",
        "실무 평가",
        "HR 평가",
        "의견 조정",
        "심사 기록(내부)",
        "HR 공개 승인 (채용 결정 아님)",
    ]
    assert any("다수결 집계" in b["text"] for b in blocks)
    assert any("[HIGH]" in b["text"] for b in blocks)
    questions = [b for b in blocks if b["type"] == "numbered_list_item"]
    assert len(questions) == 3
    assert any("조건 확인 후 면접 진행" in b["text"] for b in blocks)
    assert any("잔여 이견" in b["text"] for b in blocks)


def test_payload_marks_unverified_evidence(completed):
    _, thread_id, card = completed
    card["facts"][0]["evidence"] = []
    texts = [b["text"] for b in build_notion_payload(card, thread_id)["children"]]
    assert any("근거 미확인" in t for t in texts)


def test_payload_is_json_serializable(completed):
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    assert json.loads(json.dumps(payload, ensure_ascii=False)) == payload


# ---------- 발행 흐름 ----------


def test_publish_creates_one_page_and_records_it(completed):
    store, thread_id, card = completed
    client = FakeNotion()
    result = publish_card(card, thread_id, client, store)
    assert result["status"] == "published"
    assert result["url"].endswith(f"{thread_id}:1")
    assert client.create_calls == 1
    assert store.load_publication(f"{thread_id}:1")["status"] == "published"


def test_publishing_twice_does_not_duplicate(completed):
    store, thread_id, card = completed
    client = FakeNotion()
    first = publish_card(card, thread_id, client, store)
    second = publish_card(card, thread_id, client, store)
    assert second == first
    assert client.create_calls == 1
    assert len(client.pages) == 1


def test_lost_response_is_reconciled_by_lookup(completed):
    store, thread_id, card = completed
    client = FakeNotion(lose_response=True)
    result = publish_card(card, thread_id, client, store)
    assert result["status"] == "published"
    assert len(client.pages) == 1  # 페이지는 한 번만 생성됨
    assert result["page_id"] == "page-1"


def test_failure_before_create_needs_check_then_retry_succeeds(completed):
    store, thread_id, card = completed
    broken = FakeNotion(fail_before_create=True)
    first = publish_card(card, thread_id, broken, store)
    assert first["status"] == "needs_check"
    assert first["error"] == "ConnectionError"
    assert broken.pages == {}

    healthy = FakeNotion()
    retry = publish_card(card, thread_id, healthy, store)
    assert retry["status"] == "published"
    assert len(healthy.pages) == 1


def test_lookup_failure_after_lost_response_stays_needs_check_without_duplicate(
    completed,
):
    store, thread_id, card = completed
    client = FakeNotion(lose_response=True, find_fails=True)
    result = publish_card(card, thread_id, client, store)
    assert result["status"] == "needs_check"
    assert len(client.pages) == 1

    client.find_fails = False  # 이후 조회가 복구되면 기존 페이지와 대조
    again = publish_card(card, thread_id, client, store)
    assert again["status"] == "published"
    assert client.create_calls == 1  # 재시도에서도 새로 만들지 않음


def test_recent_pending_publication_is_in_progress(completed):
    store, thread_id, card = completed
    store.claim_publication(f"{thread_id}:1", thread_id, 1)
    client = FakeNotion()
    result = publish_card(card, thread_id, client, store)
    assert result["status"] == "in_progress"
    assert client.create_calls == 0


def test_stale_pending_publication_is_retried(completed):
    store, thread_id, card = completed
    store.claim_publication(f"{thread_id}:1", thread_id, 1)
    store.pubs[f"{thread_id}:1"]["updated_at"] = datetime.now(timezone.utc) - timedelta(
        minutes=5
    )
    client = FakeNotion()
    assert publish_card(card, thread_id, client, store)["status"] == "published"


def test_concurrent_publishes_create_exactly_one_page(completed):
    store, thread_id, card = completed
    client = FakeNotion(delay=0.2)
    results = []

    def worker():
        results.append(publish_card(card, thread_id, client, store))

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert client.create_calls == 1
    assert len(client.pages) == 1
    assert sum(r["status"] == "published" for r in results) == 1
    assert all(r["status"] in ("published", "in_progress") for r in results)


def test_new_card_version_is_a_new_publication(completed):
    store, thread_id, card = completed
    client = FakeNotion()
    publish_card(card, thread_id, client, store, card_version=1)
    publish_card(card, thread_id, client, store, card_version=2)
    assert len(client.pages) == 2


# ---------- 실행 기록과 연결 ----------


def test_publish_run_writes_notion_url_into_dossier(completed):
    store, thread_id, _ = completed
    result = publish_run(thread_id, store, FakeNotion())
    assert result["status"] == "published"
    row = store.load(thread_id)
    assert row["dossier"]["notion_url"] == result["url"]
    assert row["status"] == "completed"


def test_publish_run_rejects_unfinished_or_unknown_run(completed):
    store, _, _ = completed
    with pytest.raises(ValueError):
        publish_run(str(uuid.uuid4()), store, FakeNotion())
    pending_id = str(uuid.uuid4())
    store.save(pending_id, "running", "peer_review")
    with pytest.raises(ValueError):
        publish_run(pending_id, store, FakeNotion())


def test_failed_publish_leaves_dossier_without_url(completed):
    store, thread_id, _ = completed
    result = publish_run(thread_id, store, FakeNotion(fail_before_create=True))
    assert result["status"] == "needs_check"
    assert store.load(thread_id)["dossier"]["notion_url"] is None
