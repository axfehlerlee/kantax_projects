import copy
from collections import Counter
from pathlib import Path

import pytest

from hr_screener.application import workflow_nodes
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import (
    MAX_RECONCILIATION,
    build_graph,
    route_after_consensus,
    route_after_supervisor,
)

FIXTURES = Path(__file__).parent.parent / "fixtures"
LOOKUP_FAILED_PHRASE = "처우 확인 필요 — 사내 연봉 범위 재조회"
SALARY_CONDITION = "면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


def run(candidate, bands, **overrides):
    state = make_initial_state(candidate)
    state.update(overrides)
    return build_graph(candidate, bands).invoke(state)


def node_sequence(candidate, bands):
    graph = build_graph(candidate, bands)
    sequence = []
    for chunk in graph.stream(make_initial_state(candidate), stream_mode="updates"):
        sequence.extend(chunk.keys())
    return sequence


def patch_opinions(monkeypatch, override):
    """override(role, participant, round_no, opinion) -> 수정된 opinion (가짜 응답 교체용)"""
    original = workflow_nodes.fake_opinion

    def patched(role, participant, round_no, resume_facts):
        opinion = original(role, participant, round_no, resume_facts)
        return override(role, participant, round_no, opinion)

    monkeypatch.setattr(workflow_nodes, "fake_opinion", patched)


def patch_responses(monkeypatch, override):
    """override(role, participant, round_no, response) -> 수정된 response (토론 응답 교체용)"""
    original = workflow_nodes.fake_response

    def patched(role, participant, round_no, own, others):
        return override(
            role,
            participant,
            round_no,
            original(role, participant, round_no, own, others),
        )

    monkeypatch.setattr(workflow_nodes, "fake_response", patched)


def approve_hr_from_round(round_limit):
    def override(role, participant, round_no, response):
        if role == "hr" and round_no >= round_limit:
            response.update(stance="approve", conditions=[], reason="조정안 수용")
        return response

    return override


# ---------- 분기 함수 ----------


@pytest.mark.parametrize(
    "facts, expected",
    [(None, "document_screening"), ({"facts": []}, "peer_review")],
)
def test_route_after_supervisor(candidate, facts, expected):
    state = make_initial_state(candidate)
    state["resume_facts"] = facts
    assert route_after_supervisor(state) == expected


@pytest.mark.parametrize(
    "consensus, attempts, expected",
    [
        (True, 0, "supervisor_decide"),
        (False, 0, "reconcile"),
        (False, 1, "reconcile"),
        (False, 2, "supervisor_decide"),
        (True, 2, "supervisor_decide"),
    ],
)
def test_route_after_consensus(candidate, consensus, attempts, expected):
    state = make_initial_state(candidate)
    state.update(is_consensus=consensus, reconciliation_attempts=attempts)
    assert route_after_consensus(state) == expected


# ---------- 전체 경로 ----------


def test_first_round_consensus_skips_reconciliation(candidate, bands):
    candidate["expected_salary"] = 55_000_000
    out = run(candidate, bands)
    assert out["is_consensus"] is True
    assert out["reconciliation_attempts"] == 0
    assert out["conflict_reasons"] == []
    assert out["final_decision"] == "합격"
    assert len(out["interview_questions"]) == 3


def test_consensus_after_one_reconciliation(candidate, bands, monkeypatch):
    patch_responses(monkeypatch, approve_hr_from_round(2))
    out = run(candidate, bands)
    assert out["is_consensus"] is True
    assert out["reconciliation_attempts"] == 1
    assert out["tech_review"]["round"] == 2
    assert out["final_decision"] == "합격"
    assert len(out["conflict_reasons"]) == 2  # 1회차 조정의 사유와 조정안만
    assert "합의 도달" in out["decision_reason"]
    assert len(out["interview_questions"]) == 3


def test_baseline_case_stops_at_two_reconciliations(candidate, bands):
    out = run(candidate, bands)
    assert out["reconciliation_attempts"] == MAX_RECONCILIATION == 2
    assert out["is_consensus"] is False  # 실제 합의 여부 유지
    assert out["final_decision"] == "조건부합격"
    assert SALARY_CONDITION in out["decision_reason"]
    assert "합의 미도달" in out["decision_reason"]
    assert "조정 2회" in out["decision_reason"]
    assert out["tech_review"]["round"] == 3
    assert len(out["interview_questions"]) == 3


def test_conflict_reasons_accumulate_without_duplicates(candidate, bands):
    out = run(candidate, bands)
    reasons = out["conflict_reasons"]
    assert len(reasons) == 4
    assert len(set(reasons)) == 4
    assert Counter(r.split("]")[0] for r in reasons) == {"[조정 1회": 2, "[조정 2회": 2}


def test_lookup_failure_path(candidate, bands):
    candidate["target_role"] = "data_engineer"
    out = run(candidate, bands)
    assert out["resume_facts"]["salary_check"]["status"] == LOOKUP_FAILED_PHRASE
    assert out["final_decision"] == "조건부합격"
    assert LOOKUP_FAILED_PHRASE in out["decision_reason"]
    assert LOOKUP_FAILED_PHRASE in out["interview_questions"][1]


def test_majority_tech_reject_is_fail_and_still_gets_questions(
    candidate, bands, monkeypatch
):
    def override(role, participant, round_no, opinion):
        if role == "tech" and participant in ("codex", "gemini"):
            opinion.update(stance="reject", reason="기술 부적합")
        return opinion

    patch_opinions(monkeypatch, override)
    out = run(candidate, bands)
    assert out["final_decision"] == "불합격"
    assert len(out["interview_questions"]) == 3


# ---------- 실행 순서 ----------


def test_documents_run_once_and_facts_are_reused(candidate, bands):
    sequence = node_sequence(candidate, bands)
    counts = Counter(sequence)
    assert counts["document_screening"] == 1
    assert counts["peer_review"] == 3  # 최초 평가 + 재심의 2회
    assert counts["reconcile"] == 2
    assert counts["check_consensus"] == 3


def test_every_path_ends_with_decision_questions_card(candidate, bands):
    sequence = node_sequence(candidate, bands)
    expected_tail = [
        "supervisor_decide",
        "generate_interview_questions",
        "compose_card",
    ]
    assert sequence[-3:] == expected_tail

    candidate["expected_salary"] = 55_000_000
    sequence = node_sequence(candidate, bands)
    assert sequence[-3:] == expected_tail


def test_decision_happens_exactly_once(candidate, bands):
    assert Counter(node_sequence(candidate, bands))["supervisor_decide"] == 1


# ---------- 입력 보존 ----------


def test_initial_state_and_fixtures_are_not_mutated(candidate, bands):
    state = make_initial_state(candidate)
    before_state = copy.deepcopy(state)
    before_candidate = copy.deepcopy(candidate)
    before_bands = copy.deepcopy(bands)
    build_graph(candidate, bands).invoke(state)
    assert state == before_state
    assert candidate == before_candidate
    assert bands == before_bands


def test_initial_state_has_all_fourteen_fields(candidate):
    state = make_initial_state(candidate)
    assert len(state) == 14
    assert state["is_consensus"] is False
    assert state["reconciliation_attempts"] == 0
    assert state["interview_questions"] == []
    assert state["conflict_reasons"] == []
