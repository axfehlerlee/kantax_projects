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
