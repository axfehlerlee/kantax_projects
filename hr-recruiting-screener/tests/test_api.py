import asyncio
import threading
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.application.screening import arun_screening
from hr_screener.adapters.http.api import create_app, parse_api_keys
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.domain.errors import DocumentFetchError
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.files.local_source import LocalDocumentSource
from hr_screener.infrastructure.files.pdf_reader import extract_pages
from hr_screener.infrastructure.graph.workflow import build_graph
from tests.test_notion import FakeNotion

FIXTURES = Path(__file__).parent.parent / "fixtures"
KEYS = {"alice": "key-alice", "bob": "key-bob"}
HDR = {"X-API-Key": "key-alice"}


def application_loader(name):
    path = (FIXTURES / name).resolve()
    if FIXTURES.resolve() not in path.parents or not path.is_file():
        raise DocumentFetchError("없음")
    return load_json(path)


def make_app(**overrides):
    bands = load_json(FIXTURES / "salary_bands.json")
    saver = InMemorySaver()
    store = overrides.pop("store", MemoryRunStore())
    notion = overrides.pop("notion", FakeNotion())
    factory = overrides.pop(
        "factory", lambda c: build_graph(c, bands, checkpointer=saver)
    )
    app = create_app(
        store,
        factory,
        LocalDocumentSource(FIXTURES),
        pdf_extractor=extract_pages,
        notion_client=notion,
        api_keys=KEYS,
        application_loader=application_loader,
        **overrides,
    )
    return TestClient(app), store, notion


def approve(client, tid, headers=HDR, version=0):
    response = client.post(
        f"/v1/candidate/{tid}/review",
        headers=headers,
        json={"action": "approve", "expected_version": version, "confirmed": True},
    )
    assert response.status_code == 200
    return response.json()


def body(tid=None, resume="resume_backend.pdf"):
    return {
        "thread_id": str(uuid.uuid4()) if tid is None else tid,
        "application_file": "candidate_backend.json",
        "resume_file": resume,
    }


def test_parse_api_keys():
    assert parse_api_keys("a:k1, b:k2,bad,:x,y:") == {"a": "k1", "b": "k2"}
    assert parse_api_keys(None) == {}


def test_screening_hash_and_evidence_use_the_same_download():
    class Source:
        calls = 0

        def fetch(self, name):
            self.calls += 1
            assert self.calls == 1
            return LocalDocumentSource(FIXTURES).fetch(name)

    source = Source()
    bands = load_json(FIXTURES / "salary_bands.json")
    app = create_app(
        MemoryRunStore(),
        lambda candidate: build_graph(candidate, bands, checkpointer=InMemorySaver()),
        source,
        pdf_extractor=extract_pages,
        api_keys=KEYS,
        application_loader=application_loader,
    )
    response = TestClient(app).post("/v1/candidate/screen", json=body(), headers=HDR)
    assert response.status_code == 200 and source.calls == 1
    card = response.json()["dossier"]
    assert (
        card["document"]["content_hash"]
        == card["facts"][0]["evidence"][0]["content_hash"]
    )


# ---------- 인증·검증 ----------


@pytest.mark.parametrize("headers", [{}, {"X-API-Key": "wrong"}])
def test_screen_requires_valid_key(headers):
    client, _, _ = make_app()
    assert (
        client.post("/v1/candidate/screen", json=body(), headers=headers).status_code
        == 401
    )
    assert (
        client.get(f"/v1/candidate/{uuid.uuid4()}/dossier", headers=headers).status_code
        == 401
    )


def test_no_configured_keys_rejects_everything():
    app = create_app(
        MemoryRunStore(), lambda c: None, LocalDocumentSource(FIXTURES), api_keys={}
    )
    assert (
        TestClient(app)
        .post("/v1/candidate/screen", json=body(), headers=HDR)
        .status_code
        == 401
    )


@pytest.mark.parametrize(
    "tid", ["not-a-uuid", "12345678-1234-1234-1234-123456789012", ""]
)
def test_invalid_thread_id_is_422(tid):
    client, _, _ = make_app()
    assert (
        client.post("/v1/candidate/screen", json=body(tid), headers=HDR).status_code
        == 422
    )
    assert (
        client.get(f"/v1/candidate/{tid or 'x'}/dossier", headers=HDR).status_code
        == 422
    )


