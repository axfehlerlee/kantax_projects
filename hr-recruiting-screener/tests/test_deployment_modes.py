"""외부 실호출 없이 배포 경계·설정 실패·공개 데모 HTTP 동작 검증."""

import pytest
from fastapi.testclient import TestClient

from hr_screener.infrastructure.entrypoints import web
from hr_screener.infrastructure.runtime_settings import (
    RUNTIME_MODE_ENV,
    get_runtime_mode,
    parse_pilot_keys,
    validate_pilot_settings,
)

DB = "postgresql://synthetic:synthetic@127.0.0.1:5432/synthetic_test"
HR = {"team": "h" * 40}
VIEWER = {"team": "v" * 40}


def pilot_env(monkeypatch):
    monkeypatch.setenv(RUNTIME_MODE_ENV, "pilot")
    monkeypatch.setenv("HR_SCREENER_DATABASE_URL", DB)
    monkeypatch.setenv("HR_SCREENER_API_KEYS", f"team:{HR['team']}")
    monkeypatch.setenv("HR_SCREENER_INTERVIEWER_KEYS", f"team:{VIEWER['team']}")
    monkeypatch.setenv("HR_SCREENER_EVALUATOR", "cli")
    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-gemini-value")
    original_which = web.shutil.which
    monkeypatch.setattr(
        web.shutil,
        "which",
        lambda name: (
            f"/synthetic/{name}"
            if name in {"codex", "claude"}
            else original_which(name)
        ),
    )


def test_unconfigured_runtime_is_pilot_and_rejects_missing_db(monkeypatch):
    monkeypatch.delenv(RUNTIME_MODE_ENV)
    assert get_runtime_mode() == "pilot"
    with pytest.raises(ValueError, match="DATABASE_URL"):
        web.build_async_web_app()


@pytest.mark.parametrize("mode", ["", "production", "preview", "secret-value"])
def test_unknown_mode_is_rejected_without_echoing_input(mode):
    with pytest.raises(ValueError, match=RUNTIME_MODE_ENV) as error:
        get_runtime_mode(mode)
    if mode:
        assert mode not in str(error.value)


@pytest.mark.parametrize(
    "missing,expected",
    [
        ("HR_SCREENER_DATABASE_URL", "DATABASE_URL"),
        ("HR_SCREENER_API_KEYS", "API_KEYS"),
        ("HR_SCREENER_INTERVIEWER_KEYS", "INTERVIEWER_KEYS"),
        ("HR_SCREENER_EVALUATOR", "EVALUATOR"),
        ("GEMINI_API_KEY", "GEMINI_API_KEY"),
    ],
)
def test_pilot_missing_settings_fail_before_external_clients(
    monkeypatch, missing, expected
):
    pilot_env(monkeypatch)
    monkeypatch.delenv(missing)

    def forbidden(*args, **kwargs):
        pytest.fail("외부 클라이언트/DB lifespan 생성 전에 설정 검증 필요")

    for name in (
        "create_notion_client",
        "create_langfuse_client",
        "create_document_source",
        "create_async_lifespan",
        "create_salary_lookup",
    ):
        monkeypatch.setattr(web, name, forbidden)
    with pytest.raises(ValueError, match=expected) as error:
        web.build_async_web_app()
    assert HR["team"] not in str(error.value)
    assert "synthetic-gemini-value" not in str(error.value)


@pytest.mark.parametrize("kind", ["demo", "invalid", ""])
def test_pilot_never_uses_demo_evaluator(monkeypatch, kind):
    pilot_env(monkeypatch)
    monkeypatch.setenv("HR_SCREENER_EVALUATOR", kind)
    with pytest.raises(ValueError, match="EVALUATOR=cli"):
        web.build_async_web_app()


@pytest.mark.parametrize("name", ["codex", "claude"])
def test_pilot_missing_cli_is_not_replaced_with_demo(monkeypatch, name):
    pilot_env(monkeypatch)
    configured_which = web.shutil.which
    monkeypatch.setattr(
        web.shutil,
        "which",
        lambda value: None if value == name else configured_which(value),
    )
    with pytest.raises(ValueError, match="CLI 없음"):
        web.build_async_web_app()


@pytest.mark.parametrize(
    "database_url",
    ["", "sqlite:///private.db", "broken", "postgresql://u:PRIVATE@localhost:bad/db"],
)
def test_pilot_rejects_bad_db_urls_without_secrets(monkeypatch, database_url):
    pilot_env(monkeypatch)
    with pytest.raises(ValueError, match="DATABASE_URL") as error:
        web.build_async_web_app(database_url=database_url)
    assert "PRIVATE" not in str(error.value)


@pytest.mark.parametrize(
    "hr,viewer",
    [
        ({}, VIEWER),
        (HR, {}),
        ({"team": "demo-key"}, VIEWER),
        ({"team": "short"}, VIEWER),
        (HR, HR),
        (HR, {"other": "v" * 40}),
    ],
)
def test_pilot_auth_must_be_distinct_and_complete(monkeypatch, hr, viewer):
    pilot_env(monkeypatch)
    with pytest.raises(ValueError):
        validate_pilot_settings(DB, hr, viewer)


@pytest.mark.parametrize(
    "raw",
    ["team:" + "x" * 40 + ",bad", "team:one,team:two", "team: secret", " :secret"],
)
def test_partial_or_duplicate_key_config_is_not_silently_accepted(raw):
    with pytest.raises(ValueError, match="API_KEYS") as error:
        parse_pilot_keys(raw, "HR_SCREENER_API_KEYS")
    assert "secret" not in str(error.value)


