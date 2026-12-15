"""Single synthetic PDF, same validation, job queue, graph, and model runner as production."""
import base64
import io
import json
from pathlib import Path
import socket
import subprocess
import time

from pypdf import PdfReader
from showcase.cli_status import cli_ready
from showcase.api.live import valid
from showcase.trial_job import trial
from showcase.worker import ROOT, run_cli


def sample_payload():
    pdf = PdfReader(io.BytesIO(base64.b64decode((ROOT / "sample.b64").read_text())))
    pages = [p.extract_text() for p in pdf.pages]
    # The same browser-side selection logic, without any arbitrary PDF path.
    js = """
      const r = require('./resume.js');
      const {rows, found} = r.inspect(JSON.parse(require('fs').readFileSync(0,'utf8')), 0);
      const excerpts = rows.filter(x=>/재고 동기화|유지보수/.test(x.text));
      if (r.validate(excerpts)) process.exit(1);
      console.log(JSON.stringify({role:0, skills:found.flatMap((v,i)=>v.length?[i]:[]), excerpts, consent:true}));
    """
    raw = subprocess.check_output(["node", "-e", js], cwd=ROOT, text=True, input=json.dumps(pages))
    data = json.loads(raw)
    if not valid(data) or data["skills"] != [0, 1] or len(data["excerpts"]) != 2:
        raise ValueError("합성 PDF 추출 확인 필요")
    return data


def main():
    payload = sample_payload()
    print("합성 이력서 1쪽 · 경력 문장 2개 확인", flush=True)
    dest = Path.home() / "Library/Application Support/KantShowcase"
    marker = dest / "pdf-dual-v1.lock"
    report = dest / "pdf-dual-v1.json"
    if marker.exists() or report.exists():
        raise SystemExit("이미 접수한 검증입니다. 중복 호출하지 않습니다.")
    for host in ("api.anthropic.com", "chatgpt.com"):
        try:
            socket.create_connection((host, 443), timeout=6).close()
        except OSError:
            raise SystemExit(f"{host} 연결 불가 · 유료 호출 전 중단") from None
    for cli in ("codex", "claude"):
        if not cli_ready(cli):
            raise SystemExit(f"{cli} 로그인 확인 필요 · 유료 호출 전 중단")
    dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    print("승인된 합성 PDF 1건에 한해 실시간 검증을 시작합니다.", flush=True)
    start = time.monotonic()

    from threading import Lock
    lock = Lock()
    calls = []
    def runner(who, prompt, timeout):
        with lock:
            if who not in {"codex","claude_code"} or len(calls)>=24:
                raise RuntimeError("unexpected model or budget exceeded")
            calls.append(who)
            number = len(calls)
            print(f"{number}/24 · {who} 요청", flush=True)
        answer = run_cli(who, prompt, timeout)
        print(f"{number}/24 · {who} 응답 수신", flush=True)
        return answer

    def failed(exc):
        import re
        message = str(exc)
        if not re.fullmatch(r"evaluation failed: [a-z_]+/[a-z_]+/[a-z_]+/[a-z_]+", message):
            message = type(exc).__name__
        with (dest / "pdf-dual-v1-status.json").open("x") as log:
            json.dump({"error":message, "calls":calls}, log)
        print("미완료", message, flush=True)

    out = trial(marker, runner, on_error=failed, payload=payload, dual=True)
    if (set(calls)!={"codex","claude_code"} or len(out["panel"]) != 6 or len(out["notes"]) != 5 or len(out["questions"]) != 3
            or payload["excerpts"][0]["text"] not in out["questions"][0]):
        raise SystemExit("이력서 근거 또는 여섯 역할 확인 실패")
    out.update(elapsed_seconds=round(time.monotonic()-start, 2), calls=calls)
    with report.open("x", encoding="utf-8") as fp:
        json.dump(out, fp, ensure_ascii=False, indent=2)
    print("통과 · AI 2종 / 역할 6개 / 의견 5개 / 맞춤 질문 3개", report)


if __name__ == "__main__":
    main()
