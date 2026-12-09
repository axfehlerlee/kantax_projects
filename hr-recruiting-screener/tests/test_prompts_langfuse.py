import json
from pathlib import Path

import pytest

from hr_screener.adapters.agents.cli_provider import CliAgentProvider, validate_opinion
from hr_screener.adapters.memory.prompt_store import MemoryPromptStore
from hr_screener.application.prompts import PromptSession, seed_default_prompts
from hr_screener.domain.errors import AgentResponseError
from hr_screener.domain.rubric import DECISION_PROMPT_KEYS, prompt_name_for
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import build_graph

FIXTURES = Path(__file__).parent.parent / "fixtures"
SALARY_CONDITION = "면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"


@pytest.fixture
def rubrics():
    return load_json(FIXTURES / "role_rubrics.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


def test_seed_and_pin_all_six_decision_prompts_even_after_new_version():
    store = MemoryPromptStore()
    versions = seed_default_prompts(store, "backend")
    assert set(versions) == set(DECISION_PROMPT_KEYS)
    assert all(v == 1 for v in versions.values())

    session = PromptSession(store, "backend")
    # 실행 도중 Langfuse에 새 버전(v2)이 배포되어도 진행 중인 세션은 v1 고정
    store.upsert(
        prompt_name_for("backend", "tech_opinion"),
        "새 버전 v2 {{participant}}",
        labels=("production",),
    )
    rendered, name, version = session.render(
        "tech_opinion",
        participant="codex",
        target_role="backend",
        rubric_checklist="[]",
        scoring_scale="{}",
        facts="[]",
        salary_check="{}",
    )
    assert name == "hr-screener/backend/tech-opinion"
    assert version == 1
    assert "새 버전 v2" not in rendered
    assert "칸트물류" in rendered


@pytest.mark.parametrize(
    "bad_extra",
    [
        {"score": 0},
        {"score": 6},
        {"score": True},
        {"score": "4"},
        {"checked_items": {"T1": "invalid"}},
        {"checked_items": ["T1"]},
        {"special_notes": "문자열"},
        {"special_notes": [123]},
    ],
)
def test_validate_opinion_rejects_invalid_rubric_fields(bad_extra):
    payload = {"stance": "approve", "reason": "좋음", **bad_extra}
    with pytest.raises(AgentResponseError):
        validate_opinion(payload, {"f1"})


def test_validate_opinion_accepts_score_checked_items_and_special_notes():
    parsed = validate_opinion(
        {
            "stance": "conditional",
            "reason": "처우 확인 필요",
            "conditions": [SALARY_CONDITION],
            "evidence_refs": ["f1"],
            "score": 3,
            "checked_items": {"H1": "warn", "H2": "pass"},
            "special_notes": ["  연봉 협의 의사 확인  ", ""],
        },
        {"f1"},
    )
    assert parsed["score"] == 3
    assert parsed["checked_items"] == {"H1": "warn", "H2": "pass"}
    assert parsed["special_notes"] == ["연봉 협의 의사 확인"]


def test_centralized_prompt_session_injects_rubric_and_reconciliation_proposal(
    rubrics, bands
):
    store = MemoryPromptStore()
    seed_default_prompts(store, "backend")
    session = PromptSession(store, "backend")
    candidate = load_json(FIXTURES / "candidate_backend.json")

    seen_prompts: list[str] = []
    traces: list[dict] = []

    def runner(participant: str, prompt: str) -> str:
        seen_prompts.append(prompt)
        # 1) 독립 평가: 실무는 찬성(4점), HR은 조건부(3점 + 특이사항)
        if "실무 평가자" in prompt and "토론이다" not in prompt:
            return json.dumps(
                {
                    "stance": "approve",
                    "score": 4,
                    "reason": "좌석 예약 API 구현 근거 충분",
                    "conditions": [],
                    "evidence_refs": ["f1"],
                    "checked_items": {"T1": "pass", "T2": "warn"},
                    "special_notes": ["동시성 충돌 재시도 전략 현장 검증 필요"],
                },
                ensure_ascii=False,
            )
        if "HR 평가자" in prompt and "토론이다" not in prompt:
            return json.dumps(
                {
                    "stance": "conditional",
                    "score": 3,
                    "reason": "희망 연봉 상한 초과",
                    "conditions": [SALARY_CONDITION],
                    "evidence_refs": [],
                    "checked_items": {"H1": "warn", "H2": "pass"},
                    "special_notes": ["연봉 범위 내 협의 의사 확인 필요"],
                },
                ensure_ascii=False,
            )
        # 2) 토론: 2회차(조정안 수신 후)에 실무도 조정안을 수용해 합의 도달
        if (
            "직전 조정안:" in prompt
            and SALARY_CONDITION in prompt
            and "2회차" in prompt
        ):
            return json.dumps(
                {
                    "stance": "conditional",
                    "score": 4,
                    "reason": "조정안을 수용해 조건부 진행 동의",
                    "conditions": [SALARY_CONDITION],
                    "evidence_refs": ["f1"],
                    "special_notes": ["동시성 충돌 재시도 전략 현장 검증 필요"],
                },
                ensure_ascii=False,
            )
        # 1회차 토론은 각자 입장 유지
        if "실무 평가자" in prompt:
            return json.dumps(
                {
                    "stance": "approve",
                    "score": 4,
                    "reason": "기술 역량 우수",
                    "conditions": [],
                    "evidence_refs": ["f1"],
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "stance": "conditional",
                "score": 3,
                "reason": "희망 연봉 상한 초과",
                "conditions": [SALARY_CONDITION],
                "evidence_refs": [],
            },
            ensure_ascii=False,
        )

    provider = CliAgentProvider(
        runner=runner, trace=traces.append, prompt_session=session, rubrics=rubrics
    )
    out = build_graph(candidate, bands, agent_provider=provider).invoke(
        make_initial_state(candidate)
    )

    # 1) 부서 체크리스트(T1~T4, H1~H4)가 독립 평가 프롬프트에 실제로 주입되었는지 확인
    assert any("T1" in p and "핵심 기술 스택 실증 확인" in p for p in seen_prompts)
    assert any("H2" in p and "근속 안정성" in p for p in seen_prompts)

    # 2) 2회차 토론 프롬프트에 직전 조정안이 주입되어 1회 조정 만에 합의 도달
    round2_prompts = [p for p in seen_prompts if "2회차 토론이다" in p]
    assert len(round2_prompts) == 5
    assert all(f"직전 조정안: {SALARY_CONDITION}" in p for p in round2_prompts)
    assert out["is_consensus"] is True
    assert out["reconciliation_attempts"] == 1
    assert out["final_decision"] == "조건부합격"

    # 3) 카드에 점수 요약·에이전트 특이사항이 반영되고, 트레이스에 Langfuse 프롬프트 이름·버전 기록
    card = out["card"]
    assert card["score_summary"] == {"tech_avg": 4.0, "hr_avg": 4.0}
    assert any("동시성 충돌 재시도 전략" in n["detail"] for n in card["special_notes"])
    assert all(t["prompt_version"] == 1 for t in traces)
    assert any(t["prompt_name"] == "hr-screener/backend/peer-debate" for t in traces)


def test_scenario_pass_and_reject_fixtures_behave_as_expected(bands):
    # S2: 이합의(5,500만 원, 부합) → 조정 0회 즉시 합격 + 면접 대상
    pass_candidate = load_json(FIXTURES / "candidate_pass.json")
    pass_out = build_graph(pass_candidate, bands).invoke(
        make_initial_state(pass_candidate)
    )
    assert pass_out["is_consensus"] is True
    assert pass_out["reconciliation_attempts"] == 0
    assert pass_out["final_decision"] == "합격"
    assert pass_out["card"]["interview_eligible"] is True
    assert pass_out["card"]["special_notes"] == []

    # S3: 박필터(미검증 사실 포함) → 근거 미확인 특이사항 자동 포착
    reject_candidate = load_json(FIXTURES / "candidate_reject.json")
    reject_out = build_graph(reject_candidate, bands).invoke(
        make_initial_state(reject_candidate)
    )
    assert any(n["category"] == "evidence" for n in reject_out["card"]["special_notes"])


def test_real_langfuse_text_prompt_client_works_with_adapter_and_verify(rubrics):
    from langfuse.api import Prompt_Text
    from langfuse.model import TextPromptClient

    from hr_screener.infrastructure.clients.langfuse_prompt_store import (
        LangfusePromptStore,
    )
    from hr_screener.infrastructure.entrypoints.seed_langfuse import (
        verify_seeded_prompts,
    )

    stored: dict[str, list[TextPromptClient]] = {}

    class SdkMimicClient:
        def create_prompt(self, *, name, type, prompt, labels):
            versions = stored.setdefault(name, [])
            client_prompt = TextPromptClient(
                Prompt_Text(
                    name=name,
                    version=len(versions) + 1,
                    prompt=prompt,
                    config={},
                    labels=list(labels),
                    tags=[],
                )
            )
            versions.append(client_prompt)
            return client_prompt

        def get_prompt(self, name, *, version=None, label=None, cache_ttl_seconds=None):
            versions = stored[name]
            if version is not None:
                return next(p for p in versions if p.version == version)
            return versions[-1]

    store = LangfusePromptStore(SdkMimicClient(), cache_ttl_seconds=0)
    seeded = seed_default_prompts(store, "backend")
    verified = verify_seeded_prompts(store, "backend", rubrics=rubrics)
    assert set(seeded) == set(DECISION_PROMPT_KEYS)
    assert set(verified) == set(DECISION_PROMPT_KEYS)
    assert all(
        info["version"] == 1 and info["length"] > 50 for info in verified.values()
    )


def test_load_dotenv_and_langfuse_settings(tmp_path, monkeypatch):
    from hr_screener.infrastructure.config import (
        get_langfuse_settings,
        load_dotenv_file,
    )

    env_file = tmp_path / ".env"
    env_file.write_text(
        'LANGFUSE_PUBLIC_KEY="pk-test"\n'
        "LANGFUSE_SECRET_KEY=sk-test\n"
        "LANGFUSE_BASE_URL=http://127.0.0.1:13000\n",
        encoding="utf-8",
    )
    for k in (
        "LANGFUSE_PUBLIC_KEY",
        "LANGFUSE_SECRET_KEY",
        "LANGFUSE_BASE_URL",
        "LANGFUSE_HOST",
    ):
        monkeypatch.delenv(k, raising=False)

    load_dotenv_file(env_file)
    assert get_langfuse_settings() == {
        "public_key": "pk-test",
        "secret_key": "sk-test",
        "base_url": "http://127.0.0.1:13000",
    }
