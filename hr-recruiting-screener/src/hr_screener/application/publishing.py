from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Any

from hr_screener.application.ports import NotionClient, RunStore, ScreeningTracer
from hr_screener.application.prompts import mask_data
from hr_screener.domain.briefing import (
    is_interview_candidate,
    meeting_reasons,
    open_checks,
    screening_opinion_label,
    unconfirmed_facts,
)

from hr_screener.domain.human_review import can_share_briefing

CARD_VERSION = 1
PENDING_GRACE_SECONDS = 60


# 발행 식별자: 심사 ID와 카드 버전의 조합
def publish_key(thread_id: str, card_version: int = CARD_VERSION) -> str:
    return f"{thread_id}:{card_version}"


def _opinion_line(o: dict[str, Any]) -> str:
    conditions = f" / 조건: {', '.join(o['conditions'])}" if o.get("conditions") else ""
    return f"{o['participant']} · {o['stance']} · {o['reason']}{conditions}"


# 카드 → Notion 발행 데이터: 연락처·주민번호를 가린 뒤 속성과 본문 블록(팩트·평가·쟁점·질문) 구성
# 감사 기록 문단: 평가 방식·프롬프트 버전 (감사 정보가 없는 카드는 생략)
def _audit_blocks(audit: dict[str, Any] | None) -> list[dict[str, str]]:
    if not audit:
        return []
    versions = ", ".join(
        f"{key} v{version}" for key, version in audit["prompt_versions"].items()
    )
    mode = "실제 AI" if audit["mode"] == "cli" else "시연용 대역"
    resumed = (
        " (중단 후 재개: 앞 단계 버전은 다를 수 있음)" if audit.get("resumed") else ""
    )
    text = f"평가 방식: {mode} · 프롬프트: {versions}{resumed}"
    return [{"type": "paragraph", "text": text}]


def build_notion_payload(
    card: dict[str, Any], thread_id: str, card_version: int = CARD_VERSION
) -> dict[str, Any]:
    # 인용문을 자르기 전에 먼저 가림: 잘린 번호 일부가 남지 않도록 (원본 카드는 바꾸지 않음)
    card = mask_data(card)
    applicant = card["applicant"]
    decision = card["decision"]
    rec = card["reconciliation"]

    special_notes = card.get("special_notes") or []
    votes = card.get("vote_summary") or {}
    blocks: list[dict[str, str]] = [
        {"type": "heading_2", "text": "서류 심사 결과 (채용 결정 아님)"},
        {
            "type": "paragraph",
            "text": screening_opinion_label(decision["final_decision"]),
        },
    ]
    if votes:
        t = votes.get("tech", {})
        h = votes.get("hr", {})
        blocks.append(
            {
                "type": "paragraph",
                "text": (
                    f"다수결 집계: 실무(찬성 {t.get('approve', 0)} · 조건부 {t.get('conditional', 0)} · 반대 {t.get('reject', 0)}) / "
                    f"HR(찬성 {h.get('approve', 0)} · 조건부 {h.get('conditional', 0)} · 반대 {h.get('reject', 0)})"
                ),
            }
        )
    blocks.append({"type": "heading_2", "text": "만나는 이유 · 원문 근거"})
    reasons = meeting_reasons(card)
    if reasons:
        for r in reasons:
            blocks.append(
                {
                    "type": "bulleted_list_item",
                    "text": f"{r['statement']} — 원문 \"{r['quote']}\" ({r['source_text']})",
                }
            )
    else:
        blocks.append(
            {
                "type": "paragraph",
                "text": "원문 대조를 마친 근거 없음 — 이력서 원문을 직접 확인",
            }
        )
    for statement in unconfirmed_facts(card):
        blocks.append(
            {"type": "bulleted_list_item", "text": f"[원문 확인 필요] {statement}"}
        )
    blocks.append({"type": "heading_2", "text": "사람이 확인할 조건"})
    checks = open_checks(card)
    if checks:
        for c in checks:
            tag = "필수 확인" if c["severity"] == "high" else "주의"
            blocks.append(
                {
                    "type": "bulleted_list_item",
                    "text": f"[{tag}] {c['title']} — {c['detail']}",
                }
            )
    else:
        blocks.append({"type": "paragraph", "text": "남은 확인 조건 없음"})
    blocks.append({"type": "heading_2", "text": "면접 질문 3개"})
    blocks += [
        {"type": "numbered_list_item", "text": q} for q in card["interview_questions"]
    ]
    blocks.append({"type": "heading_2", "text": "특이사항 · 면접관 브리핑"})
    if special_notes:
        for note in special_notes:
            level = note.get("severity", "info").upper()
            blocks.append(
                {
                    "type": "bulleted_list_item",
                    "text": f"[{level}] {note['title']} — {note['detail']}",
                }
            )
    else:
        blocks.append({"type": "paragraph", "text": "기록된 특이사항 없음"})
    blocks.append({"type": "heading_2", "text": "확인한 사실"})
    for fact in card["facts"]:
        evidence = fact.get("evidence") or []
        place = (
            f" ({evidence[0]['document_id']} {evidence[0]['page']}쪽)"
            if evidence
            else " (근거 미확인)"
        )
        blocks.append(
            {"type": "bulleted_list_item", "text": f"{fact['statement']}{place}"}
        )
    check = card["salary_check"]
    blocks += [
        {"type": "heading_2", "text": "처우 조회"},
        {"type": "paragraph", "text": f"{check['status']} (상한 {check['cap']})"},
        {"type": "heading_2", "text": "실무 평가"},
        *[
            {"type": "bulleted_list_item", "text": _opinion_line(o)}
            for o in card["tech_review"]["opinions"]
        ],
        {"type": "heading_2", "text": "HR 평가"},
        *[
            {"type": "bulleted_list_item", "text": _opinion_line(o)}
            for o in card["hr_review"]["opinions"]
        ],
        {"type": "heading_2", "text": "의견 조정"},
        {
            "type": "paragraph",
            "text": f"조정 {rec['attempts']}회, 합의 {'도달' if rec['is_consensus'] else '미도달'}",
        },
        *[{"type": "bulleted_list_item", "text": r} for r in rec["reasons"]],
        *[
            {"type": "bulleted_list_item", "text": f"잔여 이견: {r}"}
            for r in rec["residual_disagreements"]
        ],
        {"type": "heading_2", "text": "심사 기록(내부)"},
        {"type": "paragraph", "text": decision["decision_reason"]},
        *_audit_blocks(card.get("audit")),
    ]
    review = card.get("human_review") or {}
    if review.get("status") == "approved":
        blocks.extend(
            [
                {"type": "heading_2", "text": "HR 공개 승인 (채용 결정 아님)"},
                {
                    "type": "paragraph",
                    "text": f"검토 시각: {review['reviewed_at']} · 인증 그룹: {review['reviewer']}",
                },
                {
                    "type": "paragraph",
                    "text": review.get("note")
                    or "원문 근거·확인 조건·질문 검토 후 공개 승인",
                },
            ]
        )
    return {
        "key": publish_key(thread_id, card_version),
        "properties": {
            "심사 ID": thread_id,
            "카드 버전": card_version,
            "지원자": applicant["name"],
            "직무": applicant["target_role"],
            "서류 심사 의견": screening_opinion_label(decision["final_decision"]),
            "면접 대상": is_interview_candidate(card),
            "합의 여부": rec["is_consensus"],
            "조정 횟수": rec["attempts"],
        },
        "children": blocks,
    }


