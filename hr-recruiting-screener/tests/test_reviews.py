from pathlib import Path

import pytest

from hr_screener.application.workflow_nodes import (
    review_hr,
    review_tech,
    verify_documents,
)
from hr_screener.domain.review import HR_PARTICIPANTS, TECH_PARTICIPANTS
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


def state_with_facts(candidate, bands, **overrides):
    state = make_state(candidate, **overrides)
    state.update(verify_documents(state, candidate, bands))
    return state


def test_each_role_uses_its_own_participants(candidate, bands):
    state = state_with_facts(candidate, bands)
    tech = review_tech(state)["tech_review"]["opinions"]
    hr = review_hr(state)["hr_review"]["opinions"]
    assert [o["participant"] for o in tech] == list(TECH_PARTICIPANTS)
    assert [o["participant"] for o in hr] == list(HR_PARTICIPANTS)


def test_nodes_return_only_their_own_field(candidate, bands):
    state = state_with_facts(candidate, bands)
    assert set(review_tech(state)) == {"tech_review"}
    assert set(review_hr(state)) == {"hr_review"}


def test_tech_cites_fact_ids(candidate, bands):
    state = state_with_facts(candidate, bands)
    for o in review_tech(state)["tech_review"]["opinions"]:
        assert o["evidence_refs"] == ["f1"]


def test_hr_over_cap_is_conditional(candidate, bands):
    state = state_with_facts(candidate, bands)
    for o in review_hr(state)["hr_review"]["opinions"]:
        assert o["stance"] == "conditional"
        assert o["conditions"]


def test_hr_lookup_failure_records_required_phrase(candidate, bands):
    state = state_with_facts(candidate, bands, target_role="data_engineer")
    for o in review_hr(state)["hr_review"]["opinions"]:
        assert o["conditions"] == ["처우 확인 필요 — 사내 연봉 범위 재조회"]


def test_round_follows_reconciliation_attempts(candidate, bands):
    state = state_with_facts(candidate, bands, reconciliation_attempts=2)
    assert review_tech(state)["tech_review"]["round"] == 3


def test_does_not_mutate_state(candidate, bands):
    state = state_with_facts(candidate, bands)
    before = {k: v for k, v in state.items()}
    review_tech(state)
    review_hr(state)
    assert state == before


def test_total_is_five_reviewers_plus_one_supervisor():
    from hr_screener.domain.review import REVIEWER_COUNT, SUPERVISOR

    assert REVIEWER_COUNT == 5
    assert (len(TECH_PARTICIPANTS), len(HR_PARTICIPANTS)) == (3, 2)
    assert SUPERVISOR  # 위원장은 평가자 집계에 포함되지 않는 별도 1명
