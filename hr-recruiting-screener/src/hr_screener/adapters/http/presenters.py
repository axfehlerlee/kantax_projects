from typing import Any

from hr_screener.domain.briefing import (
    is_interview_candidate,
    meeting_reasons,
    open_checks,
    screening_opinion_label,
    unconfirmed_facts,
)
from hr_screener.domain.review import INCOMPLETE_DECISION

SEVERITY_LABELS = {"high": "필수 확인", "medium": "주의", "info": "참고"}
CATEGORY_LABELS = {
    "salary": "처우",
    "document": "문서",
    "evidence": "원문 근거",
    "disagreement": "평가 이견",
    "system": "시스템",
    "tech": "실무 메모",
    "hr": "HR 메모",
}


def _format_krw(amount: int | None) -> str:
    if amount is None:
        return "미확인"
    if amount % 10_000 == 0:
        return f"{amount // 10_000:,}만 원"
    return f"{amount:,}원"


def _vote_text(vote_summary: dict[str, dict[str, int]] | None) -> str:
    if not vote_summary:
        return "-"

    def _role_part(label: str, counts: dict[str, int]) -> str:
        pieces = []
        if counts.get("approve"):
            pieces.append(f"{counts['approve']}찬")
        if counts.get("conditional"):
            pieces.append(f"{counts['conditional']}조건")
        if counts.get("reject"):
            pieces.append(f"{counts['reject']}반")
        if counts.get("failed"):
            pieces.append(f"{counts['failed']}오류")
        return f"{label} {'·'.join(pieces) if pieces else '0'}"

    return (
        f"{_role_part('실무', vote_summary.get('tech', {}))} / "
        f"{_role_part('HR', vote_summary.get('hr', {}))}"
    )


# 목록 행 뷰 모델: 대면 면접 대상·다수결·특이사항 요약을 한 행으로 정규화
def summarize_run_row(row: dict[str, Any]) -> dict[str, Any]:
    card = row.get("dossier")
    if not card:
        return {
            "thread_id": row["thread_id"],
            "applicant_name": "-",
            "target_role": row.get("target_role") or "-",
            "years_of_exp": None,
            "status": row["status"],
            "current_stage": row.get("current_stage") or "-",
            "final_decision": None,
            "opinion_label": screening_opinion_label(None),
            "interview_eligible": False,
            "vote_text": "-",
            "special_notes": [],
            "high_note_count": 0,
        }

    applicant = card.get("applicant") or {}
    decision = (card.get("decision") or {}).get("final_decision")
    eligible = is_interview_candidate(card)
    notes = card.get("special_notes") or []
    return {
        "thread_id": row["thread_id"],
        "applicant_name": applicant.get("name") or "-",
        "target_role": applicant.get("target_role") or row.get("target_role") or "-",
        "years_of_exp": applicant.get("years_of_exp"),
        "status": row["status"],
        "current_stage": row.get("current_stage") or "-",
        "final_decision": decision,
        "opinion_label": screening_opinion_label(decision),
        "interview_eligible": eligible,
        "vote_text": _vote_text(card.get("vote_summary")),
        "special_notes": notes,
        "high_note_count": sum(1 for n in notes if n.get("severity") == "high"),
    }


# 목록 스코프 필터: 전체·최종 대면 면접 대상·서류 탈락 분류와 카운트 계산
def filter_runs_by_scope(
    rows: list[dict[str, Any]], scope: str = "all"
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    summaries = [summarize_run_row(r) for r in rows]
    finalists = [s for s in summaries if s["interview_eligible"]]
    rejected = [s for s in summaries if s["final_decision"] == "불합격"]
    pending = [
        s for s in summaries if s["final_decision"] in (None, INCOMPLETE_DECISION)
    ]
    counts = {
        "all": len(summaries),
        "finalists": len(finalists),
        "rejected": len(rejected),
        "pending": len(pending),
    }
    if scope == "finalists":
        return finalists, counts
    if scope == "rejected":
        return rejected, counts
    if scope == "pending":
        return pending, counts
    return summaries, counts


# 대면 면접관 브리핑 뷰 모델: 4단 화면(배너·특이사항·질문 3개 가이드·접이식 상세) 구성
def build_briefing_view(row: dict[str, Any]) -> dict[str, Any] | None:
    card = row.get("dossier")
    if not card:
        return None

    applicant = card["applicant"]
    salary_check = card["salary_check"]
    expected = applicant.get("expected_salary")
    cap = salary_check.get("cap")
    diff_text = None
    if salary_check["status"] == "초과" and expected is not None and cap is not None:
        diff_text = f"+{_format_krw(expected - cap)}"

    notes = [
        {
            **n,
            "severity_label": SEVERITY_LABELS.get(n.get("severity", "info"), "참고"),
            "category_label": CATEGORY_LABELS.get(
                n.get("category", ""), n.get("category", "")
            ),
        }
        for n in (card.get("special_notes") or [])
    ]

    # 질문 3개와 배경·근거 태그 연결
    facts = card.get("facts") or []
    first_source = None
    if facts:
        ev = facts[0].get("evidence") or []
        if ev:
            first_source = f"{ev[0]['document_id']} {ev[0]['page']}쪽"
        elif facts[0].get("source"):
            src = facts[0]["source"]
            first_source = f"{src['document']} {src['page']}쪽"

    q_meta = [
        ("원문 사실 · 설계 검증", first_source or "핵심 프로젝트 근거"),
        (
            "토론 쟁점 · 특이사항 확인",
            notes[0]["title"] if notes else "협업·조직 적합도 확인",
        ),
        ("서류 심사 후속", f"{screening_opinion_label(card['decision']['final_decision'])} 기준 확인"),
    ]
    questions = [
        {
            "index": idx + 1,
            "text": q,
            "tag": q_meta[idx][0] if idx < len(q_meta) else "면접 확인",
            "context": q_meta[idx][1] if idx < len(q_meta) else "",
        }
        for idx, q in enumerate(card.get("interview_questions") or [])
    ]

    return {
        "banner": {
            "name": applicant["name"],
            "target_role": applicant["target_role"],
            "years_of_exp": applicant.get("years_of_exp"),
            "expected_salary_text": _format_krw(expected),
            "cap_text": _format_krw(cap),
            "salary_status": salary_check["status"],
            "salary_diff_text": diff_text,
            "opinion_label": screening_opinion_label(
                card["decision"]["final_decision"]
            ),
            "decision_reason": card["decision"]["decision_reason"],
            "interview_eligible": is_interview_candidate(card),
            "vote_text": _vote_text(card.get("vote_summary")),
            "score_summary": card.get("score_summary") or {},
            "high_notes": [n for n in notes if n.get("severity") == "high"],
        },
        "meeting_reasons": meeting_reasons(card),
        "unconfirmed_facts": unconfirmed_facts(card),
        "open_checks": [
            {**c, "severity_label": SEVERITY_LABELS[c["severity"]]}
            for c in open_checks(card)
        ],
        "special_notes": notes,
        "question_guides": questions,
        "facts": facts,
        "tech_review": card["tech_review"],
        "hr_review": card["hr_review"],
        "reconciliation": card["reconciliation"],
        "notion_url": card.get("notion_url"),
        "audit": card.get("audit"),
    }
