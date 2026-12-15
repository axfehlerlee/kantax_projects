import json
import os
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from scripts import mini_live as live


def test_verified_summary_only(tmp_path):
    assert live.verified()
    bad = tmp_path / "record.json"
    bad.write_text("{}")
    assert not live.verified(bad)


@pytest.mark.parametrize("machine", ["MacBook Air", "MacBook Pro", "Mac mini"])
def test_only_mini(monkeypatch, machine):
    monkeypatch.setattr(live.platform, "system", lambda: "Darwin")
    monkeypatch.setattr(live.subprocess, "check_output", lambda *a, **k: json.dumps(
        {"SPHardwareDataType": [{"machine_name": machine}]}))
    if machine == "Mac mini":
        live.check_machine()
    else:
        with pytest.raises(SystemExit):
            live.check_machine()


def test_no_external_changes_in_check_mode(monkeypatch):
    monkeypatch.setattr("sys.argv", ["mini_live"])
    monkeypatch.setattr(live, "check_machine", lambda: None)
    monkeypatch.setattr(live, "cli_ready", lambda _: True)
    monkeypatch.setattr(live, "read_ts", lambda _, cmd, *rest: {} if rest else {
        "BackendState":"Running", "Self":{"DNSName":"test.tail01.ts.net."}})
    monkeypatch.setattr(live, "serve", lambda *a: pytest.fail("server opened"))
    monkeypatch.setattr(live, "link", lambda *a: pytest.fail("project changed"))
    old = os.umask(0o077)
    try:
        live.main()
    finally:
        os.umask(old)


def test_existing_route_untouched():
    s = {"BackendState":"Running", "Self":{"DNSName":"mini.tail01.ts.net."}}
    assert live.checked_host(s, {}) == "mini.tail01.ts.net"
    with pytest.raises(SystemExit):
        live.checked_host(s, {"TCP":{"443":{}}})
    with pytest.raises(SystemExit):
        live.checked_host(dict(s, Self={"DNSName":"example.org"}), {})


def test_key_and_probe(tmp_path):
    key = live.private_key(tmp_path)
    assert len(key) == 64 and live.private_key(tmp_path) == key
    app = live.create_app(key, lambda *args: pytest.fail("model call"), dual=True)
    with TestClient(app) as client:
        headers = {"Authorization":"Bearer "+key,"X-Client":"a"*64}
        assert client.post("/public/status", json={"probe":1}, headers=headers).json() == live.PROFILE
        assert client.post("/public/status", json={"probe":1}).status_code == 403
    (tmp_path/"mini-bridge.key").chmod(0o644)
    with pytest.raises(SystemExit):
        live.private_key(tmp_path)


def test_wrong_link_aborts(monkeypatch, tmp_path):
    monkeypatch.setattr(live, "vercel", lambda *a, **kw: None)
    folder = tmp_path/".vercel"
    folder.mkdir()
    (folder/"project.json").write_text('{"projectId":"wrong","orgId":"wrong"}')
    with pytest.raises(SystemExit):
        live.link(tmp_path)


def test_credentials_stdin_only(monkeypatch, tmp_path):
    commands = []
    def fake(argv, **kwargs):
        commands.append((argv, kwargs))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(live.subprocess, "run", fake)
    monkeypatch.setattr(live.shutil, "which", lambda _: "vercel")
    live.configure(tmp_path, "mini.tail01.ts.net", "SAMPLE")
    assert len(commands) == 4 and commands[0][1]["input"] == "SAMPLE"
    assert all("SAMPLE" not in argv for argv, _ in commands)
    for argv, kwargs in commands[:3]:
        assert "--sensitive" in argv and "production" in argv and kwargs["capture_output"]
    assert "redeploy" in commands[-1][0]


HOST = "mini.tail01.ts.net"
STATUS = {"BackendState": "Running", "Self": {"DNSName": HOST + "."}}


def funnel_config():
    return {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {HOST + ":443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8094"}}}},
        "AllowFunnel": {HOST + ":443": True},
    }