def test_pilot_uses_explicit_credentials_and_persistent_lifespan(monkeypatch):
    pilot_env(monkeypatch)
    captured, databases, runners = {}, [], []
    original = web.create_evaluator

    def evaluator():
        configured = original()
        runners.append(configured.runner)
        return configured

    monkeypatch.setattr(web, "create_evaluator", evaluator)
    monkeypatch.setattr(web, "create_app", lambda **kwargs: captured.update(kwargs))
    monkeypatch.setattr(
        web, "create_async_lifespan", lambda url, runtime: databases.append(url)
    )
    web.build_async_web_app()
    assert databases == [DB]
    assert captured["api_keys"] == HR
    assert captured["interviewer_keys"] == VIEWER
    assert captured["runtime_mode"] == "pilot"
    assert captured["use_async"] is True
    assert runners == [web.run_cli]


def test_pilot_cannot_start_in_memory_builder(monkeypatch):
    pilot_env(monkeypatch)
    with pytest.raises(ValueError, match="build_async_web_app"):
        web.build_web_app()


def test_explicit_pilot_mode_overrides_demo_environment(monkeypatch):
    monkeypatch.setenv(RUNTIME_MODE_ENV, "public_demo")
    with pytest.raises(ValueError, match="DATABASE_URL"):
        web.build_async_web_app(runtime_mode="pilot")


@pytest.mark.parametrize("use_async", [False, True])
def test_public_demo_never_constructs_external_clients_or_loads_dotenv(
    monkeypatch, use_async
):
    pilot_env(monkeypatch)
    for name, value in {
        "HR_SCREENER_DOCUMENT_SOURCE": "drive",
        "HR_SCREENER_SALARY_MCP_URL": "https://private.invalid/mcp",
        "HR_SCREENER_NOTION_TOKEN": "private-notion-value",
        "HR_SCREENER_LANGFUSE": "on",
        "HR_SCREENER_OCR": "tesseract",
    }.items():
        monkeypatch.setenv(name, value)

    def forbidden(*args, **kwargs):
        pytest.fail("공개 데모에서 파일럿 설정·연결 생성 금지")

    for name in (
        "load_dotenv_file",
        "create_evaluator",
        "create_salary_lookup",
        "create_document_source",
        "create_notion_client",
        "create_langfuse_client",
        "create_async_lifespan",
        "create_pdf_extractor",
    ):
        monkeypatch.setattr(web, name, forbidden)
    build = web.build_async_web_app if use_async else web.build_web_app
    with TestClient(build(runtime_mode="public_demo")) as client:
        page = client.get("/", headers={"x-api-key": "demo-key"})
        assert page.status_code == 200
        assert "공개 데모 · 합성 지원자와 시연 응답" in page.text
        assert "private-notion-value" not in page.text
        dossier = f"/v1/candidate/{web.DEMO_CASES[0][1]}/dossier"
        assert client.get(dossier, headers={"x-api-key": HR["team"]}).status_code == 401
        assert (
            client.get(dossier, headers={"x-api-key": VIEWER["team"]}).status_code
            == 401
        )


@pytest.fixture
def public_client():
    with TestClient(web.build_public_demo_app()) as client:
        yield client


@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", "/v1/candidate/screen"),
        ("POST", "/v1/candidate/upload"),
        ("POST", "/ops/screen"),
        ("POST", "/ops/upload"),
        ("POST", f"/v1/candidate/{web.DEMO_CASES[0][1]}/publish"),
        ("POST", f"/v1/candidate/{web.DEMO_CASES[0][1]}/review"),
        ("POST", f"/ops/review/{web.DEMO_CASES[0][1]}"),
        ("POST", f"/ops/review/{web.DEMO_CASES[0][1]}/publish"),
        ("PUT", "/ops/screen"),
        ("PATCH", "/ops/screen"),
        ("DELETE", "/ops/screen"),
    ],
)
def test_public_demo_rejects_mutations_before_input_processing(
    public_client, method, path
):
    response = public_client.request(
        method, path, headers={"x-api-key": "demo-key"}, content=b"not even valid input"
    )
    assert response.status_code == 403
    assert "합성 자료 조회만" in response.json()["detail"]


def test_public_demo_has_sample_briefings_and_no_upload_or_review_forms(public_client):
    logged = public_client.post("/login", data={"api_key": "demo-key"})
    assert logged.status_code == 200
    ops = public_client.get("/ops")
    assert ops.status_code == 200
    assert 'action="/ops/upload"' not in ops.text
    assert 'action="/ops/screen"' not in ops.text
    for _, thread_id, _, _ in web.DEMO_CASES[:2]:
        page = public_client.get(f"/view/{thread_id}")
        assert page.status_code == 200
        assert "면접 질문" in page.text
        detail = public_client.get(f"/ops/view/{thread_id}")
        assert 'action="/ops/review/' not in detail.text
        assert "공개 데모용 승인 예시" in detail.text
    assert public_client.get(f"/view/{web.DEMO_CASES[2][1]}").status_code == 403


@pytest.mark.parametrize(
    "kwargs",
    [
        {"api_keys": HR},
        {"interviewer_keys": VIEWER},
        {"use_langfuse": True},
        {"notion_client": object()},
        {"fixtures_dir": web.FIXTURES_DIR.parent},
    ],
)
def test_public_demo_rejects_pilot_dependency_injection(kwargs):
    with pytest.raises(ValueError, match="public_demo"):
        web.build_web_app(runtime_mode="public_demo", **kwargs)


def test_public_demo_rejects_explicit_db_injection():
    with pytest.raises(ValueError, match="public_demo"):
        web.build_async_web_app(runtime_mode="public_demo", database_url=DB)
