import copy
from pathlib import Path

import pytest

from hr_screener.application.workflow_nodes import (
    review_hr,
    review_tech,
    verify_documents,
)
from hr_screener.domain.review import check_consensus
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


def set_all(state, **fields):
    """여섯 의견 전체에 같은 값을 덮어쓰는 테스트용 헬퍼"""
    for key in ("tech_review", "hr_review"):
        for opinion in state[key]["opinions"]:
            opinion.update(fields)


def test_conflict_between_tech_and_hr_is_not_consensus(candidate, bands):
    # 합성 사례: 실무 approve, HR conditional(처우 초과)
    state = reviewed_state(candidate, bands)
    assert check_consensus(state) == {"is_consensus": False}


def test_all_approve_without_conditions_is_consensus(candidate, bands):
    candidate["expected_salary"] = 55_000_000  # 밴드 안 → HR도 approve
    state = reviewed_state(candidate, bands)
    assert check_consensus(state) == {"is_consensus": True}


def test_same_stance_but_different_conditions_is_not_consensus(candidate, bands):
    state = reviewed_state(candidate, bands)
    set_all(state, stance="conditional")  # 실무는 조건 없음, HR은 조건 있음
    assert check_consensus(state) == {"is_consensus": False}


def test_same_stance_and_same_conditions_is_consensus(candidate, bands):
    state = reviewed_state(candidate, bands)
    set_all(state, stance="conditional", conditions=["연봉 협의 확인"])
    assert check_consensus(state) == {"is_consensus": True}


def test_condition_order_and_spaces_are_ignored(candidate, bands):
    state = reviewed_state(candidate, bands)
    set_all(state, stance="conditional", conditions=["A", "B"])
    state["hr_review"]["opinions"][0]["conditions"] = [" B", "A "]
    assert check_consensus(state) == {"is_consensus": True}


def test_failed_participant_blocks_consensus(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    state = reviewed_state(candidate, bands)
    state["tech_review"]["opinions"][1]["status"] = "failed"
    assert check_consensus(state) == {"is_consensus": False}


def test_missing_participant_blocks_consensus(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    state = reviewed_state(candidate, bands)
    state["hr_review"]["opinions"].pop()
    assert check_consensus(state) == {"is_consensus": False}


@pytest.mark.parametrize("missing", ["tech_review", "hr_review"])
def test_missing_review_is_not_consensus(candidate, bands, missing):
    state = reviewed_state(candidate, bands)
    state[missing] = None
    assert check_consensus(state) == {"is_consensus": False}


def test_returns_only_is_consensus_and_keeps_state(candidate, bands):
    state = reviewed_state(candidate, bands)
    before = copy.deepcopy(state)
    result = check_consensus(state)
    assert set(result) == {"is_consensus"}
    assert state == before
