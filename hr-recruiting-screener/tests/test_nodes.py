from pathlib import Path

import pytest

from hr_screener.application.workflow_nodes import verify_documents
from hr_screener.domain.salary import SalaryStatus
from hr_screener.infrastructure.config import load_json

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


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


def test_over_cap_candidate(candidate, bands):
    result = verify_documents(make_state(candidate), candidate, bands)
    check = result["resume_facts"]["salary_check"]
    assert check["cap"] == 60_000_000
    assert check["status"] == SalaryStatus.OVER.value


def test_lookup_failure_candidate(candidate, bands):
    state = make_state(candidate, target_role="data_engineer")
    result = verify_documents(state, candidate, bands)
    check = result["resume_facts"]["salary_check"]
    assert check["cap"] is None
    assert check["status"] == SalaryStatus.LOOKUP_FAILED.value


def test_returns_only_resume_facts(candidate, bands):
    result = verify_documents(make_state(candidate), candidate, bands)
    assert set(result) == {"resume_facts"}  # 판정·합의 필드는 다른 노드의 책임


def test_does_not_mutate_state(candidate, bands):
    state = make_state(candidate)
    before = dict(state)
    verify_documents(state, candidate, bands)
    assert state == before


def test_facts_keep_source(candidate, bands):
    result = verify_documents(make_state(candidate), candidate, bands)
    fact = result["resume_facts"]["facts"][0]
    assert fact["source"] == {"document": "resume.pdf", "page": 2}