def test_missing_fields_are_422():
    client, _, _ = make_app()
    assert (
        client.post(
            "/v1/candidate/screen", json={"thread_id": str(uuid.uuid4())}, headers=HDR
        ).status_code
        == 422
    )


def test_missing_or_escaping_files_are_404():
    client, _, _ = make_app()
    for resume in ("missing.pdf", "../pyproject.toml"):
        assert (
            client.post(
                "/v1/candidate/screen", json=body(resume=resume), headers=HDR
            ).status_code
            == 404
        )


def test_corrupt_resume_is_422_and_recorded_failed(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"junk")
    bands = load_json(FIXTURES / "salary_bands.json")
    store = MemoryRunStore()
    app = create_app(
        store,
        lambda c: build_graph(c, bands),
        LocalDocumentSource(tmp_path),
        api_keys=KEYS,
        application_loader=application_loader,
    )
    tid = str(uuid.uuid4())
    r = TestClient(app).post(
        "/v1/candidate/screen", json=body(tid, "bad.pdf"), headers=HDR
    )
    assert r.status_code == 422
    assert store.load(tid)["status"] == "failed"


# ---------- 심사 ----------


def test_screen_returns_completed_dossier():
    client, store, _ = make_app()
    tid = str(uuid.uuid4())
    r = client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "completed"
    assert data["dossier"]["decision"]["final_decision"] == "조건부합격"
    assert data["dossier"]["facts"][0]["evidence"][0]["page"] == 2
    assert store.load(tid)["owner"] == "alice"


def test_repeat_with_same_input_returns_saved_result_without_rerun():
    calls = []
    bands = load_json(FIXTURES / "salary_bands.json")
    saver = InMemorySaver()

    def factory(c):
        calls.append(1)
        return build_graph(c, bands, checkpointer=saver)

    client, _, _ = make_app(factory=factory)
    b = body()
    first = client.post("/v1/candidate/screen", json=b, headers=HDR).json()
    second = client.post("/v1/candidate/screen", json=b, headers=HDR)
    assert second.status_code == 200
    assert second.json()["dossier"] == first["dossier"]
    assert len(calls) == 1


def test_same_id_different_input_is_409():
    client, _, _ = make_app()
    tid = str(uuid.uuid4())
    assert (
        client.post("/v1/candidate/screen", json=body(tid), headers=HDR).status_code
        == 200
    )
    r = client.post(
        "/v1/candidate/screen",
        json=body(tid, "resume_with_instruction.pdf"),
        headers=HDR,
    )
    assert r.status_code == 409


def test_other_owner_cannot_see_or_reuse_id():
    client, _, _ = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    bob = {"X-API-Key": "key-bob"}
    assert client.get(f"/v1/candidate/{tid}/dossier", headers=bob).status_code == 404
    assert (
        client.post("/v1/candidate/screen", json=body(tid), headers=bob).status_code
        == 404
    )
    assert client.post(f"/v1/candidate/{tid}/publish", headers=bob).status_code == 404


def test_concurrent_same_request_runs_graph_once():
    bands = load_json(FIXTURES / "salary_bands.json")
    saver = InMemorySaver()
    calls = []
    gate = threading.Event()

    def factory(c):
        calls.append(1)
        graph = build_graph(c, bands, checkpointer=saver)
        original = graph.stream

        def slow_stream(*a, **k):
            gate.wait(2)
            return original(*a, **k)

        graph.stream = slow_stream  # type: ignore
        return graph

    client, _, _ = make_app(factory=factory)
    b = body()
    results = []

    def worker():
        results.append(
            client.post("/v1/candidate/screen", json=b, headers=HDR).status_code
        )

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    time.sleep(0.3)
    gate.set()
    for t in threads:
        t.join()
    assert len(calls) == 1
    assert sorted(results) == [200, 409, 409, 409]


