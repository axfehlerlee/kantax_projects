import copy
import json
from pathlib import Path

import pytest

from hr_screener.domain import review as domain_review
from hr_screener.domain.card import (
    collect_special_notes,
    compose_card,
    summarize_scores,
    summarize_votes,
)
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import build_graph

FIXTURES = Path(__file__).parent.parent / "fixtures"
SALARY_CONDITION = "면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


def run(candidate, bands):
    return build_graph(candidate, bands).invoke(make_initial_state(candidate))


def test_graph_output_contains_card(candidate, bands):
    out = run(candidate, bands)
    assert out["card"] is not None


def test_card_covers_every_blueprint_area(candidate, bands):
    card = run(candidate, bands)["card"]
    assert set(card) == {
        "applicant",
        "facts",
        "salary_check",
        "document",
        "tech_review",
        "hr_review",
        "reconciliation",
        "decision",
        "interview_questions",
        "notion_url",
        "human_review",
        "interview_eligible",
        "vote_summary",
        "score_summary",
        "special_notes",
    }


def test_card_applicant_summary(candidate, bands):
    applicant = run(candidate, bands)["card"]["applicant"]
    assert applicant == {
        "name": candidate["applicant_name"],
        "target_role": "backend",
        "years_of_exp": 3.0,
        "expected_salary": 65_000_000,
    }


def test_card_facts_keep_source(candidate, bands):
    fact = run(candidate, bands)["card"]["facts"][0]
    assert fact["source"] == {"document": "resume.pdf", "page": 2}


def test_card_baseline_case_decision_and_residual(candidate, bands):
    card = run(candidate, bands)["card"]
    assert card["decision"]["final_decision"] == "조건부합격"
    assert SALARY_CONDITION in card["decision"]["decision_reason"]
    assert card["salary_check"]["status"] == "초과"
    rec = card["reconciliation"]
    assert rec["attempts"] == 2
    assert rec["is_consensus"] is False
    assert len(rec["reasons"]) == 4
    assert len(rec["residual_disagreements"]) == 2  # HR 두 명의 조건부 의견
    assert all(r.startswith("hr/") for r in rec["residual_disagreements"])


