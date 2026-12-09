import uuid
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application import workflow_nodes
from hr_screener.application.publishing import build_notion_payload
from hr_screener.application.screening import publish_run, run_screening
from hr_screener.domain.briefing import (
    is_interview_candidate,
    meeting_reasons,
    open_checks,
)
from hr_screener.infrastructure.config import load_json
from hr_screener.infrastructure.graph.workflow import build_graph
from tests.test_notion import FakeNotion

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


def _reject_tech(monkeypatch):
    original = workflow_nodes.fake_opinion

    def patched(role, participant, round_no, resume_facts):
        opinion = original(role, participant, round_no, resume_facts)
        if role == "tech" and participant in ("codex", "gemini"):
            opinion.update(stance="reject", reason="기술 부적합")
        return opinion

    monkeypatch.setattr(workflow_nodes, "fake_opinion", patched)


def _screen(candidate, bands, notion, store, tid):
    graph = build_graph(
        candidate,
        bands,
        checkpointer=InMemorySaver(),
        notion_client=notion,
        run_store=store,
    )
    return run_screening(graph, candidate, tid, store, owner="kant-hr")


# ---------- Notion 자동 발행 조건 ----------


def test_conditional_pass_publishes_exactly_one_card(candidate, bands):
    store, notion, tid = MemoryRunStore(), FakeNotion(), str(uuid.uuid4())
    card = _screen(candidate, bands, notion, store, tid)
    assert card["decision"]["final_decision"] == "조건부합격"
    assert notion.create_calls == 1 and len(notion.pages) == 1
    assert card["notion_url"] == f"https://notion.example/{tid}:1"


def test_repeat_request_with_same_id_keeps_single_card(candidate, bands):
    store, notion, tid = MemoryRunStore(), FakeNotion(), str(uuid.uuid4())
    _screen(candidate, bands, notion, store, tid)
    _screen(candidate, bands, notion, store, tid)
    publish_run(tid, store, notion)
    assert notion.create_calls == 1 and len(notion.pages) == 1


def test_reject_is_stored_and_queryable_but_not_published(
    candidate, bands, monkeypatch
):
    _reject_tech(monkeypatch)
    store, notion, tid = MemoryRunStore(), FakeNotion(), str(uuid.uuid4())
    card = _screen(candidate, bands, notion, store, tid)
    assert card["decision"]["final_decision"] == "불합격"
    assert notion.create_calls == 0 and notion.pages == {}
    row = store.load(tid)
    assert row["status"] == "completed"
    assert row["dossier"]["decision"]["final_decision"] == "불합격"
    assert row["dossier"]["notion_url"] is None


def test_manual_publish_refuses_reject_even_without_eligible_key(
    candidate, bands, monkeypatch
):
    _reject_tech(monkeypatch)
    store, notion, tid = MemoryRunStore(), FakeNotion(), str(uuid.uuid4())
    _screen(candidate, bands, notion, store, tid)
    assert publish_run(tid, store, notion)["status"] == "not_eligible"

    # interview_eligible 키가 없는 이전 카드도 판정값(불합격)으로 거부
    row = store.load(tid)
    dossier = {k: v for k, v in row["dossier"].items() if k != "interview_eligible"}
    store.save(tid, "completed", "compose_card", dossier=dossier)
    assert publish_run(tid, store, notion)["status"] == "not_eligible"
    assert notion.create_calls == 0


def test_candidate_check_matches_screens_for_legacy_cards():
    legacy_pass = {"decision": {"final_decision": "조건부합격"}}
    legacy_reject = {"decision": {"final_decision": "불합격"}}
    assert is_interview_candidate(legacy_pass) is True
    assert is_interview_candidate(legacy_reject) is False
    # 키·판정이 모두 없거나 키가 False면 후보 아님
    assert is_interview_candidate({}) is False
    assert is_interview_candidate(None) is False
    assert is_interview_candidate({"interview_eligible": False}) is False
    assert is_interview_candidate(
        {"interview_eligible": False, "decision": {"final_decision": "합격"}}
    ) is False


# ---------- 면접관용 카드 내용 ----------


@pytest.fixture
def card(candidate, bands):
    return _screen(candidate, bands, FakeNotion(), MemoryRunStore(), str(uuid.uuid4()))


def test_meeting_reasons_quote_original_text_with_source(card):
    reasons = meeting_reasons(card)
    assert 1 <= len(reasons) <= 3
    for r in reasons:
        assert r["quote"] and r["source_text"]
    card["facts"][0]["verified"] = False
    card["facts"][0]["evidence"] = []
    assert card["facts"][0]["statement"] not in [
        r["statement"] for r in meeting_reasons(card)
    ]


def test_open_checks_include_evaluator_conditions_and_salary(card):
    checks = open_checks(card)
    conditions = {c["title"] for c in checks if c["kind"] == "condition"}
    expected = {
        c.strip()
        for o in card["tech_review"]["opinions"] + card["hr_review"]["opinions"]
        for c in o["conditions"]
    }
    assert conditions == expected
    assert any("연봉" in c["title"] for c in checks if c["kind"] == "note")


def test_open_checks_drop_conditional_only_disagreement_but_keep_with_reject(card):
    assert not any("평가 이견" in c["title"] for c in open_checks(card))
    card["tech_review"]["opinions"][0].update(stance="reject", reason="기술 부적합")
    assert any("평가 이견" in c["title"] for c in open_checks(card))


def test_notion_top_sections_follow_interviewer_order(card):
    blocks = build_notion_payload(card, "t")["children"]
    headings = [b["text"] for b in blocks if b["type"] == "heading_2"]
    assert headings[:4] == [
        "서류 심사 결과 (채용 결정 아님)",
        "만나는 이유 · 원문 근거",
        "사람이 확인할 조건",
        "면접 질문 3개",
    ]
    assert "최종 판정" not in headings


def test_notion_properties_carry_no_hiring_verdict(card):
    props = build_notion_payload(card, "t")["properties"]
    assert "최종 판정" not in props
    assert props["서류 심사 의견"] == "조건 확인 후 면접 진행"
    assert props["면접 대상"] is True


def test_open_checks_keep_concern_from_evaluator_without_conditions(card):
    # 한 평가자는 조건 없이 우려만 남기고 다른 평가자는 조건을 제시한 경우
    for o in card["tech_review"]["opinions"] + card["hr_review"]["opinions"]:
        o["conditions"] = []
        o["stance"] = "approve"
    card["tech_review"]["opinions"][0].update(
        stance="conditional", reason="경력 연수 우려", conditions=[]
    )
    card["hr_review"]["opinions"][0].update(
        stance="conditional", reason="연봉 협의", conditions=["연봉 협의 가능 여부 확인"]
    )
    card["special_notes"] = [
        {
            "category": "disagreement",
            "severity": "medium",
            "source": "reconciliation",
            "title": "평가 이견 · 조건부 의견 존재",
            "detail": "tech/codex conditional: 경력 연수 우려",
        }
    ]
    titles = [c["title"] for c in open_checks(card)]
    assert "평가 이견 · 조건부 의견 존재" in titles


def test_meeting_reasons_clip_long_quotes(card):
    card["facts"][0]["verified"] = True
    card["facts"][0]["evidence"] = [
        {"document_id": "resume.pdf", "page": 1, "quote": "가" * 1000}
    ]
    reason = meeting_reasons(card)[0]
    assert len(reason["quote"]) <= 301 and reason["quote"].endswith("…")
