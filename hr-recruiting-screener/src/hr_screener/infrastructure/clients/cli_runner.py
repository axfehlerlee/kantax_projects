import os
import subprocess
import tempfile
from dataclasses import replace

from hr_screener.application.ports import AgentResult
from hr_screener.domain.errors import AgentCallError
from hr_screener.infrastructure.clients.agent_output import parse_cli_output
from hr_screener.infrastructure.clients.gemini_api import run_gemini

CALL_TIMEOUT_SECONDS = 120


# codex에서 끄는 기능: 명령 실행·파일 보기·브라우저·앱·플러그인 등 도구 전부
CODEX_DISABLED_FEATURES = (
    "shell_tool",
    "unified_exec",
    "view_image",
    "apps",
    "plugins",
    "hooks",
    "memories",
    "multi_agent",
    "browser_use",
    "browser_use_external",
    "in_app_browser",
    "computer_use",
    "image_generation",
    "skill_search",
    "tool_suggest",
)
# 하위 프로세스에 넘기는 환경 변수: 실행과 CLI 인증에 필요한 것만 (앱의 비밀 값은 제외)
ENV_NAMES = (
    "PATH",
    "HOME",
    "USER",
    "LOGNAME",
    "SHELL",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TMPDIR",
    "CODEX_HOME",
    "CLAUDE_CONFIG_DIR",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "SSL_CERT_FILE",
)
ENV_PREFIXES = ("OPENAI_", "ANTHROPIC_")


# CLI 명령 구성: 이력서가 섞인 프롬프트는 표준 입력으로 전달하고, 도구를 쓸 수 없게 실행
def build_command(participant: str, prompt: str) -> tuple[list[str], str]:
    if participant == "codex":
        command = [
            "codex",
            "exec",
            "--json",
            "--sandbox",
            "read-only",
            "--skip-git-repo-check",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "-c",
            'web_search="disabled"',
        ]
        for feature in CODEX_DISABLED_FEATURES:
            command += ["--disable", feature]
        return [*command, "-"], prompt
    if participant == "claude_code":
        return (
            [
                "claude",
                "-p",
                "--tools",
                "",
                "--strict-mcp-config",
                "--safe-mode",
                "--setting-sources",
                "",
                "--disable-slash-commands",
                "--output-format",
                "json",
                "--no-session-persistence",
            ],
            prompt,
        )
    raise AgentCallError("unknown_participant", participant)


# 환경 변수 정리: 허용 목록만 골라 하위 프로세스에 전달
def child_env() -> dict[str, str]:
    return {
        name: value
        for name, value in os.environ.items()
        if name in ENV_NAMES or name.startswith(ENV_PREFIXES)
    }


# 평가자 실행기: gemini는 API로, 나머지는 빈 임시 폴더에서 CLI를 비대화형으로 호출
def run_cli(
    participant: str, prompt: str, timeout: float = CALL_TIMEOUT_SECONDS
) -> AgentResult:
    if participant == "gemini":
        return run_gemini(prompt, timeout)
    command, stdin = build_command(participant, prompt)
    try:
        with tempfile.TemporaryDirectory(prefix="hr-eval-") as workdir:
            done = subprocess.run(
                command,
                input=stdin,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=workdir,
                env=child_env(),
            )
    except FileNotFoundError as exc:
        raise AgentCallError("not_installed", command[0]) from exc
    except PermissionError as exc:
        raise AgentCallError("permission_denied", command[0]) from exc
    except subprocess.TimeoutExpired as exc:
        raise AgentCallError("timeout", participant) from exc
    if done.returncode != 0:
        try:
            result = parse_cli_output(participant, done.stdout)
        except AgentCallError:
            pass
        else:
            return replace(result, error=result.error or "nonzero_exit")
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
    return parse_cli_output(participant, done.stdout)
