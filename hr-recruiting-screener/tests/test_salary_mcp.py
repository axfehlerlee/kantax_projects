import asyncio
import json
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from mcp.server.mcpserver import MCPServer

from hr_screener.adapters.agents.demo_runner import (
    SALARY_CONDITION,
    SALARY_MISSING_CONDITION,
)
from hr_screener.adapters.mcp.salary_server import create_server
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.clients.salary_mcp_client import (
    fetch_salary_check,
    make_sync_salary_lookup,
    root_error_name,
)
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.entrypoints import web
from hr_screener.infrastructure.graph.workflow import build_graph

FIXTURES = Path(__file__).parent.parent / "fixtures"
LOOKUP_FAILED_PHRASE = "처우 확인 필요 — 사내 연봉 범위 재조회"
UNREACHABLE = "http://127.0.0.1:1/mcp"


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


@pytest.fixture
def server(bands):
    return create_server(bands)


def fetch(server, role="backend", years=3.0, salary=65_000_000, timeout=10):
    return asyncio.run(fetch_salary_check(server, role, years, salary, timeout))


# ---------- 서버 도구와 클라이언트 ----------


def test_over_cap_response(server):
    result = fetch(server)
    assert result["status"] == "초과"
    assert result["cap"] == 60_000_000
    assert result["policy_version"] == "sample-v1"
    assert (result["currency"], result["period"]) == ("KRW", "year")


def test_within_cap_response(server):
    assert fetch(server, salary=55_000_000)["status"] == "부합"


def test_boundary_equal_to_cap_is_match(server):
    assert fetch(server, salary=60_000_000)["status"] == "부합"


def test_missing_expected_salary_response(server):
    result = fetch(server, salary=None)
    assert result["status"] == "입력 부족"
    assert result["cap"] == 60_000_000


def test_unknown_role_is_lookup_failed_without_cap(server):
    result = fetch(server, role="data_engineer")
    assert result["status"] == LOOKUP_FAILED_PHRASE
    assert result["cap"] is None


def test_missing_years_is_lookup_failed(server):
    assert fetch(server, years=None)["status"] == LOOKUP_FAILED_PHRASE


@pytest.mark.parametrize(
    "years, cap",
    [(1.9, 48_000_000), (2.0, 60_000_000), (4.9, 60_000_000), (5.0, 85_000_000)],
)
def test_year_boundaries_through_mcp(server, years, cap):
    assert fetch(server, years=years)["cap"] == cap


# ---------- 실패 처리 ----------


def test_unreachable_server_becomes_lookup_failure():
    result = fetch(UNREACHABLE, timeout=5)
    assert result["status"] == LOOKUP_FAILED_PHRASE
    assert result["cap"] is None
    assert "lookup_error" in result
    assert result["lookup_error"] != "ExceptionGroup"  # 안쪽 원인 이름을 기록


def test_timeout_becomes_lookup_failure():
    slow = MCPServer("slow-salary")

    @slow.tool()
    async def check_salary_band(
        role: str, years_of_exp: float | None = None, expected_salary: int | None = None
    ) -> dict:
        await asyncio.sleep(2)
        return {"status": "부합", "cap": 1}

    result = fetch(slow, timeout=0.2)
    assert result["status"] == LOOKUP_FAILED_PHRASE
    assert result["lookup_error"] == "TimeoutError"


def test_tool_error_becomes_lookup_failure():
    broken = MCPServer("broken-salary")

    @broken.tool()
    def check_salary_band(
        role: str, years_of_exp: float | None = None, expected_salary: int | None = None
    ) -> dict:
        raise RuntimeError("서버 내부 오류")

    result = fetch(broken)
    assert result["status"] == LOOKUP_FAILED_PHRASE
    assert result["cap"] is None


def test_root_error_name_unwraps_exception_group():
    group = ExceptionGroup("g", [ConnectionRefusedError("x")])
    assert root_error_name(group) == "ConnectionRefusedError"
    assert root_error_name(ValueError("v")) == "ValueError"


# ---------- 그래프 연결 ----------


