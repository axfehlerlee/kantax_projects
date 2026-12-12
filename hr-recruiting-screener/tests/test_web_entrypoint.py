from tests.test_api import approve
import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.agents.demo_runner import (
    SALARY_CONDITION,
    SALARY_MISSING_CONDITION,
)
from hr_screener.adapters.http.api import create_app
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.domain import review as domain_review
from hr_screener.domain.salary import SalaryStatus
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.config import load_json

from hr_screener.infrastructure.entrypoints.web import (
    DEFAULT_DEMO_KEYS,
    DEMO_CASES,
    build_web_app,
    _make_application_loader,
)
from hr_screener.infrastructure.entrypoints import web
from hr_screener.infrastructure.files.local_source import LocalDocumentSource
from hr_screener.infrastructure.files.pdf_reader import extract_pages
from hr_screener.infrastructure.graph.workflow import build_graph

DEMO_HDR = {"X-API-Key": DEFAULT_DEMO_KEYS["kant-hr"]}


@pytest.mark.parametrize("participant", ["codex", "gemini"])
@pytest.mark.parametrize("short_tenure", [False, True], ids=["stable", "short_tenure"])
@pytest.mark.parametrize(
    "salary_status, stance, condition",
    [
        ("부합", "approve", None),
        ("초과", "conditional", SALARY_CONDITION),
        ("입력 부족", "conditional", SALARY_MISSING_CONDITION),
        (
            SalaryStatus.LOOKUP_FAILED.value,
            "conditional",
            SalaryStatus.LOOKUP_FAILED.value,
        ),
        ("unexpected-status", "conditional", SalaryStatus.LOOKUP_FAILED.value),
        (None, "conditional", SalaryStatus.LOOKUP_FAILED.value),
    ],
)
def test_demo_hr_uses_salary_result_and_preserves_conditions(
    participant, short_tenure, salary_status, stance, condition
):
    candidate = load_json(web.FIXTURES_DIR / "candidate_pass.json")
    if short_tenure:
        candidate["resume_facts"][1]["statement"] = "최근 3년간 4개 회사를 단기 이직"
    rubrics = load_json(web.FIXTURES_DIR / "role_rubrics.json")
    provider = web.make_agent_provider(rubrics)
    salary_check = {"cap": 50_000_000 if salary_status == "초과" else 60_000_000}
    if salary_status is not None:
        salary_check["status"] = salary_status
    facts = {
        "target_role": candidate["target_role"],
        "facts": [{**fact, "status": "초과"} for fact in candidate["resume_facts"]],
        "salary_check": salary_check,
    }

    opinion = provider.opinion("hr", participant, 1, facts)
    assert opinion["status"] == "ok"
    assert opinion["stance"] == ("conditional" if short_tenure else stance)
    expected_conditions = [condition] if condition else []
    if short_tenure:
        expected_conditions.append("최근 3년간 잦은 단기 이직 사유 및 근속 계획 확인")
        assert opinion["checked_items"]["H2"] == "warn"
        assert opinion["checked_items"]["H3"] == "unknown"
        assert "단기 이직" in opinion["reason"]
        assert any("단기 이직" in note for note in opinion["special_notes"])
    assert opinion["conditions"] == expected_conditions
    assert "6,000" not in opinion["reason"]
    assert "mid" not in opinion["reason"]
    if salary_status not in ("부합", "초과"):
        assert opinion["checked_items"]["H1"] == "unknown"
        assert condition in opinion["special_notes"]
    if expected_conditions:
        response = provider.response("hr", participant, 2, opinion, [])
        assert response["status"] == "ok"
        assert response["stance"] == "conditional"
        assert response["conditions"] == expected_conditions


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("short_tenure", [False, True], ids=["stable", "short_tenure"])
@pytest.mark.parametrize(
    "salary_status, condition",
    [
        ("입력 부족", SALARY_MISSING_CONDITION),
        (SalaryStatus.LOOKUP_FAILED.value, SalaryStatus.LOOKUP_FAILED.value),
    ],
)
def test_demo_graph_keeps_unconfirmed_salary_in_final_card(
    use_async, short_tenure, salary_status, condition
):
    candidate = load_json(web.FIXTURES_DIR / "candidate_pass.json")
    if short_tenure:
        candidate["resume_facts"][1]["statement"] = "최근 3년간 4개 회사를 단기 이직"
    if salary_status == "입력 부족":
        candidate["expected_salary"] = None
    bands = load_json(web.FIXTURES_DIR / "salary_bands.json")
    rubrics = load_json(web.FIXTURES_DIR / "role_rubrics.json")
    graph = build_graph(
        candidate,
        bands,
        salary_lookup=lambda *_: {"status": salary_status, "cap": None},
        agent_provider=web.make_agent_provider(rubrics),
    )
    initial = make_initial_state(candidate)
    result = asyncio.run(graph.ainvoke(initial)) if use_async else graph.invoke(initial)
    card = result["card"]
    assert result["final_decision"] == "조건부합격"
    assert card["salary_check"]["status"] == salary_status
    assert card["vote_summary"]["hr"] == {
        "approve": 0,
        "conditional": 2,
        "reject": 0,
        "failed": 0,
    }
    for opinion in card["hr_review"]["opinions"]:
        assert opinion["checked_items"]["H1"] == "unknown"
        assert condition in opinion["conditions"]
    assert condition in card["decision"]["decision_reason"]
    assert condition in card["interview_questions"][1]
    assert any(note["category"] == "salary" for note in card["special_notes"])
    if short_tenure:
        career_condition = "최근 3년간 잦은 단기 이직 사유 및 근속 계획 확인"
        for opinion in card["hr_review"]["opinions"]:
            assert opinion["checked_items"]["H2"] == "warn"
            assert career_condition in opinion["conditions"]
        assert career_condition in card["decision"]["decision_reason"]
        assert career_condition in card["interview_questions"][1]


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("configured", [False, True], ids=["local", "mcp"])
def test_web_graph_uses_configured_salary_lookup(
    use_async, configured, tmp_path, monkeypatch
):
    monkeypatch.setattr(web, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("HR_SCREENER_EVALUATOR", "demo")
    monkeypatch.setenv("HR_SCREENER_DOCUMENT_SOURCE", "local")
    url = "http://127.0.0.1:8765/mcp"
    if configured:
        monkeypatch.setenv("HR_SCREENER_SALARY_MCP_URL", url)
    else:
        monkeypatch.delenv("HR_SCREENER_SALARY_MCP_URL", raising=False)
    app_arguments = {}
    created = []
    queries = []

    def lookup(role, years, salary):
        queries.append((role, years, salary))
        return {"status": "부합", "cap": 99_000_000}

    def make_lookup(server_url):
        created.append(server_url)
        return lookup

    monkeypatch.setattr(web, "make_sync_salary_lookup", make_lookup)
    monkeypatch.setattr(
        web, "create_app", lambda **kwargs: app_arguments.update(kwargs)
    )
    if use_async:
        web.build_async_web_app(database_url="", api_keys=DEFAULT_DEMO_KEYS)
    else:
        web.build_web_app(seed_demo=False, api_keys=DEFAULT_DEMO_KEYS)
    assert created == ([url] if configured else [])
    assert queries == []
    monkeypatch.setenv("HR_SCREENER_SALARY_MCP_URL", "http://127.0.0.1:1/mcp")

    candidate = load_json(web.FIXTURES_DIR / "candidate_backend.json")
    graph = app_arguments["graph_factory"](candidate)
    assert queries == []
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    initial = make_initial_state(candidate)
    result = (
        asyncio.run(graph.ainvoke(initial, config))
        if use_async
        else graph.invoke(initial, config)
    )
    check = result["resume_facts"]["salary_check"]
    if configured:
        assert created == [url]
        assert queries == [
            (
                candidate["target_role"],
                candidate["years_of_exp"],
                candidate["expected_salary"],
            )
        ]
        assert check["status"] == "부합"
        assert check["cap"] == 99_000_000
    else:
        assert created == queries == []
        assert check["status"] == "초과"
        assert check["cap"] == 60_000_000


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize(
    "existing_environment", [False, True], ids=["env-file", "existing-env"]
)
def test_web_settings_are_loaded_before_evaluator(
    use_async, existing_environment, tmp_path, monkeypatch
):
    (tmp_path / ".env").write_text(
        "HR_SCREENER_EVALUATOR=demo\n"
        "HR_SCREENER_API_KEYS=fixture:file-key\n"
        "HR_SCREENER_DATABASE_URL=from-file\n",
        encoding="utf-8",
    )
    for key in (
        "HR_SCREENER_EVALUATOR",
        "HR_SCREENER_API_KEYS",
        "HR_SCREENER_DATABASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)
    if existing_environment:
        monkeypatch.setenv("HR_SCREENER_API_KEYS", "fixture:env-key")
        monkeypatch.setenv("HR_SCREENER_DATABASE_URL", "from-env")
    monkeypatch.setenv("HR_SCREENER_DOCUMENT_SOURCE", "local")
    monkeypatch.setattr(web, "PROJECT_ROOT", tmp_path)
    original_evaluator = web.create_evaluator
    seen = []
    app_arguments = {}
    db_arguments = []

    def evaluator_after_settings():
        assert os.environ["HR_SCREENER_EVALUATOR"] == "demo"
        seen.append(True)
        return original_evaluator()

    def capture_app(**kwargs):
        app_arguments.update(kwargs)

    def capture_lifespan(database_url, runtime):
        db_arguments.append(database_url)

    monkeypatch.setattr(web, "create_evaluator", evaluator_after_settings)
    monkeypatch.setattr(web, "create_app", capture_app)
    monkeypatch.setattr(web, "create_async_lifespan", capture_lifespan)
    if use_async:
        web.build_async_web_app()
        assert db_arguments == ["from-env" if existing_environment else "from-file"]
    else:
        web.build_web_app(seed_demo=False)
    assert seen == [True]
    assert app_arguments["api_keys"] == {
        "fixture": "env-key" if existing_environment else "file-key"
    }


@pytest.mark.parametrize("database_url", ["", "explicit-db"])
def test_explicit_web_settings_override_env_file(database_url, tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(
        "HR_SCREENER_API_KEYS=fixture:file-key\nHR_SCREENER_DATABASE_URL=from-file\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(web, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("HR_SCREENER_EVALUATOR", "demo")
    monkeypatch.setenv("HR_SCREENER_DOCUMENT_SOURCE", "local")
    db_arguments = []
    app_arguments = {}
    monkeypatch.setattr(
        web, "create_app", lambda **kwargs: app_arguments.update(kwargs)
    )
    monkeypatch.setattr(
        web, "create_async_lifespan", lambda url, runtime: db_arguments.append(url)
    )
    web.build_async_web_app(
        database_url=database_url, api_keys={"explicit": "explicit-key"}
    )
    assert db_arguments == [database_url]
    assert app_arguments["api_keys"] == {"explicit": "explicit-key"}


def test_build_web_app_seeds_three_scenarios_and_filters_finalists():
    client = TestClient(build_web_app())
    s1_id = DEMO_CASES[0][1]
    s2_id = DEMO_CASES[1][1]
    s3_id = DEMO_CASES[2][1]

    # 전체 목록: 3명 모두 노출
    all_page = client.get("/ops?scope=all", headers=DEMO_HDR)
    assert all_page.status_code == 200
    for name in ("김가상", "이합의", "박필터"):
        assert name in all_page.text

    assert s1_id not in client.get("/", headers=DEMO_HDR).text
    approve(client, s1_id, DEMO_HDR)
    approve(client, s2_id, DEMO_HDR)

    # 최종 대면 면접 대상: 김가상(조건부합격)·이합의(합격)만 노출, 박필터(불합격) 제외
    finalists = client.get("/", headers=DEMO_HDR).text
    assert "김가상" in finalists and "이합의" in finalists
    assert "박필터" not in finalists

    # 서류 탈락 탭: 박필터만 노출
    rejected = client.get("/ops?scope=rejected", headers=DEMO_HDR).text
    assert "박필터" in rejected
    assert "김가상" not in rejected and "이합의" not in rejected

    # S1 김가상 브리핑: 조정안 수용으로 합의 도달, 조건부합격 + 처우 초과 특이사항 + 점수 표시
    s1 = client.get(f"/view/{s1_id}", headers=DEMO_HDR).text
    assert "조건 확인 후 면접 진행" in s1
    assert "희망 연봉이 사내 밴드 상한 초과" in s1
    assert "동시 충돌 재시도 전략" in s1

    # S2 이합의 브리핑: 즉시 합격, 특이사항 없음
    s2 = client.get(f"/view/{s2_id}", headers=DEMO_HDR).text
    assert "서류 심사 의견: 면접 진행 권고" in s2
    assert "기록된 특이사항이 없습니다" in s2

    # S3 박필터 브리핑: 실무 과반 반대로 불합격 + 근거 미확인·단기 이직 특이사항
    assert client.get(f"/view/{s3_id}", headers=DEMO_HDR).status_code == 403
    s3 = client.get(f"/ops/view/{s3_id}", headers=DEMO_HDR).text
    assert "서류 심사 의견: 대면 면접 대상 아님" in s3
    assert "대면 면접 대상 아님" in s3
    assert "원문 근거 미확인" in s3
    assert "단기 이직" in s3


def _ops_client():
    client = TestClient(build_web_app(seed_demo=False))
    client.post("/login", data={"api_key": "demo-key"})
    return client


def _wait_until(predicate, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.05)
    raise AssertionError("제한 시간 안에 기대 상태에 도달하지 않음")


def _wait_for_result(client, location):
    def completed_page():
        page = client.get(location)
        assert page.status_code == 200
        return page.text if "심사 진행 중" not in page.text else None

    return _wait_until(completed_page)


def test_ops_form_starts_a_screening_and_shows_the_result():
    client = _ops_client()
    ops = client.get("/ops").text
    assert 'action="/ops/screen"' in ops
    assert "candidate_backend.json" in ops and "resume_backend.pdf" in ops

    response = client.post(
        "/ops/screen",
        data={
            "application_file": "candidate_backend.json",
            "resume_file": "resume_backend.pdf",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/ops/view/")
    assert "맞춤 질문 3개" in _wait_for_result(client, response.headers["location"])


@pytest.mark.parametrize(
    "application, resume, status",
    [
        ("없는파일.json", "resume_backend.pdf", 404),
        ("candidate_backend.json", "../pyproject.toml", 404),
    ],
)
def test_ops_form_reports_bad_input_on_the_same_page(application, resume, status):
    client = _ops_client()
    response = client.post(
        "/ops/screen",
        data={"application_file": application, "resume_file": resume},
    )
    assert response.status_code == status
    assert "문서를 찾을 수 없음" in response.text and "새 심사 요청" in response.text


def test_ops_form_requires_login():
    client = TestClient(build_web_app(seed_demo=False))
    data = {"application_file": "candidate_backend.json", "resume_file": "x.pdf"}
    assert client.post("/ops/screen", data=data).status_code == 401
    assert 'action="/ops/screen"' not in client.get("/ops").text


def test_ops_form_works_on_the_async_app():
    from langgraph.checkpoint.memory import InMemorySaver

    from hr_screener.adapters.http.api import create_app
    from hr_screener.adapters.memory.run_store import MemoryRunStore
    from hr_screener.infrastructure.config import load_json
    from hr_screener.infrastructure.files.local_source import LocalDocumentSource
    from hr_screener.infrastructure.files.ocr import create_pdf_extractor
    from hr_screener.infrastructure.graph.workflow import build_graph

    fixtures = Path(__file__).parent.parent / "fixtures"
    bands = load_json(fixtures / "salary_bands.json")
    saver = InMemorySaver()
    app = create_app(
        store=MemoryRunStore(),
        graph_factory=lambda candidate: build_graph(
            candidate, bands, checkpointer=saver
        ),
        document_source=LocalDocumentSource(fixtures),
        pdf_extractor=create_pdf_extractor(),
        api_keys={"o": "demo-key"},
        application_loader=lambda name: load_json(fixtures / name),
        use_async=True,
    )
    with TestClient(app) as client:
        client.post("/login", data={"api_key": "demo-key"})
        response = client.post(
            "/ops/screen",
            data={
                "application_file": "candidate_backend.json",
                "resume_file": "resume_backend.pdf",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        page = _wait_for_result(client, response.headers["location"])
    assert "맞춤 질문 3개" in page


FIXTURES = Path(__file__).parent.parent / "fixtures"
FORM_DATA = {
    "application_file": "candidate_backend.json",
    "resume_file": "resume_backend.pdf",
}


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def form_mode(request):
    return request.param


def _form_app(use_async, factory=None, timeout_seconds=120):
    bands = load_json(FIXTURES / "salary_bands.json")
    saver = InMemorySaver()
    store = MemoryRunStore()
    app = create_app(
        store=store,
        graph_factory=factory
        or (lambda candidate: build_graph(candidate, bands, checkpointer=saver)),
        document_source=LocalDocumentSource(FIXTURES),
        pdf_extractor=extract_pages,
        api_keys={"owner": "fixture-key", "other": "other-key"},
        application_loader=_make_application_loader(FIXTURES),
        timeout_seconds=timeout_seconds,
        use_async=use_async,
    )
    return app, store


@pytest.mark.parametrize(
    "headers",
    [
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
        {"Origin": "https://outside.invalid"},
        {"Origin": "http://testserver:8001"},
        {"Referer": "https://outside.invalid/form"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "same-origin", "Origin": "https://outside.invalid"},
    ],
)
def test_form_rejects_foreign_origin_before_ingestion(form_mode, headers):
    calls = []
    app, store = _form_app(form_mode, factory=lambda candidate: calls.append(candidate))
    with TestClient(app) as client:
        client.post("/login", data={"api_key": "fixture-key"})
        response = client.post("/ops/screen", data=FORM_DATA, headers=headers)
    assert response.status_code == 403
    assert store.list_runs("owner") == []
    assert calls == []


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Sec-Fetch-Site": "same-origin"},
        {"Sec-Fetch-Site": "none"},
        {"Origin": "http://testserver"},
        {"Origin": "http://testserver:80"},
        {"Referer": "http://testserver/ops"},
    ],
)
def test_form_accepts_same_origin_and_headerless_requests(form_mode, headers):
    app, store = _form_app(form_mode)
    with TestClient(app) as client:
        client.post("/login", data={"api_key": "fixture-key"})
        response = client.post(
            "/ops/screen", data=FORM_DATA, headers=headers, follow_redirects=False
        )
        assert response.status_code == 303
        assert "맞춤 질문 3개" in _wait_for_result(client, response.headers["location"])
    assert len(store.list_runs("owner")) == 1


@pytest.mark.parametrize("field", ["application_file", "resume_file"])
def test_form_explains_blank_input_without_creating_run(form_mode, field):
    app, store = _form_app(form_mode)
    with TestClient(app) as client:
        response = client.post(
            "/ops/screen",
            data={**FORM_DATA, field: "   "},
            headers={"X-API-Key": "fixture-key"},
        )
    assert response.status_code == 422
    assert "지원서·이력서 파일 이름을 입력해 주세요" in response.text
    assert "문서를 찾을 수 없음" not in response.text
    assert store.list_runs("owner") == []


def test_form_start_failure_records_stage_and_safe_log(form_mode, caplog):
    def broken_factory(candidate):
        raise RuntimeError("synthetic-private-detail")

    app, store = _form_app(form_mode, factory=broken_factory)
    with TestClient(app) as client, caplog.at_level(logging.ERROR):
        response = client.post(
            "/ops/screen", data=FORM_DATA, headers={"X-API-Key": "fixture-key"}
        )
    assert response.status_code == 500
    assert "심사를 시작하지 못함" in response.text
    (row,) = store.list_runs("owner")
    assert (row["status"], row["current_stage"], row["last_error"]) == (
        "failed",
        "start",
        "RuntimeError",
    )
    assert row["thread_id"] in caplog.text
    assert "screening_start_failed" in caplog.text
    assert "synthetic-private-detail" not in caplog.text + response.text


def test_background_failure_is_logged_and_explained(form_mode, monkeypatch, caplog):
    def broken_questions(state):
        raise RuntimeError("synthetic-private-detail")

    monkeypatch.setattr(domain_review, "generate_interview_questions", broken_questions)
    app, store = _form_app(form_mode)
    with TestClient(app) as client, caplog.at_level(logging.ERROR):
        client.post("/login", data={"api_key": "fixture-key"})
        response = client.post("/ops/screen", data=FORM_DATA, follow_redirects=False)
        assert response.status_code == 303
        page = _wait_for_result(client, response.headers["location"])
        _wait_until(lambda: "screening_failed" in caplog.text)
    (row,) = store.list_runs("owner")
    assert row["status"] == "failed"
    assert row["thread_id"] in caplog.text and "RuntimeError" in caplog.text
    assert "synthetic-private-detail" not in caplog.text + page
    assert "심사 ID와 함께 운영자에게 알려 주세요" in page
    assert "서버 로그를 확인" not in page


@pytest.mark.parametrize(
    "status, age, timeout, refresh",
    [
        ("pending", 10, 120, True),
        ("running", 10, 120, True),
        ("pending", 240, 120, False),
        ("running", 240, 120, False),
        ("running", 240, 500, True),
        ("failed", 10, 120, False),
    ],
)
def test_ops_view_refresh_stops_for_stale_or_failed_run(
    form_mode, status, age, timeout, refresh
):
    app, store = _form_app(form_mode, timeout_seconds=timeout)
    tid = str(uuid.uuid4())
    store.claim(tid, "owner", "synthetic-input")
    store.save(tid, status, "peer_review")
    store.rows[tid]["updated_at"] = datetime.now(timezone.utc) - timedelta(seconds=age)
    with TestClient(app) as client:
        response = client.get(f"/ops/view/{tid}", headers={"X-API-Key": "fixture-key"})
    assert response.status_code == 200
    assert ("location.reload()" in response.text) is refresh
    if not refresh and status != "failed":
        assert "자동 새로 고침을 중단" in response.text
        assert store.load(tid)["status"] == status


def test_ops_view_hides_other_owners_run(form_mode):
    app, store = _form_app(form_mode)
    tid = str(uuid.uuid4())
    store.claim(tid, "owner", "synthetic-input")
    with TestClient(app) as client:
        response = client.get(f"/ops/view/{tid}", headers={"X-API-Key": "other-key"})
    assert response.status_code == 404
    assert tid not in response.text


def test_submit_script_blocks_duplicate_and_resets_on_history_return():
    node = shutil.which("node")
    if node is None:
        pytest.skip("JavaScript 실행기 미설치")
    with _ops_client() as client:
        html = client.get("/ops").text
    (script,) = [
        s
        for s in re.findall(r"<script>(.*?)</script>", html, re.S)
        if "screeningForm" in s
    ]
    harness = """
const assert = require('node:assert/strict');
const vm = require('node:vm');
const events = {};
const button = {disabled: false};
const form = {dataset: {}, querySelector: () => button,
    addEventListener: (name, callback) => {events[name] = callback;}};
const window = {addEventListener: (name, callback) => {events[name] = callback;}};
vm.runInNewContext(SCRIPT, {document: {getElementById: () => form}, window});
let blocked = 0;
const event = {preventDefault: () => {blocked++;}};
events.submit(event);
assert.equal(button.disabled, true);
assert.equal(blocked, 0);
events.submit(event);
assert.equal(blocked, 1);
events.pageshow();
assert.equal(button.disabled, false);
events.submit(event);
assert.equal(blocked, 1);
assert.equal(button.disabled, true);
""".replace("SCRIPT", json.dumps(script))
    result = subprocess.run(
        [node], input=harness, text=True, capture_output=True, timeout=10
    )
    assert result.returncode == 0, result.stderr
