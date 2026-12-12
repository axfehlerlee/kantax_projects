import copy
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application.human_review import ReviewConflict, review_run
from hr_screener.application.publishing import publish_card
from hr_screener.domain.human_review import can_share_briefing, review_state
from hr_screener.infrastructure.persistence.postgres_store import PostgresRunStore
from tests.test_api import HDR, approve, body, make_app
from tests.test_notion import FakeNotion

VIEWER = {"X-API-Key": "synthetic-viewer"}


@pytest.fixture
def case():
    client, store, notion = make_app(interviewer_keys={"alice": "synthetic-viewer"})
    tid = str(uuid.uuid4())
    assert (
        client.post("/v1/candidate/screen", json=body(tid), headers=HDR).status_code
        == 200
    )
    return client, store, notion, tid


def test_new_and_legacy_cards_wait_for_review_on_every_public_path(case):
    client, store, notion, tid = case
    card = store.load(tid)["dossier"]
    assert review_state(card)["status"] == "pending"
    assert not can_share_briefing(card)
    assert notion.create_calls == 0
    assert publish_card(card, tid, notion, store)["status"] == "not_approved"
    assert client.post(f"/v1/candidate/{tid}/publish", headers=HDR).status_code == 409
    assert client.get(f"/v1/candidate/{tid}/dossier", headers=VIEWER).status_code == 404
    assert client.get(f"/view/{tid}", headers=VIEWER).status_code == 404
    assert tid not in client.get("/", headers=VIEWER).text
    assert tid in client.get("/ops?scope=review", headers=HDR).text
    assert "승인하고 공개" in client.get(f"/ops/view/{tid}", headers=HDR).text
    assert client.get(f"/v1/candidate/{tid}/dossier", headers=HDR).status_code == 200


def test_hold_then_approval_records_history_without_changing_ai_content(case):
    client, store, notion, tid = case
    original = copy.deepcopy(store.load(tid)["dossier"])
    held = client.post(
        f"/v1/candidate/{tid}/review",
        headers=HDR,
        json={
            "action": "hold",
            "expected_version": 0,
            "note": "프로젝트 기여 범위 원문 재확인",
        },
    )
    assert held.status_code == 200 and held.json()["review"]["status"] == "held"
    assert client.get(f"/view/{tid}", headers=VIEWER).status_code == 404
    assert notion.create_calls == 0
    result = approve(client, tid, version=1)
    assert result["review"]["status"] == "approved"
    assert [x["status"] for x in result["review"]["history"]] == ["held", "approved"]
    assert all(
        x["reviewer"] == "alice" and x["reviewed_at"]
        for x in result["review"]["history"]
    )
    card = store.load(tid)["dossier"]
    assert {
        k: v for k, v in card.items() if k not in ("human_review", "notion_url")
    } == {k: v for k, v in original.items() if k not in ("human_review", "notion_url")}
    assert client.get(f"/view/{tid}", headers=VIEWER).status_code == 200
    assert client.get(f"/v1/candidate/{tid}/dossier", headers=VIEWER).status_code == 200
    assert tid in client.get("/", headers=VIEWER).text
    assert tid not in client.get("/ops?scope=review", headers=HDR).text
    assert notion.create_calls == 1
    assert client.post(f"/v1/candidate/{tid}/publish", headers=HDR).status_code == 200
    assert notion.create_calls == 1


@pytest.mark.parametrize(
    "headers,status", [({}, 401), (VIEWER, 403), ({"X-API-Key": "key-bob"}, 404)]
)
def test_review_requires_hr_and_owner_for_json_and_form(case, headers, status):
    client, store, notion, tid = case
    for path, payload in (
        (
            f"/v1/candidate/{tid}/review",
            {"json": {"action": "approve", "expected_version": 0, "confirmed": True}},
        ),
        (
            f"/ops/review/{tid}",
            {
                "data": {
                    "action": "approve",
                    "expected_version": "0",
                    "confirmed": "true",
                }
            },
        ),
    ):
        assert client.post(path, headers=headers, **payload).status_code == status
    assert (
        not can_share_briefing(store.load(tid)["dossier"]) and notion.create_calls == 0
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"action": "approve", "expected_version": 0},
        {"action": "hold", "expected_version": 0, "note": "  "},
        {"action": "approve", "expected_version": -1, "confirmed": True},
    ],
)
def test_review_requires_explicit_confirmation_and_hold_reason(case, payload):
    client, _, notion, tid = case
    assert (
        client.post(
            f"/v1/candidate/{tid}/review", headers=HDR, json=payload
        ).status_code
        == 422
    )
    assert notion.create_calls == 0


