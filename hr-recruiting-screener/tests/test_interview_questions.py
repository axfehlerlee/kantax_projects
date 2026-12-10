import copy
from pathlib import Path

import pytest

from hr_screener.application.workflow_nodes import (
    review_hr,
    review_tech,
    verify_documents,
)
from hr_screener.domain.review import (
    DECISION_QUESTIONS,
    generate_interview_questions,
    supervisor_decide,
    validate_interview_questions,
)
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


def decided_state(candidate, bands, **overrides):
    state = make_state(candidate, **overrides)
    state.update(verify_documents(state, candidate, bands))
    state.update(review_tech(state))
    state.update(review_hr(state))
    state.update(supervisor_decide(state))
    return state


def test_baseline_case_returns_exactly_three_questions(candidate, bands):
    state = decided_state(candidate, bands)
    questions = generate_interview_questions(state)["interview_questions"]
    assert len(questions) == 3
    assert all(q.strip() for q in questions)


def test_question_one_cites_fact_and_source(candidate, bands):
    state = decided_state(candidate, bands)
    q1 = generate_interview_questions(state)["interview_questions"][0]
    assert "좌석 예약 API를 구현했다" in q1
    assert "resume.pdf" in q1
    assert "2쪽" in q1


def test_question_two_carries_salary_condition(candidate, bands):
    state = decided_state(candidate, bands)
    q2 = generate_interview_questions(state)["interview_questions"][1]
    assert SALARY_CONDITION in q2


def test_question_two_carries_lookup_failure_phrase(candidate, bands):
    state = decided_state(candidate, bands, target_role="data_engineer")
    q2 = generate_interview_questions(state)["interview_questions"][1]
    assert "처우 확인 필요 — 사내 연봉 범위 재조회" in q2


