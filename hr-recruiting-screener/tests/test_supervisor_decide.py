import copy
from pathlib import Path

import pytest

from hr_screener.application.workflow_nodes import (
    review_hr,
    review_tech,
    verify_documents,
)
from hr_screener.domain.review import supervisor_decide
from hr_screener.infrastructure.config import load_json

FIXTURES = Path(__file__).parent.parent / "fixtures"
SALARY_CONDITION = "면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"


def make_state(candidate, **overrides):
    state = {
        "applicant_name": candidate["applicant_name"],
        "target_role": candidate["target_role"],
        "years_of_exp": candidate["years_of_exp"],
        "is_consensus": False,
        "reconciliation_attempts": 0,
        "final_decision": None,
        "decision_reason": None,
        "interview_questions": [],
        "conflict_reasons": [],
        "notion_url": None,
        "resume_facts": None,
        "tech_review": None,
        "hr_review": None,
    }
    state.update(overrides)
    return state


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


def reviewed_state(candidate, bands, **overrides):
    state = make_state(candidate, **overrides)
    state.update(verify_documents(state, candidate, bands))
    state.update(review_tech(state))
    state.update(review_hr(state))
    return state


def set_opinion(state, role_key, index, **fields):
    state[role_key]["opinions"][index].update(fields)


def test_baseline_case_is_conditional_pass(candidate, bands):
    state = reviewed_state(candidate, bands)
    result = supervisor_decide(state)
    assert result["final_decision"] == "조건부합격"
    assert SALARY_CONDITION in result["decision_reason"]


def test_all_approve_without_conditions_is_pass(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    state = reviewed_state(candidate, bands)
    assert supervisor_decide(state)["final_decision"] == "합격"


def test_two_tech_rejects_is_fail(candidate, bands):
    state = reviewed_state(candidate, bands)
    set_opinion(state, "tech_review", 0, stance="reject")
    set_opinion(state, "tech_review", 1, stance="reject")
    assert supervisor_decide(state)["final_decision"] == "불합격"


def test_one_tech_reject_is_not_fail(candidate, bands):
    state = reviewed_state(candidate, bands)
    set_opinion(state, "tech_review", 0, stance="reject")
    assert supervisor_decide(state)["final_decision"] == "조건부합격"


def test_three_total_rejects_is_fail(candidate, bands):
    state = reviewed_state(candidate, bands)
    set_opinion(state, "tech_review", 0, stance="reject")  # 실무 1명
    set_opinion(state, "hr_review", 0, stance="reject")
    set_opinion(state, "hr_review", 1, stance="reject")  # 전체 3명
    assert supervisor_decide(state)["final_decision"] == "불합격"


def test_decides_even_without_consensus_after_two_attempts(candidate, bands):
    state = reviewed_state(candidate, bands, reconciliation_attempts=2)
    result = supervisor_decide(state)
    assert result["final_decision"] == "조건부합격"
    assert "합의 미도달" in result["decision_reason"]
    assert "조정 2회" in result["decision_reason"]


def test_reason_reports_consensus_when_reached(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    state = reviewed_state(candidate, bands, is_consensus=True)
    assert "합의 도달" in supervisor_decide(state)["decision_reason"]


def test_failed_participant_is_excluded_and_reported(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    state = reviewed_state(candidate, bands)
    set_opinion(state, "tech_review", 0, status="failed", stance="reject")
    result = supervisor_decide(state)
    assert result["final_decision"] == "합격"  # 실패 의견은 집계에서 제외
    assert "집계 제외: tech/codex" in result["decision_reason"]


def test_no_valid_opinion_is_incomplete(candidate, bands):
    state = reviewed_state(candidate, bands)
    for key in ("tech_review", "hr_review"):
        for opinion in state[key]["opinions"]:
            opinion["status"] = "failed"
    result = supervisor_decide(state)
    assert result["final_decision"] == "평가 미완료"
    assert "실무, HR" in result["decision_reason"]


def test_returns_only_decision_fields_and_keeps_state(candidate, bands):
    state = reviewed_state(candidate, bands)
    before = copy.deepcopy(state)
    result = supervisor_decide(state)
    assert set(result) == {"final_decision", "decision_reason"}
    assert state == before