@pytest.mark.parametrize(
    "headers", [{"Origin": "https://other.example"}, {"Sec-Fetch-Site": "cross-site"}]
)
def test_review_rejects_cross_origin_requests(case, headers):
    client, _, notion, tid = case
    assert (
        client.post(
            f"/v1/candidate/{tid}/review",
            headers={**HDR, **headers},
            json={"action": "approve", "expected_version": 0, "confirmed": True},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/ops/review/{tid}",
            headers={**HDR, **headers},
            data={"action": "hold", "expected_version": 0, "note": "보류"},
        ).status_code
        == 403
    )
    assert notion.create_calls == 0


def test_browser_form_preserves_validation_and_escapes_notes(case):
    client, _, _, tid = case
    held = client.post(
        f"/ops/review/{tid}",
        headers=HDR,
        data={
            "action": "hold",
            "expected_version": 0,
            "note": "<script>unsafe()</script>",
        },
        follow_redirects=False,
    )
    assert held.status_code == 303
    page = client.get(held.headers["location"], headers=HDR).text
    assert (
        "&lt;script&gt;unsafe()&lt;/script&gt;" in page
        and "<script>unsafe()" not in page
    )
    stale = client.post(
        f"/ops/review/{tid}",
        headers=HDR,
        data={"action": "approve", "expected_version": 0, "confirmed": True},
        follow_redirects=False,
    )
    assert stale.status_code == 303 and "review_error=409" in stale.headers["location"]


def test_approval_persists_if_notion_fails_and_retry_does_not_repeat_review(case):
    client, store, notion, tid = case
    notion.fail_before_create = True
    result = approve(client, tid)
    assert result["publication"]["status"] == "needs_check"
    saved = copy.deepcopy(store.load(tid)["dossier"]["human_review"])
    assert saved["status"] == "approved"
    notion.fail_before_create = False
    assert (
        client.post(
            f"/ops/review/{tid}/publish", headers=HDR, follow_redirects=False
        ).status_code
        == 303
    )
    assert store.load(tid)["dossier"]["notion_url"]
    assert store.load(tid)["dossier"]["human_review"] == saved
    assert (
        client.post(
            f"/v1/candidate/{tid}/review",
            headers=HDR,
            json={"action": "hold", "expected_version": 1, "note": "뒤늦은 변경"},
        ).status_code
        == 409
    )


@pytest.mark.parametrize("backend", ["memory", "postgres"])
def test_atomic_review_compare_and_swap_and_restart(case, backend, request):
    _, memory, _, tid = case
    card = memory.load(tid)["dossier"]
    if backend == "postgres":
        url = request.getfixturevalue("test_database_url")
        connection = psycopg.connect(url)
        store = PostgresRunStore(connection)
        store.init_schema()
    else:
        store = MemoryRunStore()
    try:
        store.claim(tid, "alice", "synthetic-input")
        store.save(tid, "completed", "compose_card", dossier=card)

        def hold(_):
            try:
                review_run(tid, store, "alice", "hold", 0, note="재확인 필요")
                return True
            except ReviewConflict:
                return False

        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sum(pool.map(hold, range(2))) == 1
        saved = copy.deepcopy(store.load(tid)["dossier"])
        if backend == "postgres":
            connection.close()
            connection = psycopg.connect(url)
            store = PostgresRunStore(connection)
            assert store.load(tid)["dossier"] == saved
        assert review_state(saved)["status"] == "held"
        with pytest.raises(ReviewConflict):
            review_run(tid, store, "alice", "approve", 0, confirmed=True)
        review_run(tid, store, "alice", "approve", 1, confirmed=True)
        assert can_share_briefing(store.load(tid)["dossier"])
        with pytest.raises(ReviewConflict):
            review_run(tid, store, "alice", "hold", 2, note="승인 후 변경 시도")
    finally:
        if backend == "postgres":
            connection.close()
