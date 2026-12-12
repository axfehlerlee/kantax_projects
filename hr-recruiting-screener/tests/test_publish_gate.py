import uuid
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application import workflow_nodes
from hr_screener.application.prompts import mask_sensitive
from hr_screener.application.publishing import build_notion_payload
from hr_screener.application.screening import publish_run, run_screening
from hr_screener.application.human_review import review_run
from hr_screener.domain.review import supervisor_decide
from hr_screener.domain.briefing import (
    is_interview_candidate,
    meeting_reasons,
    open_checks,
    unconfirmed_facts,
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
    )
    store.claim(tid, "kant-hr", "synthetic-input")
    return run_screening(graph, candidate, tid, store, owner="kant-hr")


# ---------- Notion 자동 발행 조건 ----------


def test_conditional_pass_publishes_exactly_one_card(candidate, bands):
    store, notion, tid = MemoryRunStore(), FakeNotion(), str(uuid.uuid4())
    card = _screen(candidate, bands, notion, store, tid)
    assert card["decision"]["final_decision"] == "조건부합격"
    assert notion.create_calls == 0
    assert publish_run(tid, store, notion)["status"] == "not_approved"
    review_run(tid, store, "kant-hr", "approve", 0, confirmed=True, client=notion)
    card = store.load(tid)["dossier"]
    assert notion.create_calls == 1 and len(notion.pages) == 1
    assert card["notion_url"] == f"https://notion.example/{tid}:1"


def test_repeat_request_with_same_id_keeps_single_card(candidate, bands):
    store, notion, tid = MemoryRunStore(), FakeNotion(), str(uuid.uuid4())
    _screen(candidate, bands, notion, store, tid)
    _screen(candidate, bands, notion, store, tid)
    review_run(tid, store, "kant-hr", "approve", 0, confirmed=True)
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
    assert (
        is_interview_candidate(
            {"interview_eligible": False, "decision": {"final_decision": "합격"}}
        )
        is False
    )


# ---------- 면접관용 카드 내용 ----------


@pytest.fixture
def card(candidate, bands):
    return _screen(candidate, bands, FakeNotion(), MemoryRunStore(), str(uuid.uuid4()))


def _verify_first_fact(card, quote="원문 인용문"):
    card["facts"][0]["verified"] = True
    card["facts"][0]["evidence"] = [
        {"document_id": "resume.pdf", "page": 2, "quote": quote, "content_hash": "h"}
    ]


def test_meeting_reasons_quote_original_text_with_source(card):
    _verify_first_fact(card)
    reasons = meeting_reasons(card)
    assert len(reasons) == 1
    assert reasons[0]["quote"] == "원문 인용문"
    assert reasons[0]["source_text"] == "resume.pdf 2쪽"
    card["facts"][0]["verified"] = False
    assert meeting_reasons(card) == []


def test_unverified_quote_is_not_a_reason_but_listed_as_needs_check(card):
    # 검증 표시 없이 인용문·쪽 번호만 있는 사실은 근거로 올리지 않음
    fact = card["facts"][0]
    fact.pop("verified", None)
    fact.pop("evidence", None)
    fact["quote"] = "검증되지 않은 인용"
    fact["source"] = {"document": "resume.pdf", "page": 1}
    assert meeting_reasons(card) == []
    assert fact["statement"] in unconfirmed_facts(card)
    texts = [b["text"] for b in build_notion_payload(card, "t")["children"]]
    assert any(t == f"[원문 확인 필요] {fact['statement']}" for t in texts)
    assert not any("검증되지 않은 인용" in t for t in texts)
    # verified만 True이고 evidence가 없어도 근거가 아님
    fact["verified"] = True
    assert meeting_reasons(card) == []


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
        stance="conditional",
        reason="연봉 협의",
        conditions=["연봉 협의 가능 여부 확인"],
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
    _verify_first_fact(card, quote="가" * 1000)
    reason = meeting_reasons(card)[0]
    assert len(reason["quote"]) <= 301 and reason["quote"].endswith("…")


# ---------- 평가 미완료와 발행 ----------


def _fail_all_hr(monkeypatch):
    original = workflow_nodes.fake_opinion

    def patched(role, participant, round_no, resume_facts):
        opinion = original(role, participant, round_no, resume_facts)
        if role == "hr":
            opinion.update(status="failed")
        elif role == "tech":
            opinion.update(stance="approve", conditions=[])
        return opinion

    monkeypatch.setattr(workflow_nodes, "fake_opinion", patched)