def test_graph_with_mcp_lookup_matches_local_result(candidate, bands, server):
    local = build_graph(candidate, bands).invoke(make_initial_state(candidate))
    remote = build_graph(
        candidate, bands, salary_lookup=make_sync_salary_lookup(server)
    ).invoke(make_initial_state(candidate))
    assert remote["final_decision"] == local["final_decision"] == "조건부합격"
    assert remote["resume_facts"]["salary_check"]["status"] == "초과"
    assert remote["resume_facts"]["salary_check"]["cap"] == 60_000_000
    assert remote["resume_facts"]["salary_check"]["bands_version"] == "sample-v1"
    assert remote["card"]["decision"] == local["card"]["decision"]


def test_graph_with_mcp_failure_records_lookup_failure(candidate, bands):
    lookup = make_sync_salary_lookup(UNREACHABLE, timeout=5)
    out = build_graph(candidate, bands, salary_lookup=lookup).invoke(
        make_initial_state(candidate)
    )
    check = out["resume_facts"]["salary_check"]
    assert check["status"] == LOOKUP_FAILED_PHRASE
    assert check["cap"] is None
    assert "lookup_error" in check
    assert out["final_decision"] == "조건부합격"
    assert LOOKUP_FAILED_PHRASE in out["decision_reason"]
    assert LOOKUP_FAILED_PHRASE in out["interview_questions"][1]
    assert len(out["interview_questions"]) == 3


def test_graph_without_lookup_keeps_local_behavior(candidate, bands):
    out = build_graph(candidate, bands).invoke(make_initial_state(candidate))
    assert out["resume_facts"]["salary_check"]["bands_version"] == "sample-v1"


# ---------- 실제 HTTP (로컬 루프백 포트) ----------


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_until_listening(
    port: int, proc: subprocess.Popen, seconds: float = 20
) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if proc.poll() is not None:
            return False
        with socket.socket() as s:
            s.settimeout(0.3)
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.2)
    return False


def test_real_streamable_http_roundtrip():
    port = free_port()
    code = (
        "from hr_screener.infrastructure.entrypoints.salary_mcp import main; "
        f"main(host='127.0.0.1', port={port})"
    )
    src_dir = str(
        Path(__file__).parent.parent / "src"
    )  # pytest의 pythonpath는 자식 프로세스에 전달되지 않음
    env = {**os.environ, "PYTHONPATH": src_dir}
    proc = subprocess.Popen(
        [sys.executable, "-c", code],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        env=env,
    )
    try:
        if not wait_until_listening(port, proc):
            error = (
                proc.stderr.read().decode()[-300:]
                if proc.poll() is not None
                else "응답 없음"
            )
            pytest.fail(f"MCP 서버가 시작되지 않음: {error}")
        url = f"http://127.0.0.1:{port}/mcp"
        over = fetch(url)
        assert over["status"] == "초과"
        assert over["cap"] == 60_000_000
        assert fetch(url, role="data_engineer")["status"] == LOOKUP_FAILED_PHRASE
    finally:
        proc.terminate()
        proc.wait(timeout=10)