def test_card_without_residual_when_consensus(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    card = run(candidate, bands)["card"]
    assert card["reconciliation"]["is_consensus"] is True
    assert card["reconciliation"]["residual_disagreements"] == []
    assert card["decision"]["final_decision"] == "합격"


def test_card_has_exactly_three_questions(candidate, bands):
    assert len(run(candidate, bands)["card"]["interview_questions"]) == 3


def test_card_is_json_serializable(candidate, bands):
    card = run(candidate, bands)["card"]
    assert json.loads(json.dumps(card, ensure_ascii=False)) == card


def test_card_does_not_share_objects_with_state(candidate, bands):
    out = run(candidate, bands)
    out["card"]["interview_questions"].append("추가")
    out["card"]["facts"][0]["statement"] = "변경"
    assert len(out["interview_questions"]) == 3
    assert out["resume_facts"]["facts"][0]["statement"] != "변경"


def test_compose_card_returns_only_card_and_keeps_state(candidate, bands):
    out = run(candidate, bands)
    before = copy.deepcopy(out)
    result = compose_card(out)
    assert set(result) == {"card"}
    assert out == before


@pytest.mark.parametrize(
    "questions",
    [[], ["a", "b"], ["a", "b", "c", "d"], ["a", "b", ""], ["a", "b", "  "]],
    ids=["empty", "two", "four", "blank", "spaces"],
)
def test_compose_card_rejects_invalid_questions(candidate, bands, questions):
    out = run(candidate, bands)
    out["interview_questions"] = questions
    with pytest.raises(ValueError):
        compose_card(out)


def test_compose_card_requires_decision(candidate, bands):
    out = run(candidate, bands)
    out["final_decision"] = None
    with pytest.raises(ValueError):
        compose_card(out)


def test_invalid_questions_stop_the_graph(candidate, bands, monkeypatch):
    monkeypatch.setattr(
        domain_review,
        "generate_interview_questions",
        lambda state: {"interview_questions": ["a", "b"]},
    )
    with pytest.raises(ValueError):
        run(candidate, bands)


def test_summarize_votes_counts_roles_and_failures():
    tech = [
        {"status": "ok", "stance": "approve"},
        {"status": "ok", "stance": "reject"},
        {"status": "failed", "stance": "approve"},  # 실패는 stance와 무관하게 failed
    ]
    hr = [
        {"status": "ok", "stance": "conditional"},
        {"status": "ok", "stance": "weird"},  # 허용 외 stance도 failed
    ]
    summary = summarize_votes(tech, hr)
    assert summary == {
        "tech": {"approve": 1, "conditional": 0, "reject": 1, "failed": 1},
        "hr": {"approve": 0, "conditional": 1, "reject": 0, "failed": 1},
        "total": {"approve": 1, "conditional": 1, "reject": 1, "failed": 2},
    }


def test_summarize_votes_empty_keeps_zero_keys():
    zero = {"approve": 0, "conditional": 0, "reject": 0, "failed": 0}
    assert summarize_votes([], []) == {"tech": zero, "hr": zero, "total": zero}


def test_card_vote_summary_and_special_notes_for_baseline_case(candidate, bands):
    card = run(candidate, bands)["card"]
    assert card["interview_eligible"] is True
    assert card["vote_summary"] == {
        "tech": {"approve": 3, "conditional": 0, "reject": 0, "failed": 0},
        "hr": {"approve": 0, "conditional": 2, "reject": 0, "failed": 0},
        "total": {"approve": 3, "conditional": 2, "reject": 0, "failed": 0},
    }
    notes = card["special_notes"]
    assert [n["category"] for n in notes] == ["salary", "disagreement"]
    assert [n["severity"] for n in notes] == ["high", "medium"]
    assert "+5,000,000원" in notes[0]["detail"]


def test_card_no_special_notes_when_all_approve_within_band(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    card = run(candidate, bands)["card"]
    assert card["interview_eligible"] is True
    assert card["vote_summary"]["total"] == {
        "approve": 5,
        "conditional": 0,
        "reject": 0,
        "failed": 0,
    }
    assert card["special_notes"] == []


def test_card_not_interview_eligible_when_rejected(candidate, bands):
    out = run(candidate, bands)
    out["final_decision"] = "불합격"
    card = compose_card(out)["card"]
    assert card["interview_eligible"] is False


def test_collect_special_notes_covers_all_triggers_and_order(candidate, bands):
    out = run(candidate, bands)
    out["resume_facts"]["expected_salary"] = None
    out["resume_facts"]["salary_check"] = {
        "cap": None,
        "status": "처우 확인 필요 — 사내 연봉 범위 재조회",
        "bands_version": None,
    }
    out["resume_facts"]["document"] = {"name": "scan.pdf", "status": "needs_ocr"}
    out["resume_facts"]["facts"][0]["verified"] = False
    out["tech_review"]["opinions"][0]["special_notes"] = [
        "  동시성 테스트 확인 필요  ",
        "",
    ]
    out["hr_review"]["opinions"][0]["special_notes"] = [
        "동시성 테스트 확인 필요",  # 중복 제거 확인
        "최근 2년간 잦은 이직 사유 확인",
    ]
    out["hr_review"]["opinions"][1]["status"] = "failed"

    notes = collect_special_notes(out)
    assert [n["severity"] for n in notes] == [
        "high",
        "high",
        "medium",
        "medium",
        "medium",
        "info",
        "info",
    ]
    categories = [n["category"] for n in notes]
    assert categories == [
        "salary",
        "document",
        "evidence",
        "disagreement",
        "system",
        "tech",
        "hr",
    ]
    assert "처우 확인 필요 — 사내 연봉 범위 재조회" in notes[0]["title"]
    assert "scan.pdf" in notes[1]["detail"]
    assert "hr/gemini" in notes[4]["detail"]
    assert [n["detail"] for n in notes[-2:]] == [
        "동시성 테스트 확인 필요",
        "최근 2년간 잦은 이직 사유 확인",
    ]


def test_summarize_scores_averages_valid_int_scores():
    tech = [
        {"status": "ok", "score": 4},
        {"status": "ok", "score": 5},
        {"status": "failed", "score": 1},
    ]
    hr = [
        {"status": "ok", "score": 3},
        {"status": "ok"},
    ]
    assert summarize_scores(tech, hr) == {"tech_avg": 4.5, "hr_avg": 3.0}
    assert summarize_scores([{"status": "ok"}], []) == {
        "tech_avg": None,
        "hr_avg": None,
    }
