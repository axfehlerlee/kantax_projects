import copy
from pathlib import Path

import pytest

from hr_screener.application.workflow_nodes import (
    review_hr,
    review_tech,
    verify_documents,
)
from hr_screener.domain.review import check_consensus, reconcile
from hr_screener.infrastructure.config import load_json

FIXTURES = Path(__file__).parent.parent / "fixtures"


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


def test_attempts_increase_by_one(candidate, bands):
    state = reviewed_state(candidate, bands)
    assert reconcile(state)["reconciliation_attempts"] == 1


def test_attempts_increase_from_existing_count(candidate, bands):
    state = reviewed_state(candidate, bands, reconciliation_attempts=1)
    assert reconcile(state)["reconciliation_attempts"] == 2


def test_returns_only_its_own_fields(candidate, bands):
    state = reviewed_state(candidate, bands)
    assert set(reconcile(state)) == {"conflict_reasons", "reconciliation_attempts"}


def test_does_not_touch_consensus_or_decision(candidate, bands):
    state = reviewed_state(candidate, bands)
    result = reconcile(state)
    assert "is_consensus" not in result
    assert "final_decision" not in result
    assert "decision_reason" not in result


def test_conflict_reason_groups_hr_participants(candidate, bands):
    state = reviewed_state(candidate, bands)
    reasons = reconcile(state)["conflict_reasons"]
    hr_lines = [r for r in reasons if "hr conditional" in r]
    assert len(hr_lines) == 1
    for name in ("codex", "gemini"):  # HR 참가자 2명
        assert name in hr_lines[0]
    assert "claude_code" not in hr_lines[0]  # claude_code는 HR 참가자가 아님
    assert "희망 연봉이 밴드 상한을 초과" in hr_lines[0]


def test_approving_tech_without_conditions_is_not_a_conflict(candidate, bands):
    state = reviewed_state(candidate, bands)
    reasons = reconcile(state)["conflict_reasons"]
    assert not any("tech" in r for r in reasons)


def test_last_reason_is_proposal_with_conditions(candidate, bands):
    state = reviewed_state(candidate, bands)
    last = reconcile(state)["conflict_reasons"][-1]
    assert last.startswith("[조정 1회] 조정안:")
    assert "연봉 범위 내 협의 가능 여부 확인" in last


def test_proposal_without_conditions(candidate, bands):
    candidate["expected_salary"] = 55_000_000  # 전원 approve, 조건 없음
    state = reviewed_state(candidate, bands)
    reasons = reconcile(state)["conflict_reasons"]
    assert reasons == ["[조정 1회] 조정안: 조건 없이 판정안 통일 요청"]


def test_lookup_failure_phrase_reaches_proposal(candidate, bands):
    state = reviewed_state(candidate, bands, target_role="data_engineer")
    last = reconcile(state)["conflict_reasons"][-1]
    assert "처우 확인 필요 — 사내 연봉 범위 재조회" in last


def test_reason_labels_follow_attempt_number(candidate, bands):
    state = reviewed_state(candidate, bands, reconciliation_attempts=1)
    assert all(r.startswith("[조정 2회]") for r in reconcile(state)["conflict_reasons"])


def test_does_not_mutate_state(candidate, bands):
    state = reviewed_state(candidate, bands, conflict_reasons=["기존 사유"])
    before = copy.deepcopy(state)
    reconcile(state)
    assert state == before
    assert state["conflict_reasons"] == ["기존 사유"]  # 누적은 상태 리듀서의 몫


def test_runs_after_failed_consensus_check(candidate, bands):
    state = reviewed_state(candidate, bands)
    assert check_consensus(state) == {"is_consensus": False}
    assert reconcile(state)["reconciliation_attempts"] == 1
