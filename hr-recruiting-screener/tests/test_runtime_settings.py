import pytest
import uvicorn
from contextlib import asynccontextmanager
from fastapi.testclient import TestClient

from hr_screener.adapters.http.api import create_app
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.adapters.memory.tracer import MemoryTracer
from hr_screener.adapters.agents.demo_runner import demo_runner
from hr_screener.domain.review import PARTICIPANTS_BY_ROLE
from hr_screener.infrastructure.entrypoints import verify_cli, web


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("enabled", [False, True])
def test_langfuse_setting_loaded_before_client_creation(
    tmp_path, monkeypatch, use_async, enabled
):
    (tmp_path / ".env").write_text(
        f"HR_SCREENER_LANGFUSE={'on' if enabled else 'off'}\n"
    )
    monkeypatch.setattr(web, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(web, "create_app", lambda **kwargs: kwargs)

    class ClientRequested(Exception):
        pass

    def client():
        raise ClientRequested

    monkeypatch.setattr(web, "create_langfuse_client", client)
    build = web.build_async_web_app if use_async else web.build_web_app
    kwargs = {"database_url": ""} if use_async else {"seed_demo": False}
    if enabled:
        with pytest.raises(ClientRequested):
            build(**kwargs)
    else:
        assert build(**kwargs)["tracer"] is None


@pytest.mark.parametrize("value", ["true", "invalid"])
def test_invalid_langfuse_mode_requires_explicit_override(monkeypatch, value):
    monkeypatch.setenv("HR_SCREENER_LANGFUSE", value)
    with pytest.raises(ValueError, match="HR_SCREENER_LANGFUSE"):
        web.build_async_web_app(database_url="")
    app = web.build_async_web_app(database_url="", use_langfuse=False)
    assert app is not None


@pytest.mark.parametrize("demo", [False, True])
def test_main_selects_service_or_explicit_demo(monkeypatch, demo):
    service_app, demo_app = object(), object()
    calls = []
    monkeypatch.setattr(web, "build_async_web_app", lambda: service_app)
    monkeypatch.setattr(web, "build_public_demo_app", lambda: demo_app)
    monkeypatch.setattr(
        uvicorn, "run", lambda app, **kwargs: calls.append((app, kwargs))
    )
    web.main(host="127.0.0.1", port=8091, demo=demo)
    assert calls == [
        (demo_app if demo else service_app, {"host": "127.0.0.1", "port": 8091})
    ]


def test_cli_verification_includes_every_configured_participant(monkeypatch):
    calls = []

    def run(participant, prompt, timeout):
        calls.append((participant, timeout))
        return demo_runner(participant, prompt)

    monkeypatch.setattr(verify_cli, "run_cli", run)
    results = verify_cli.verify_participants(timeout=1.5)
    expected = [
        (role, participant)
        for role, participants in PARTICIPANTS_BY_ROLE.items()
        for participant in participants
    ]
    assert calls == [(participant, 1.5) for _, participant in expected]
    assert [(result["role"], result["participant"]) for result in results] == expected
    assert all(result["status"] == "ok" for result in results)


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("external_lifespan", [False, True])
def test_shutdown_flushes_tracer_before_external_resources_close(
    use_async, external_lifespan
):
    events = []

    @asynccontextmanager
    async def resources(app):
        events.append("open")
        try:
            yield
        finally:
            events.append("closed")

    class Tracer(MemoryTracer):
        def flush(self):
            if external_lifespan:
                assert events == ["open"]
            events.append("flush")

    app = create_app(
        store=MemoryRunStore(),
        graph_factory=lambda _: None,
        document_source=None,
        api_keys={"team": "synthetic-key"},
        tracer=Tracer(),
        use_async=use_async,
        lifespan=resources if external_lifespan else None,
    )
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert "flush" not in events
    assert events == (["open", "flush", "closed"] if external_lifespan else ["flush"])
