import copy
from collections import Counter
from pathlib import Path

import pytest

from hr_screener.application import workflow_nodes
from hr_screener.application.workflow_nodes import (
    debate_hr,
    debate_tech,
    review_hr,
    review_tech,
    verify_documents,
)
from hr_screener.domain.review import check_consensus
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import build_graph

FIXTURES = Path(__file__).parent.parent / "fixtures"
SALARY_REASON = "희망 연봉이 밴드 상한을 초과"


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


def reviewed_state(candidate, bands, **overrides):
    state = make_initial_state(candidate)
    state.update(overrides)
    state.update(verify_documents(state, candidate, bands))
    state.update(review_tech(state))
    state.update(review_hr(state))
    return state


def count_calls(monkeypatch, name):
    calls = Counter()
    original = getattr(workflow_nodes, name)

    def wrapper(*args, **kwargs):
        calls[name] += 1
        return original(*args, **kwargs)

    monkeypatch.setattr(workflow_nodes, name, wrapper)
    return calls


def test_one_response_per_valid_reviewer(candidate, bands):
    state = reviewed_state(candidate, bands)
    tech = debate_tech(state)["tech_review"]
    hr = debate_hr(state)["hr_review"]
    assert [r["participant"] for r in tech["responses"]] == [
        "codex",
        "claude_code",
        "gemini",
    ]
    assert [r["participant"] for r in hr["responses"]] == ["codex", "gemini"]


def test_each_reviewer_reads_all_four_other_opinions(candidate, bands):
    state = reviewed_state(candidate, bands)
    responses = (
        debate_tech(state)["tech_review"]["responses"]
        + debate_hr(state)["hr_review"]["responses"]
    )
    for r in responses:
        assert len(r["responds_to"]) == 4
        assert (
            f"{r['role']}/{r['participant']}" not in r["responds_to"]
        )  # 자기 자신 제외


def test_responses_cover_both_same_role_and_opposite_role(candidate, bands):
    state = reviewed_state(candidate, bands)
    codex_tech = debate_tech(state)["tech_review"]["responses"][0]
    assert {"tech/claude_code", "tech/gemini", "hr/codex", "hr/gemini"} == set(
        codex_tech["responds_to"]
    )
    codex_hr = debate_hr(state)["hr_review"]["responses"][0]
    assert {"hr/gemini", "tech/codex", "tech/claude_code", "tech/gemini"} == set(
        codex_hr["responds_to"]
    )


def test_tech_acknowledges_hr_salary_issue(candidate, bands):
    state = reviewed_state(candidate, bands)
    for r in debate_tech(state)["tech_review"]["responses"]:
        assert SALARY_REASON in r["acknowledged_issues"]


def test_hr_acknowledges_peer_hr_issue_but_not_approving_tech(candidate, bands):
    state = reviewed_state(candidate, bands)
    for r in debate_hr(state)["hr_review"]["responses"]:
        assert r["acknowledged_issues"] == [SALARY_REASON]  # 승인 의견은 쟁점이 아님


def test_default_debate_keeps_every_stance(candidate, bands):
    state = reviewed_state(candidate, bands)
    for key, node in (("tech_review", debate_tech), ("hr_review", debate_hr)):
        review = node(state)[key]
        assert review["opinions"] == state[key]["opinions"]


def test_initial_opinions_are_preserved(candidate, bands):
    state = reviewed_state(candidate, bands)
    review = debate_hr(state)["hr_review"]
    assert review["initial_opinions"] == state["hr_review"]["opinions"]


def test_nodes_return_only_own_field_and_keep_state(candidate, bands):
    state = reviewed_state(candidate, bands)
    before = copy.deepcopy(state)
    assert set(debate_tech(state)) == {"tech_review"}
    assert set(debate_hr(state)) == {"hr_review"}
    assert state == before


def test_failed_participant_gets_no_response_and_is_not_read(candidate, bands):
    state = reviewed_state(candidate, bands)
    state["tech_review"]["opinions"][0]["status"] = "failed"  # tech/codex
    tech = debate_tech(state)["tech_review"]
    assert [r["participant"] for r in tech["responses"]] == ["claude_code", "gemini"]
    assert tech["opinions"][0]["status"] == "failed"
    hr = debate_hr(state)["hr_review"]
    assert all("tech/codex" not in r["responds_to"] for r in hr["responses"])
    assert all(len(r["responds_to"]) == 3 for r in hr["responses"])


def test_changed_stance_in_debate_reaches_consensus_check(
    candidate, bands, monkeypatch
):
    # 토론에서 실무가 HR의 조건을 수용 → 다섯 명이 같은 판정안과 조건을 가짐
    condition = "면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"

    def override(role, participant, round_no, response):
        if role == "tech":
            response.update(stance="conditional", conditions=[condition])
        return response

    original = workflow_nodes.fake_response
    monkeypatch.setattr(
        workflow_nodes,
        "fake_response",
        lambda *a, **k: override(a[0], a[1], a[2], original(*a, **k)),
    )
    state = reviewed_state(candidate, bands)
    assert check_consensus(state) == {"is_consensus": False}  # 토론 전
    state.update(debate_tech(state))
    state.update(debate_hr(state))
    assert check_consensus(state) == {"is_consensus": True}  # 토론 후


def test_graph_first_round_runs_five_evaluations_and_five_responses(
    candidate, bands, monkeypatch
):
    candidate["expected_salary"] = 55_000_000
    opinions = count_calls(monkeypatch, "fake_opinion")
    responses = count_calls(monkeypatch, "fake_response")
    build_graph(candidate, bands).invoke(make_initial_state(candidate))
    assert opinions["fake_opinion"] == 5
    assert responses["fake_response"] == 5


def test_graph_baseline_case_makes_twenty_calls_in_total(candidate, bands, monkeypatch):
    opinions = count_calls(monkeypatch, "fake_opinion")
    responses = count_calls(monkeypatch, "fake_response")
    build_graph(candidate, bands).invoke(make_initial_state(candidate))
    assert opinions["fake_opinion"] == 5  # 독립 평가는 최초 1회만
    assert responses["fake_response"] == 15  # 최초 토론 + 재심의 2회
    assert (
        opinions["fake_opinion"] + responses["fake_response"] == 20
    )  # 설계상 최대 호출 수


def test_responses_accumulate_across_rounds_with_round_numbers(candidate, bands):
    out = build_graph(candidate, bands).invoke(make_initial_state(candidate))
    tech = out["tech_review"]
    assert len(tech["responses"]) == 9  # 3명 × 3회
    assert Counter(r["round"] for r in tech["responses"]) == {1: 3, 2: 3, 3: 3}
    assert len(out["hr_review"]["responses"]) == 6  # 2명 × 3회
    assert tech["round"] == 3


def test_initial_opinions_survive_all_rounds_in_graph(candidate, bands):
    out = build_graph(candidate, bands).invoke(make_initial_state(candidate))
    assert all(o["round"] == 1 for o in out["tech_review"]["initial_opinions"])
    assert all(o["round"] == 3 for o in out["tech_review"]["opinions"])


def test_card_carries_debate_records(candidate, bands):
    out = build_graph(candidate, bands).invoke(make_initial_state(candidate))
    assert len(out["card"]["tech_review"]["responses"]) == 9
    assert len(out["card"]["hr_review"]["responses"]) == 6
