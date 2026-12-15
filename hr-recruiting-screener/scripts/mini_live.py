"""Mac mini operator entry point. No model calls during setup or health checks."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import signal
import socket
import stat
import subprocess
import tempfile
import threading
import time

import uvicorn

from showcase.cli_status import cli_ready
from showcase.worker import create_app, run_cli, DUAL_ROLES

BASE = Path.home() / "Library/Application Support/KantShowcase"
BIND = ("127.0.0.1", 8094)
PROJECT = "kant-logistics-careers"
DOMAIN = PROJECT + ".vercel.app"
PROFILE = {"ready": True, "roles": 6, "profile": "dual-v1"}
RECEIPT = Path(__file__).with_name("dual-verification.json")


def check_machine():
    if platform.system() == "Darwin":
        out = subprocess.check_output(
            ["/usr/sbin/system_profiler", "SPHardwareDataType", "-json"],
            timeout=45, stderr=subprocess.DEVNULL)
        if json.loads(out)["SPHardwareDataType"][0].get("machine_name", "").lower() == "mac mini":
            return
    raise SystemExit("Mac mini 전용입니다. 서버를 열지 않았습니다.")


def verified(path=RECEIPT):
    # Only a public summary of the already completed synthetic run travels.
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "b657420713102196b3d3ca34f0c3971a41af118afe211a8382d7baae9186feac":
        return False
    record = json.loads(raw)
    roles = {("chair" if team == "supervisor" else seat): model
             for (team, seat), (model, _) in DUAL_ROLES.items()}
    return (record["profile"] == PROFILE["profile"] and record["seats"] == roles
            and record["calls"] <= 24 and record["notes"] == 5 and record["questions"] == 3)


def read_ts(binary, *args):
    try:
        out = subprocess.check_output([binary, *args, "--json"], timeout=15, stderr=subprocess.DEVNULL)
        return json.loads(out)
    except (subprocess.SubprocessError, ValueError, OSError):
        raise SystemExit("Tailscale 앱의 로그인과 연결 상태를 확인하세요.") from None


TARGET = f"http://{BIND[0]}:{BIND[1]}"


def reuse_funnel(host, routes):
    """Accept only an existing public HTTPS root for this machine and worker."""
    if not isinstance(routes, dict):
        raise SystemExit("Tailscale 설정을 확인할 수 없습니다.")
    if not any(routes.values()):
        return False
    endpoint = host + ":443"
    expected = {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {endpoint: {"Handlers": {"/": {"Proxy": TARGET}}}},
        "AllowFunnel": {endpoint: True},
    }
    # A foreground CLI holds its own ServeConfig until its session exits.
    # Never stop, replace, or borrow a service with another mapping.
    def matches(config):
        if not isinstance(config, dict):
            return False
        normalized = {k: v for k, v in config.items() if v not in ({}, None)}
        return (normalized == expected
                and normalized["TCP"]["443"]["HTTPS"] is True
                and normalized["AllowFunnel"][endpoint] is True)

    sessions = routes.get("Foreground") or {}
    if matches(routes):
        return True
    if (isinstance(sessions, dict) and len(sessions) == 1
            and not any(v for k, v in routes.items() if k != "Foreground")
            and matches(next(iter(sessions.values())))):
        return True
    raise SystemExit("다른 Tailscale 설정이 있어 그대로 두었습니다. 443 → 127.0.0.1:8094 단독 중계만 재사용합니다.")


def checked_host(status, routes):
    host = status.get("Self", {}).get("DNSName", "").rstrip(".").lower()
    if (status.get("BackendState") != "Running" or
            not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+\.ts\.net", host)):
        raise SystemExit("Tailscale 기기 주소를 확인할 수 없습니다.")
    reuse_funnel(host, routes)
    return host


def private_key(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "mini-bridge.key"
    if not path.exists():
        with path.open("x") as fp:
            os.fchmod(fp.fileno(), 0o600)
            fp.write(secrets.token_hex(32))
    meta = path.lstat()
    if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
        raise SystemExit("중계 키 파일 권한 확인 필요")
    key = path.read_text().strip()
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise SystemExit("중계 키 형식 확인 필요")
    return key


def probe(key, host=None):
    conn = (http.client.HTTPSConnection(host, timeout=5) if host
            else http.client.HTTPConnection(*BIND, timeout=4))
    try:
        conn.request("POST", "/public/status", '{"probe":1}',
                     {"Content-Type": "application/json", "Authorization": "Bearer "+key,
                      "X-Client": secrets.token_hex(32)})
        res = conn.getresponse()
        return res.status == 200 and json.loads(res.read(1024)) == PROFILE
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def ready():
    conn = http.client.HTTPSConnection(DOMAIN, timeout=10)
    try:
        conn.request("GET", "/api/live", headers={"Cache-Control": "no-cache"})
        res = conn.getresponse()
        return res.status == 200 and json.loads(res.read(1024)) == {"ready": True}
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def vercel(directory, *args, value=None):
    binary = shutil.which("vercel")
    command = [binary] if binary else ["npx", "--yes", "vercel@latest"]
    env = {k: v for k, v in os.environ.items() if k not in ("VERCEL_PROJECT_ID", "VERCEL_ORG_ID")}
    ret = subprocess.run([*command, *args, "--scope", "kant-2"], cwd=directory,
                         input=value, text=True, env=env, timeout=360,
                         capture_output=value is not None)
    if ret.returncode:
        raise SystemExit("Vercel 설정 확인 필요 · " + " ".join(args[:3]))


def link(directory):
    vercel(directory, "link", "--project", PROJECT, "--yes")
    config = json.loads((directory / ".vercel/project.json").read_text())
    targets = {"projectId":"ad6617b66594bec002867d5ef70d8aa577c8dbd61afd354b90bba404548f407c",
               "orgId":"fcdcc677af0d45ca7a5c1b6a6feb5ba4784ce4462226675087a09a08736eb891"}
    if not all(hashlib.sha256(config[k].encode()).hexdigest() == digest for k, digest in targets.items()):
        raise SystemExit("지정한 칸트물류 프로젝트가 아닙니다. 설정을 변경하지 않았습니다.")


def configure(directory, host, key):
    for name, value in (("SHOWCASE_BRIDGE_KEY", key), ("SHOWCASE_WORKER_HOST", host),
                        ("SHOWCASE_ENABLED", "1")):
        vercel(directory, "env", "add", name, "--environment", "production",
               "--sensitive", "--yes", "--force", value=value)
    vercel(directory, "redeploy", "https://" + DOMAIN, "--environment=production")


def start_funnel(binary, host):
    # Read again after Vercel sign-in, which can take longer than a CLI session.
    routes = read_ts(binary, "funnel", "status")
    if checked_host(read_ts(binary, "status"), routes) != host:
        raise SystemExit("Tailscale 기기 주소가 변경되어 중단했습니다.")
    if reuse_funnel(host, routes):
        print("기존 칸트물류 HTTPS 중계 재사용 · 연결 확인 중", flush=True)
        return None
    print("심사 서버 확인 완료 · Tailscale 승인 안내가 나오면 확인하세요.", flush=True)
    return subprocess.Popen([binary, "funnel", "--https=443", TARGET])


def stop_owned_funnel(tunnel):
    if tunnel is None or tunnel.poll() is not None:
        return
    try:
        tunnel.send_signal(signal.SIGINT)
        tunnel.wait(timeout=6)
    except subprocess.TimeoutExpired:
        tunnel.kill()
        tunnel.wait(timeout=6)
    except ProcessLookupError:
        pass


def serve(binary, host, directory):
    key = private_key(BASE)
    app = create_app(key, run_cli, dual=True)
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="critical",
                                          proxy_headers=False, ws="none", limit_concurrency=32))
    state = BASE / "mini-server.json"
    tunnel = None
    with socket.socket() as listener:
        listener.bind(BIND)
        thread = threading.Thread(target=server.run, kwargs={"sockets":[listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            if not server.started or not probe(key):
                raise SystemExit("로컬 심사 서버 인증에 실패했습니다.")
            tunnel = start_funnel(binary, host)
            for _ in range(120):
                if (tunnel is not None and tunnel.poll() is not None) or not thread.is_alive():
                    raise SystemExit("HTTPS 중계가 종료됐습니다.")
                if probe(key, host):
                    break
                time.sleep(5)
            else:
                raise SystemExit("HTTPS 인증 응답이 없어 연결을 종료합니다.")
            print("HTTPS 인증 성공 · 운영 사이트 연결 확인 중", flush=True)
            state.write_text(json.dumps({"host":host, "profile":"dual-v1", "pid":os.getpid()}))
            if directory is not None:
                configure(directory, host, key)
            for _ in range(15):
                if ready():
                    print("운영 연결 완료 · " + DOMAIN + " · 종료는 Ctrl+C", flush=True)
                    break
                time.sleep(2)
            else:
                print("미니 중계 정상 · Vercel 연결 미확인 · 창을 유지하세요.", flush=True)
            while thread.is_alive() and (tunnel is None or tunnel.poll() is None):
                time.sleep(1)
        finally:
            state.unlink(missing_ok=True)
            stop_owned_funnel(tunnel)
            server.should_exit = True
            thread.join(timeout=6)
            print("미니 심사 서버 종료 · 기존에 실행 중이던 중계는 변경하지 않았습니다.")


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--publish", action="store_true", help="Funnel과 Vercel 운영 환경 연결")
    group.add_argument("--serve", action="store_true", help="Vercel 변경 없이 중계 재시작")
    args = parser.parse_args()
    os.umask(0o077)
    check_machine()
    if not verified():
        raise SystemExit("합성 PDF 검증 요약과 실행 역할이 다릅니다.")
    for cli in ("claude", "codex"):
        if not cli_ready(cli):
            raise SystemExit(cli + " 로그인 확인 필요")
    binary = shutil.which("tailscale") or "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
    host = checked_host(read_ts(binary, "status"), read_ts(binary, "funnel", "status"))
    print("미니 확인 · 기존 합성 검증 및 CLI 로그인 확인 · 평가 추가 호출 없음", flush=True)
    if args.publish:
        with tempfile.TemporaryDirectory() as tmp:
            link(Path(tmp))
            serve(binary, host, Path(tmp))
    elif args.serve:
        serve(binary, host, None)


if __name__ == "__main__":
    def stop(*_):
        raise KeyboardInterrupt
    for sig in (signal.SIGHUP, signal.SIGTERM):
        signal.signal(sig, stop)
    try:
        main()
    except KeyboardInterrupt:
        pass