def _result(
    status: str, row: dict[str, Any] | None = None, error: str | None = None
) -> dict[str, Any]:
    return {
        "status": status,
        "page_id": row.get("page_id") if row else None,
        "url": row.get("url") if row else None,
        "error": error,
    }


def _age_seconds(row: dict[str, Any]) -> float:
    return (datetime.now(timezone.utc) - row["updated_at"]).total_seconds()


# 카드 발행: 발행 식별자로 중복을 막고, 응답 유실 시 기존 페이지를 조회해 대조
# 반환 status: published·in_progress·needs_check·not_eligible·not_approved
def publish_card(
    card: dict[str, Any],
    thread_id: str,
    client: NotionClient,
    store: RunStore,
    card_version: int = CARD_VERSION,
    tracer: ScreeningTracer | None = None,
) -> dict[str, Any]:
    # 발행 조건: 대면 면접 후보만 발행 (불합격·판정 누락은 내부 저장만 유지)
    if not is_interview_candidate(card):
        return _result("not_eligible")
    if not can_share_briefing(card):
        return _result("not_approved")
    key = publish_key(thread_id, card_version)
    tool_cm = (
        tracer.observe_tool(
            name="publish-notion-card",
            input_data={
                "publish_key": key,
                "target_role": card["applicant"]["target_role"],
                "final_decision": card["decision"]["final_decision"],
            },
            metadata={"card_version": card_version},
        )
        if tracer is not None
        else nullcontext(None)
    )
    with tool_cm as obs:
        outcome = _publish_card_inner(card, thread_id, key, client, store, card_version)
        if obs is not None:
            level = "ERROR" if outcome["status"] == "needs_check" else None
            obs.update(
                output=outcome,
                level=level,
                status_message=outcome.get("error"),
            )
        return outcome


def _publish_card_inner(
    card: dict[str, Any],
    thread_id: str,
    key: str,
    client: NotionClient,
    store: RunStore,
    card_version: int,
) -> dict[str, Any]:
    created, row = store.claim_publication(key, thread_id, card_version)

    if not created:
        if row["status"] == "published":
            return _result("published", row)
        # 다른 발행이 막 시작된 경우: 중복 생성을 피하고 진행 중으로 응답
        if row["status"] == "pending" and _age_seconds(row) < PENDING_GRACE_SECONDS:
            return _result("in_progress", row)
        # 이전 시도가 불확실하게 끝난 경우: 기존 페이지부터 조회
        found = _safe_find(client, key)
        if found:
            store.save_publication(key, "published", found["page_id"], found.get("url"))
            return _result("published", store.load_publication(key))

    try:
        page = client.create_page(build_notion_payload(card, thread_id, card_version))
    except Exception as exc:
        # 응답 유실 가능성: 같은 발행 식별자의 페이지가 이미 생겼는지 확인
        found = _safe_find(client, key)
        if found:
            store.save_publication(key, "published", found["page_id"], found.get("url"))
            return _result("published", store.load_publication(key))
        error = type(exc).__name__
        store.save_publication(key, "needs_check", last_error=error)
        return _result("needs_check", store.load_publication(key), error)

    store.save_publication(key, "published", page["page_id"], page.get("url"))
    return _result("published", store.load_publication(key))


def _safe_find(client: NotionClient, key: str) -> dict[str, Any] | None:
    try:
        return client.find_page(key)
    except Exception:
        return None