def test_all_hr_failed_is_incomplete_and_never_published(candidate, bands, monkeypatch):
    _fail_all_hr(monkeypatch)
    store, notion, tid = MemoryRunStore(), FakeNotion(), str(uuid.uuid4())
    card = _screen(candidate, bands, notion, store, tid)
    assert card["decision"]["final_decision"] == "평가 미완료"
    assert card["interview_eligible"] is False
    # 자동 발행·수동 발행 모두 막히고 내부 저장·조회는 유지
    assert notion.create_calls == 0
    assert publish_run(tid, store, notion)["status"] == "not_eligible"
    assert notion.create_calls == 0
    assert store.load(tid)["status"] == "completed"


def test_supervisor_marks_incomplete_only_when_a_whole_role_is_missing():
    def op(role, p, status="ok", stance="approve"):
        return {
            "role": role,
            "participant": p,
            "status": status,
            "stance": stance,
            "conditions": [],
            "reason": "r",
        }

    tech = [op("tech", p) for p in ("codex", "claude_code", "gemini")]
    state = {
        "tech_review": {"opinions": tech},
        "hr_review": {"opinions": [op("hr", "codex", "failed"), op("hr", "gemini")]},
        "is_consensus": False,
        "reconciliation_attempts": 2,
    }
    # 한쪽 평가자가 일부만 실패하면 기존대로 남은 의견으로 판정
    assert supervisor_decide(state)["final_decision"] == "합격"
    state["hr_review"]["opinions"][1]["status"] = "failed"
    out = supervisor_decide(state)
    assert out["final_decision"] == "평가 미완료" and "HR" in out["decision_reason"]
    # 실무 과반 반대는 평가 미완료보다 우선해 불합격
    for o in tech[:2]:
        o["stance"] = "reject"
    assert supervisor_decide(state)["final_decision"] == "불합격"


def test_notion_checkbox_uses_the_same_rule_as_the_gate(card):
    legacy = {k: v for k, v in card.items() if k != "interview_eligible"}
    legacy["decision"] = {**card["decision"], "final_decision": "조건부합격"}
    props = build_notion_payload(legacy, "t")["properties"]
    assert is_interview_candidate(legacy) is True
    assert props["면접 대상"] is True


# ---------- Notion 발행 전 민감정보 마스킹 ----------

CONTACTS = ("leak@example.com", "010-1234-5678", "900101-1234567")


def _payload_text(card):
    return str(build_notion_payload(card, "11111111-1111-4111-8111-111111111111"))


def test_notion_payload_masks_contacts_in_every_text_field(card):
    leak = " ".join(CONTACTS)
    card["facts"][0]["statement"] += f" {leak}"
    card["facts"][0]["evidence"] = [
        {"document_id": "resume.pdf", "page": 1, "quote": f"원문 {leak}"}
    ]
    card["facts"][0]["verified"] = True
    card["tech_review"]["opinions"][0]["reason"] = leak
    card["hr_review"]["opinions"][0]["conditions"] = [leak]
    card["interview_questions"][0] = leak
    card["decision"]["decision_reason"] = leak
    card["special_notes"] = [{"severity": "high", "title": leak, "detail": leak}]

    text = _payload_text(card)

    assert not any(value in text for value in CONTACTS)
    for marker in ("[이메일]", "[전화번호]", "[주민번호]"):
        assert marker in text
    assert "11111111-1111-4111-8111-111111111111" in text
    # 내부 카드는 원문 유지
    assert card["decision"]["decision_reason"] == leak


def test_notion_masking_runs_before_long_quotes_are_clipped(card):
    quote = "가" * 292 + " 010-1234-5678"
    card["facts"][0]["verified"] = True
    card["facts"][0]["evidence"] = [
        {"document_id": "resume.pdf", "page": 1, "quote": quote}
    ]
    assert "010-12" not in _payload_text(card)


@pytest.mark.parametrize(
    "phone",
    [
        "010-1234-5678",
        "010.1234.5678",
        "010 1234 5678",
        "01012345678",
        "+82 10-1234-5678",
        "+82-10-1234-5678",
        "+82 (0)10-1234-5678",
        "+82 010-1234-5678",
        "+821012345678",
    ],
)
def test_mask_covers_common_phone_formats(phone):
    assert mask_sensitive(f"연락처 {phone} 끝") == "연락처 [전화번호] 끝"


@pytest.mark.parametrize(
    "plain",
    [
        "2019-2024 재직",
        "처리량 10,000건",
        "p95 120.5ms",
        "버전 1.2.3",
        "특허 10-2010-1234567",
        "사번 2010-1234-5678",
        "주문번호 20101234567890",
        "010-1234-56789",
    ],
)
def test_mask_leaves_ordinary_numbers_alone(plain):
    assert mask_sensitive(plain) == plain