def test_question_two_falls_back_without_conditions(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    state = decided_state(candidate, bands)
    q2 = generate_interview_questions(state)["interview_questions"][1]
    assert "협업" in q2


@pytest.mark.parametrize("salary_condition", ["연봉 협의 가능 여부 확인", None])
def test_salary_is_asked_even_with_many_conditions(candidate, bands, salary_condition):
    state = decided_state(candidate, bands)
    conditions = [f"가 확인 조건 {n}" for n in range(6)]
    if salary_condition:
        conditions.append(salary_condition)
    for opinion in state["tech_review"]["opinions"] + state["hr_review"]["opinions"]:
        opinion["conditions"] = []
    state["tech_review"]["opinions"][0]["conditions"] = conditions
    _, q2, q3 = generate_interview_questions(state)["interview_questions"]
    assert q2.endswith(" 등") and q2.count("확인") <= 5
    if salary_condition:
        assert salary_condition in q2 and "사내 상한" not in q3
    else:
        assert "사내 상한" in q3


def test_question_three_follows_decision(candidate, bands):
    state = decided_state(candidate, bands)
    assert state["final_decision"] == "조건부합격"
    q3 = generate_interview_questions(state)["interview_questions"][2]
    assert q3 == DECISION_QUESTIONS["조건부합격"]


@pytest.mark.parametrize("decision", ["합격", "조건부합격", "불합격"])
def test_every_decision_path_gets_three_questions(candidate, bands, decision):
    state = decided_state(candidate, bands)
    state["final_decision"] = decision
    questions = generate_interview_questions(state)["interview_questions"]
    assert len(questions) == 3
    assert questions[2] == DECISION_QUESTIONS[decision]


def test_empty_facts_uses_generic_question_one(candidate, bands):
    state = decided_state(candidate, bands)
    state["resume_facts"]["facts"] = []
    questions = generate_interview_questions(state)["interview_questions"]
    assert len(questions) == 3
    assert "이력서의" not in questions[0]


def test_missing_decision_raises(candidate, bands):
    state = decided_state(candidate, bands)
    state["final_decision"] = None
    with pytest.raises(ValueError):
        generate_interview_questions(state)


def test_returns_only_interview_questions_and_keeps_state(candidate, bands):
    state = decided_state(candidate, bands)
    before = copy.deepcopy(state)
    result = generate_interview_questions(state)
    assert set(result) == {"interview_questions"}
    assert state == before


@pytest.mark.parametrize(
    "questions",
    [
        [],
        ["a", "b"],
        ["a", "b", "c", "d"],
        ["a", "b", ""],
        ["a", "b", "   "],
        ["a", "b", None],
    ],
    ids=["empty", "two", "four", "blank", "spaces", "none"],
)
def test_validate_rejects_invalid_questions(questions):
    with pytest.raises(ValueError):
        validate_interview_questions(questions)


def test_validate_accepts_three_filled_questions():
    validate_interview_questions(["a", "b", "c"])


# ---------- 질문 3: 후보별 후속 질문 ----------


def _fact(statement, page=1, verified=True):
    fact = {
        "fact_id": f"f-{page}",
        "statement": statement,
        "source": {"document": "resume.pdf", "page": page},
        "verified": verified,
    }
    if verified:
        fact["evidence"] = [
            {"document_id": "resume.pdf", "page": page, "quote": statement}
        ]
    return fact


def _q3(candidate, bands, facts, salary=None, conditions=None, decision=None):
    state = decided_state(candidate, bands)
    state["resume_facts"]["facts"] = facts
    if salary is not None:
        state["resume_facts"]["salary_check"] = salary
    if conditions is not None:
        for o in state["tech_review"]["opinions"] + state["hr_review"]["opinions"]:
            o["conditions"] = list(conditions)
    if decision:
        state["final_decision"] = decision
    return generate_interview_questions(state)["interview_questions"][2]


def test_question_three_asks_about_unverified_fact_first(candidate, bands):
    q3 = _q3(
        candidate,
        bands,
        [_fact("결제 시스템 설계"), _fact("재고 서비스 운영", 2, verified=False)],
    )
    assert "재고 서비스 운영" in q3 and "원문 근거를 찾지 못했습니다" in q3


def test_question_three_uses_salary_gap_when_conditions_do_not_cover_it(
    candidate, bands
):
    q3 = _q3(
        candidate,
        bands,
        [_fact("결제 시스템 설계")],
        salary={"status": "초과", "cap": 60_000_000, "policy_version": "v1"},
        conditions=["동시성 경험 확인"],
    )
    assert "사내 상한 60,000,000원" in q3 and "조정 가능한 범위" in q3


def test_question_three_skips_salary_when_a_condition_already_covers_it(
    candidate, bands
):
    q3 = _q3(
        candidate,
        bands,
        [_fact("결제 시스템 설계"), _fact("재고 서비스 운영", 2)],
        salary={"status": "초과", "cap": 60_000_000, "policy_version": "v1"},
        conditions=["연봉 범위 내 협의 가능 여부 확인"],
    )
    assert "재고 서비스 운영" in q3 and "가장 어려웠던 기술적 판단" in q3


@pytest.mark.parametrize("decision", ["합격", "조건부합격", "불합격"])
def test_question_three_fallback_never_asks_about_hiring_judgment(
    candidate, bands, decision
):
    q3 = _q3(candidate, bands, [_fact("결제 시스템 설계")], decision=decision)
    assert q3 == DECISION_QUESTIONS[decision]
    assert "입사 여부" not in q3 and "채용" not in q3


def test_question_three_does_not_repeat_the_fact_question_one_already_asks(
    candidate, bands
):
    # 첫 사실이 미확인이어도 질문 1이 이미 다루므로 질문 3은 같은 사실을 묻지 않음
    facts = [_fact("결제 시스템 설계", verified=False)]
    q3 = _q3(candidate, bands, facts, decision="합격")
    assert "결제 시스템 설계" not in q3
    assert q3 == DECISION_QUESTIONS["합격"]


def test_question_three_treats_missing_verification_as_needing_source_check(
    candidate, bands
):
    legacy = {
        "fact_id": "f-2",
        "statement": "재고 서비스 운영",
        "source": {"document": "resume.pdf", "page": 2},
    }
    q3 = _q3(candidate, bands, [_fact("결제 시스템 설계"), legacy])
    assert "재고 서비스 운영" in q3 and "원문 근거를 찾지 못했습니다" in q3