@pytest.mark.parametrize("foreground", [True, False])
def test_reuse_matching_funnel_without_start_or_stop(monkeypatch, foreground):
    config = funnel_config()
    routes = {"Foreground": {"sample-session": config}} if foreground else config
    monkeypatch.setattr(live, "read_ts", lambda _, cmd, *rest: routes if rest else STATUS)
    monkeypatch.setattr(live.subprocess, "Popen", lambda *_: pytest.fail("duplicate tunnel"))
    assert live.checked_host(STATUS, routes) == HOST
    process = live.start_funnel("tailscale", HOST)
    assert process is None
    live.stop_owned_funnel(process)
    assert config == funnel_config()


@pytest.mark.parametrize("bad", ["host", "port", "proxy", "path", "https", "private",
                                  "extra", "two-sessions", "background", "malformed"])
def test_other_services_are_untouched(monkeypatch, bad):
    config = funnel_config()
    handlers = config["Web"][HOST + ":443"]["Handlers"]
    if bad == "host":
        config["Web"]["other.tail01.ts.net:443"] = config["Web"].pop(HOST + ":443")
    elif bad == "port":
        config["TCP"]["8443"] = config["TCP"].pop("443")
    elif bad == "proxy":
        handlers["/"]["Proxy"] = "http://127.0.0.1:80940"
    elif bad == "path":
        handlers["/extra"] = {"Proxy": "http://127.0.0.1:8094"}
    elif bad == "https":
        config["TCP"]["443"]["HTTPS"] = False
    elif bad == "private":
        config.pop("AllowFunnel")
    elif bad == "extra":
        config["TCP"]["8080"] = {"HTTP": True}
    elif bad == "two-sessions":
        config = {"Foreground": {"a": config, "b": funnel_config()}}
    elif bad == "background":
        config["Foreground"] = {"a": funnel_config()}
    else:
        config = {"Foreground": ["invalid"]}
    monkeypatch.setattr(live, "read_ts", lambda _, cmd, *rest: config if rest else STATUS)
    monkeypatch.setattr(live.subprocess, "Popen", lambda *_: pytest.fail("must not start"))
    with pytest.raises(SystemExit):
        live.start_funnel("tailscale", HOST)


def test_start_only_when_no_service_exists(monkeypatch):
    calls = []
    monkeypatch.setattr(live, "read_ts", lambda _, cmd, *rest: {} if rest else STATUS)
    monkeypatch.setattr(live.subprocess, "Popen", lambda argv: calls.append(argv) or "ours")
    assert live.start_funnel("tailscale", HOST) == "ours"
    assert calls == [["tailscale", "funnel", "--https=443", "http://127.0.0.1:8094"]]


@pytest.mark.parametrize("https_ok", [False, True])
def test_reused_funnel_requires_https_before_publish(monkeypatch, tmp_path, https_ok):
    from contextlib import nullcontext
    events = []
    running = iter([True] * (121 if not https_ok else 1) + [False])
    listener = SimpleNamespace(bind=lambda addr: events.append("bound"))
    worker = SimpleNamespace(start=lambda: None, is_alive=lambda: next(running), join=lambda **k: None)
    server = SimpleNamespace(started=True, run=lambda: None, should_exit=False)
    monkeypatch.setattr(live, "BASE", tmp_path)
    monkeypatch.setattr(live.socket, "socket", lambda: nullcontext(listener))
    monkeypatch.setattr(live.uvicorn, "Server", lambda *_: server)
    monkeypatch.setattr(live.threading, "Thread", lambda **kw: worker)
    monkeypatch.setattr(live, "time", SimpleNamespace(sleep=lambda _: None))
    monkeypatch.setattr(live, "read_ts", lambda _, cmd, *rest: {"Foreground": {"id": funnel_config()}} if rest else STATUS)
    monkeypatch.setattr(live.subprocess, "Popen", lambda *_: pytest.fail("duplicate tunnel"))
    def probe(key, host=None):
        events.append(host or "local")
        return host is None or https_ok
    monkeypatch.setattr(live, "probe", probe)
    monkeypatch.setattr(live, "configure", lambda *_: events.append("publish"))
    monkeypatch.setattr(live, "ready", lambda: events.append("check") or True)
    if https_ok:
        live.serve("tailscale", HOST, tmp_path)
        assert events == ["bound", "local", HOST, "publish", "check"]
    else:
        with pytest.raises(SystemExit, match="HTTPS 인증"):
            live.serve("tailscale", HOST, tmp_path)
        assert "publish" not in events and len(events) == 122
    assert server.should_exit and not (tmp_path / "mini-server.json").exists()
