import json
from pathlib import Path
from typing import Any

from hr_screener.adapters.agents.cli_provider import CliAgentProvider
from hr_screener.adapters.memory.prompt_store import MemoryPromptStore
from hr_screener.application.prompts import PromptSession, seed_default_prompts
from hr_screener.domain.review import PARTICIPANTS_BY_ROLE
from hr_screener.infrastructure.clients.cli_runner import (
    CALL_TIMEOUT_SECONDS,
    run_cli,
)
from hr_screener.infrastructure.config import load_dotenv_file, load_json

PROJECT_ROOT = Path(__file__).resolve().parents[4]
FIXTURES_DIR = PROJECT_ROOT / "fixtures"


# 실제 CLI 평가자 연동 스모크 검증: 지정된 (역할, 참가자) 조합에 중앙 프롬프트를 주입해 실제 CLI 호출·응답 검증
def verify_participants(
    pairs: tuple[tuple[str, str], ...] = tuple(
        (role, participant)
        for role, participants in PARTICIPANTS_BY_ROLE.items()
        for participant in participants
    ),
    timeout: float = CALL_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    rubrics = load_json(FIXTURES_DIR / "role_rubrics.json")
    prompt_store = MemoryPromptStore()
    seed_default_prompts(prompt_store, "backend")
    session = PromptSession(prompt_store, "backend")

    resume_facts = {
        "target_role": "backend",
        "expected_salary": 65_000_000,
        "facts": [
            {
                "fact_id": "f1",
                "statement": "좌석 예약 API를 구현했다 (동시 예약 충돌을 낙관적 락으로 처리했다)",
                "verified": True,
            }
        ],
        "salary_check": {
            "status": "초과",
            "cap": 60_000_000,
            "bands_version": "sample-v1",
        },
    }

    provider = CliAgentProvider(
        runner=lambda participant, prompt: run_cli(
            participant, prompt, timeout=timeout
        ),
        prompt_session=session,
        rubrics=rubrics,
    )
    return [
        provider.opinion(role, participant, 1, resume_facts)
        for role, participant in pairs
    ]


def main() -> None:
    load_dotenv_file(PROJECT_ROOT / ".env")
    results = verify_participants()
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