def test_timeout_returns_504_and_result_arrives_later():
    bands = load_json(FIXTURES / "salary_bands.json")
    saver = InMemorySaver()

    def factory(c):
        graph = build_graph(c, bands, checkpointer=saver)
        original = graph.stream

        def slow(*a, **k):
            time.sleep(0.5)
            return original(*a, **k)

        graph.stream = slow  # type: ignore
        return graph

    client, _, _ = make_app(factory=factory, timeout_seconds=0.05)
    tid = str(uuid.uuid4())
    r = client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    assert r.status_code == 504
    assert r.json()["dossier_url"].endswith("/dossier")
    mid = client.get(f"/v1/candidate/{tid}/dossier", headers=HDR)
    assert mid.status_code in (200, 202)
    for _ in range(40):
        done = client.get(f"/v1/candidate/{tid}/dossier", headers=HDR)
        if done.status_code == 200:
            break
        time.sleep(0.1)
    assert done.json()["status"] == "completed"


def test_async_timeout_keeps_screening_running_until_done():
    bands = load_json(FIXTURES / "salary_bands.json")
    saver = InMemorySaver()

    def factory(c):
        graph = build_graph(c, bands, checkpointer=saver)
        original = graph.astream

        async def slow(*a, **k):
            await asyncio.sleep(0.3)
            async for chunk in original(*a, **k):
                yield chunk

        graph.astream = slow  # type: ignore
        return graph

    client, _, _ = make_app(factory=factory, timeout_seconds=0.05, use_async=True)
    tid = str(uuid.uuid4())
    with client:  # 요청 사이에 같은 이벤트 루프를 유지
        r = client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
        assert r.status_code == 504
        again = client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
        assert again.status_code == 409  # 아직 실행 중
        for _ in range(40):
            done = client.get(f"/v1/candidate/{tid}/dossier", headers=HDR)
            if done.status_code == 200:
                break
            time.sleep(0.1)
    assert done.json()["status"] == "completed"


def test_cancelled_async_screening_is_not_left_running():
    candidate = load_json(FIXTURES / "candidate_backend.json")
    graph = build_graph(
        candidate,
        load_json(FIXTURES / "salary_bands.json"),
        checkpointer=InMemorySaver(),
    )

    async def hang(*a, **k):
        await asyncio.sleep(10)
        yield {}

    graph.astream = hang  # type: ignore
    store, tid = MemoryRunStore(), str(uuid.uuid4())

    async def run():
        task = asyncio.create_task(arun_screening(graph, candidate, tid, store))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())
    assert store.load(tid)["status"] == "failed"


def test_graph_failure_is_500_without_internal_message_and_retry_resumes():
    bands = load_json(FIXTURES / "salary_bands.json")
    saver = InMemorySaver()
    state = {"fail": True}

    def lookup(args):
        if state["fail"]:
            raise RuntimeError("내부 비밀 오류 문구")
        return None

    def factory(c):
        graph = build_graph(c, bands, checkpointer=saver)
        original = graph.stream

        def stream(*a, **k):
            if state["fail"]:
                raise RuntimeError("내부 비밀 오류 문구")
            return original(*a, **k)

        graph.stream = stream  # type: ignore
        return graph

    client, store, _ = make_app(factory=factory)
    tid = str(uuid.uuid4())
    r = client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    assert r.status_code == 500
    assert "비밀" not in r.text
    view = client.get(f"/v1/candidate/{tid}/dossier", headers=HDR)
    assert view.json()["status"] == "failed"
    assert "비밀" not in view.text

    state["fail"] = False
    retry = client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    assert retry.status_code == 200
    assert retry.json()["status"] == "completed"


# ---------- 조회·발행 ----------


def test_dossier_unknown_id_is_404():
    client, _, _ = make_app()
    assert (
        client.get(f"/v1/candidate/{uuid.uuid4()}/dossier", headers=HDR).status_code
        == 404
    )


def test_running_dossier_is_202():
    client, store, _ = make_app()
    tid = str(uuid.uuid4())
    store.claim(tid, "alice", "h")
    store.save(tid, "running", "peer_review")
    r = client.get(f"/v1/candidate/{tid}/dossier", headers=HDR)
    assert r.status_code == 202
    assert r.json()["dossier"] is None


