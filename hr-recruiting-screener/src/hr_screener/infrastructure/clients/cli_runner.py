import subprocess

from hr_screener.domain.errors import AgentCallError

CALL_TIMEOUT_SECONDS = 60


# CLI 명령 구성: 프롬프트가 명령행에 노출되지 않도록 표준 입력으로 전달 (gemini는 인자 방식, 설치 환경에서 확인 필요)
def build_command(participant: str, prompt: str) -> tuple[list[str], str | None]:
    if participant == "codex":
        return (
            [
                "codex",
                "exec",
                "--sandbox",
                "read-only",
                "--skip-git-repo-check",
                "--ephemeral",
                "-",
            ],
            prompt,
        )
    if participant == "claude_code":
        return (
            [
                "claude",
                "-p",
                "--tools",
                "",
                "--output-format",
                "text",
                "--no-session-persistence",
            ],
            prompt,
        )
    if participant == "gemini":
        return (["gemini", "-p", prompt], None)
    raise AgentCallError("unknown_participant", participant)


# CLI 실행기: 세 CLI를 비대화형으로 호출해 표준 출력 반환
def run_cli(
    participant: str, prompt: str, timeout: float = CALL_TIMEOUT_SECONDS
) -> str:
    command, stdin = build_command(participant, prompt)
    try:
        done = subprocess.run(
            command, input=stdin, capture_output=True, text=True, timeout=timeout
        )
    except FileNotFoundError as exc:
        raise AgentCallError("not_installed", command[0]) from exc
    except PermissionError as exc:
        raise AgentCallError("permission_denied", command[0]) from exc
    except subprocess.TimeoutExpired as exc:
        raise AgentCallError("timeout", participant) from exc
    if done.returncode != 0:
        tail = next(
            (
                line.strip()
                for line in reversed(done.stderr.splitlines())
                if line.strip()
            ),
            "",
        )
        detail = f"{participant} 종료 코드 {done.returncode}"
        if tail:
            detail = f"{detail}: {tail[:200]}"
        raise AgentCallError("nonzero_exit", detail)
    return done.stdout
