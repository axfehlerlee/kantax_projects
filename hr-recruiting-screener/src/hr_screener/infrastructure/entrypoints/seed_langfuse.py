import json
from pathlib import Path
from typing import Any

from hr_screener.application.ports import PromptStore
from hr_screener.application.prompts import (
    PromptSession,
    VAR_PATTERN,
    build_debate_vars,
    build_opinion_vars,
    seed_default_prompts,
)
from hr_screener.domain.rubric import DECISION_PROMPT_KEYS
from hr_screener.infrastructure.clients.langfuse_prompt_store import LangfusePromptStore
from hr_screener.infrastructure.config import (
    get_langfuse_settings,
    load_dotenv_file,
    load_json,
)

PROJECT_ROOT = Path(__file__).resolve().parents[4]
RUBRICS_PATH = PROJECT_ROOT / "fixtures" / "role_rubrics.json"


# Langfuse 저장소 생성: .env와 환경 변수로 Langfuse SDK 연결 및 인증 검증
def create_langfuse_prompt_store(
    cache_ttl_seconds: int | None = 0,
    env_path: Path | None = None,
) -> LangfusePromptStore:
    load_dotenv_file(env_path or (PROJECT_ROOT / ".env"))
    settings = get_langfuse_settings()
    try:
        from langfuse import Langfuse
    except ImportError as exc:
        raise RuntimeError("langfuse 패키지가 설치되지 않음 (uv add langfuse)") from exc
    client = Langfuse(
        public_key=settings["public_key"],
        secret_key=settings["secret_key"],
        base_url=settings["base_url"],
    )
    if not client.auth_check():
        raise RuntimeError(
            f"Langfuse 인증 실패: {settings['base_url']}의 API 키와 서버 상태를 확인하세요"
        )
    return LangfusePromptStore(client, cache_ttl_seconds=cache_ttl_seconds)


# 6종 프롬프트 조회·컴파일 검증: PromptSession 버전 고정과 누락 변수 부재 확인
def verify_seeded_prompts(
    store: PromptStore,
    target_role: str = "backend",
    rubrics: dict[str, Any] | None = None,
    label: str = "production",
) -> dict[str, dict[str, Any]]:
    session = PromptSession(store, target_role=target_role, label=label)
    sample_facts = {
        "target_role": target_role,
        "facts": [
            {"fact_id": "f1", "statement": "좌석 예약 API를 구현했다", "verified": True}
        ],
        "salary_check": {"status": "초과", "cap": 60_000_000},
    }
    sample_own = {
        "role": "tech",
        "participant": "codex",
        "stance": "approve",
        "reason": "구현 근거 충분",
        "conditions": [],
    }
    sample_other = {
        "role": "hr",
        "participant": "gemini",
        "stance": "conditional",
        "reason": "연봉 상한 초과",
        "conditions": ["면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"],
    }

    sample_vars: dict[str, dict[str, Any]] = {
        "tech_opinion": build_opinion_vars(
            "tech", "codex", target_role, sample_facts, rubrics
        ),
        "hr_opinion": build_opinion_vars(
            "hr", "gemini", target_role, sample_facts, rubrics
        ),
        "peer_debate": build_debate_vars(
            "tech",
            "codex",
            2,
            sample_own,
            [sample_other],
            "면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인",
        ),
        "reconcile": {
            "attempt": 1,
            "tech_opinions": json.dumps([sample_own], ensure_ascii=False),
            "hr_opinions": json.dumps([sample_other], ensure_ascii=False),
            "reconciliation_templates": json.dumps(
                ((rubrics or {}).get("voting_policy") or {}).get(
                    "reconciliation_templates", []
                ),
                ensure_ascii=False,
            ),
        },
        "supervisor_decide": {
            "vote_summary": json.dumps(
                {"tech": {"approve": 3}, "hr": {"conditional": 2}}, ensure_ascii=False
            ),
            "is_consensus": False,
            "reconciliation_attempts": 2,
            "conflict_reasons": json.dumps(
                ["[조정 1회] hr conditional: 연봉 상한 초과"], ensure_ascii=False
            ),
            "special_notes": json.dumps(
                [{"category": "salary", "title": "희망 연봉 상한 초과"}],
                ensure_ascii=False,
            ),
            "decision_rules": json.dumps(
                ((rubrics or {}).get("voting_policy") or {}).get("decision_rules", {}),
                ensure_ascii=False,
            ),
        },
        "interview_questions": {
            "final_decision": "조건부합격",
            "decision_reason": "처우 협의 조건으로 조건부합격",
            "facts": json.dumps(sample_facts["facts"], ensure_ascii=False),
            "special_notes": json.dumps(
                [{"category": "salary", "title": "희망 연봉 상한 초과"}],
                ensure_ascii=False,
            ),
            "conflict_reasons": json.dumps(
                ["[조정 1회] 조정안: 연봉 협의"], ensure_ascii=False
            ),
        },
    }

    verified: dict[str, dict[str, Any]] = {}
    for key in DECISION_PROMPT_KEYS:
        rendered, name, version = session.render(key, **sample_vars[key])
        leftover = VAR_PATTERN.findall(rendered)
        if not rendered.strip() or leftover:
            raise ValueError(
                f"프롬프트 컴파일 검증 실패({name}): 미치환 변수 {leftover}"
            )
        verified[key] = {"name": name, "version": version, "length": len(rendered)}
    return verified


# 프롬프트 일괄 시드 및 왕복 검증: 직무별 6종 의사결정 프롬프트 등록 후 조회·컴파일 확인
def main(target_role: str = "backend", label: str = "production") -> dict[str, Any]:
    rubrics = load_json(RUBRICS_PATH) if RUBRICS_PATH.is_file() else None
    store = create_langfuse_prompt_store(cache_ttl_seconds=0)
    versions = seed_default_prompts(store, target_role=target_role, label=label)
    verified = verify_seeded_prompts(
        store, target_role=target_role, rubrics=rubrics, label=label
    )
    print(f"Langfuse 프롬프트 6종 등록·조회 검증 완료 ({target_role}):")
    for key, info in verified.items():
        print(f"  - {key}: {info['name']} v{info['version']} ({info['length']}자)")
    return {"seeded": versions, "verified": verified}


if __name__ == "__main__":
    main()