def test_publish_flow_and_idempotence():
    client, _, notion = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    approve(client, tid)
    first = client.post(f"/v1/candidate/{tid}/publish", headers=HDR)
    second = client.post(f"/v1/candidate/{tid}/publish", headers=HDR)
    assert first.status_code == second.status_code == 200
    assert first.json()["url"] == second.json()["url"]
    assert notion.create_calls == 1
    assert client.get(f"/v1/candidate/{tid}/dossier", headers=HDR).json()["dossier"][
        "notion_url"
    ]


def test_publish_unfinished_is_409_and_notion_failure_is_502():
    client, store, _ = make_app()
    pending = str(uuid.uuid4())
    store.claim(pending, "alice", "h")
    assert (
        client.post(f"/v1/candidate/{pending}/publish", headers=HDR).status_code == 409
    )

    client2, _, _ = make_app(notion=FakeNotion(fail_before_create=True))
    tid = str(uuid.uuid4())
    client2.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    approve(client2, tid)
    assert client2.post(f"/v1/candidate/{tid}/publish", headers=HDR).status_code == 502


# ---------- 화면 ----------


def test_login_page_then_cookie_session_lists_runs():
    client, _, _ = make_app()
    assert "API 키" in client.get("/").text
    bad = client.post("/login", data={"api_key": "nope"}, follow_redirects=False)
    assert bad.status_code == 401
    ok = client.post("/login", data={"api_key": "key-alice"}, follow_redirects=False)
    assert ok.status_code == 303
    assert "httponly" in ok.headers["set-cookie"].lower()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    approve(client, tid)
    page = client.get("/")
    assert tid in page.text and "alice" in page.text


def test_view_page_shows_card_and_escapes_html():
    client, store, _ = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    row = store.load(tid)
    row["dossier"]["facts"][0]["statement"] = "<script>alert(1)</script>"
    store.save(tid, "completed", "compose_card", dossier=row["dossier"])
    approve(client, tid)
    page = client.get(f"/view/{tid}", headers=HDR)
    assert page.status_code == 200
    assert "조건 확인 후 면접 진행" in page.text
    assert "<script>alert(1)</script>" not in page.text
    assert "&lt;script&gt;" in page.text


def test_view_requires_auth_and_ownership():
    client, _, _ = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    assert client.get(f"/view/{tid}").status_code == 401


def test_index_scope_filters_finalists_and_rejected_separately():
    client, store, _ = make_app()
    tid_cond = str(uuid.uuid4())
    tid_rej = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid_cond), headers=HDR)
    client.post("/v1/candidate/screen", json=body(tid_rej), headers=HDR)

    # 두 번째 지원자를 불합격(서류 필터링 제외)으로 전환
    row = store.load(tid_rej)
    row["dossier"]["decision"]["final_decision"] = "불합격"
    row["dossier"]["interview_eligible"] = False
    store.save(tid_rej, "completed", "compose_card", dossier=row["dossier"])

    approve(client, tid_cond)
    finalists = client.get("/", headers=HDR).text
    rejected = client.get("/ops?scope=rejected", headers=HDR).text
    assert tid_cond in finalists and tid_rej not in finalists
    assert tid_rej in rejected and tid_cond not in rejected


def test_briefing_view_renders_special_notes_votes_and_question_guides():
    client, _, _ = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    approve(client, tid)
    page = client.get(f"/view/{tid}", headers=HDR)
    assert page.status_code == 200
    assert "대면 면접 후보" in page.text
    assert "희망 연봉이 사내 밴드 상한 초과" in page.text
    assert "실무 3찬 / HR 2조건" in page.text
    assert "Q1 · 원문 사실 · 설계 검증" in page.text
    assert "Q2 · 토론 쟁점 · 특이사항 확인" in page.text
    assert "Q3 · 서류 심사 후속" in page.text
    assert (
        client.get(f"/view/{tid}", headers={"X-API-Key": "key-bob"}).status_code == 404
    )