@pytest.fixture(scope="module")
def web_salary_http_server(tmp_path_factory):
    root = tmp_path_factory.mktemp("salary-http")
    bands = load_json(FIXTURES / "salary_bands.json")
    bands["version"] = "http-integration-v1"
    bands["bands"][1]["max_salary"] = 50_000_000
    bands_path = root / "salary_bands.json"
    bands_path.write_text(json.dumps(bands), encoding="utf-8")
    port = free_port()
    code = """
import asyncio
import sys
from pathlib import Path
from hr_screener.adapters.mcp.salary_server import create_server
from hr_screener.infrastructure.config import load_json
server = create_server(load_json(Path(sys.argv[1])))
asyncio.run(server.run_streamable_http_async(host='127.0.0.1', port=int(sys.argv[2])))
"""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("HR_SCREENER_", "LANGFUSE_", "GEMINI_"))
    }
    env["PYTHONPATH"] = str(FIXTURES.parent / "src")
    proc = subprocess.Popen(
        [sys.executable, "-c", code, str(bands_path), str(port)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
    )
    try:
        assert wait_until_listening(port, proc), "테스트 MCP 서버 시작 실패"
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("scenario", ["match", "over", "missing", "unreachable"])
def test_new_web_screening_uses_real_salary_http(
    use_async, scenario, web_salary_http_server, tmp_path, monkeypatch
):
    candidate = load_json(FIXTURES / "candidate_pass.json")
    candidate["expected_salary"] = {
        "match": 45_000_000,
        "over": 55_000_000,
        "missing": None,
        "unreachable": 55_000_000,
    }[scenario]
    for name in ("salary_bands.json", "role_rubrics.json", "resume_pass.pdf"):
        shutil.copyfile(FIXTURES / name, tmp_path / name)
    (tmp_path / "candidate_pass.json").write_text(
        json.dumps(candidate, ensure_ascii=False), encoding="utf-8"
    )
    monkeypatch.setattr(web, "PROJECT_ROOT", tmp_path)
    monkeypatch.setenv("HR_SCREENER_EVALUATOR", "demo")
    monkeypatch.setenv("HR_SCREENER_DOCUMENT_SOURCE", "local")
    monkeypatch.delenv("HR_SCREENER_OCR", raising=False)

    with socket.socket() as unavailable:
        unavailable.bind(("127.0.0.1", 0))
        url = (
            f"http://127.0.0.1:{unavailable.getsockname()[1]}/mcp"
            if scenario == "unreachable"
            else web_salary_http_server
        )
        monkeypatch.setenv("HR_SCREENER_SALARY_MCP_URL", url)
        keys = {"fixture": "fixture-key"}
        app = (
            web.build_async_web_app(
                database_url="", fixtures_dir=tmp_path, api_keys=keys
            )
            if use_async
            else web.build_web_app(
                fixtures_dir=tmp_path, api_keys=keys, seed_demo=False
            )
        )
        with TestClient(app) as client:
            assert (
                client.post("/login", data={"api_key": "fixture-key"}).status_code
                == 200
            )
            submitted = client.post(
                "/ops/screen",
                data={
                    "application_file": "candidate_pass.json",
                    "resume_file": "resume_pass.pdf",
                },
                follow_redirects=False,
            )
            assert submitted.status_code == 303
            location = submitted.headers["location"]
            thread_id = location.rsplit("/", 1)[1]
            deadline = time.monotonic() + 15
            while True:
                response = client.get(f"/v1/candidate/{thread_id}/dossier")
                assert response.status_code in (200, 202)
                result = response.json()
                if result["status"] in ("completed", "failed"):
                    break
                assert time.monotonic() < deadline, "웹 심사 완료 대기 시간 초과"
                time.sleep(0.02)
            assert result["status"] == "completed", result
            card = result["dossier"]
            check = card["salary_check"]
            assert card["audit"]["mode"] == "demo"
            if scenario == "unreachable":
                assert check["status"] == LOOKUP_FAILED_PHRASE
                assert check["cap"] is None
                assert check["bands_version"] is None
                assert check["lookup_error"]
                condition = LOOKUP_FAILED_PHRASE
            else:
                assert check["cap"] == 50_000_000
                assert check["bands_version"] == "http-integration-v1"
                assert (
                    check["status"]
                    == {"match": "부합", "over": "초과", "missing": "입력 부족"}[
                        scenario
                    ]
                )
                condition = {
                    "match": None,
                    "over": SALARY_CONDITION,
                    "missing": SALARY_MISSING_CONDITION,
                }[scenario]
            assert card["decision"]["final_decision"] == (
                "합격" if scenario == "match" else "조건부합격"
            )
            for opinion in card["hr_review"]["opinions"]:
                assert opinion["status"] == "ok"
                assert opinion["stance"] == (
                    "approve" if scenario == "match" else "conditional"
                )
                assert opinion["conditions"] == ([condition] if condition else [])
                if scenario in ("missing", "unreachable"):
                    assert opinion["checked_items"]["H1"] == "unknown"
            page = client.get(location)
            assert page.status_code == 200
            assert candidate["applicant_name"] in page.text
            if condition:
                assert condition in card["decision"]["decision_reason"]
                assert condition in card["interview_questions"][1]
                assert condition in page.text
