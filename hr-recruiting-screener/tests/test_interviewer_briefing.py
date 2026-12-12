import uuid

from fastapi.testclient import TestClient

from hr_screener.adapters.http.presenters import build_debate_rounds
from hr_screener.infrastructure.entrypoints.web import build_web_app
from tests.test_api import HDR, body, make_app, approve


def test_manual_publish_api_returns_409_for_reject():
    client, store, notion = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    row = store.load(tid)
    dossier = {**row["dossier"], "interview_eligible": False}
    store.save(tid, "completed", "compose_card", dossier=dossier)
    resp = client.post(f"/v1/candidate/{tid}/publish", headers=HDR)
    assert resp.status_code == 409
    assert resp.json()["status"] == "not_eligible"
    assert notion.create_calls == 0


def test_interviewer_board_hides_pending_and_rejected_but_ops_keeps_them():
    client, store, _ = make_app()
    ok, rej, pending = (str(uuid.uuid4()) for _ in range(3))
    client.post("/v1/candidate/screen", json=body(ok), headers=HDR)
    client.post("/v1/candidate/screen", json=body(rej), headers=HDR)
    row = store.load(rej)
    dossier = {**row["dossier"], "interview_eligible": False}
    dossier["decision"] = {**dossier["decision"], "final_decision": "불합격"}
    store.save(rej, "completed", "compose_card", dossier=dossier)
    store.claim(pending, "alice", "hash-pending")  # 평가 미완료(dossier 없음)

    approve(client, ok)
    board = client.get("/", headers=HDR).text
    assert ok in board and rej not in board and pending not in board
    assert client.get(f"/view/{rej}", headers=HDR).status_code == 403
    assert client.get(f"/view/{pending}", headers=HDR).status_code == 403

    ops_rej = client.get("/ops?scope=rejected", headers=HDR).text
    ops_pending = client.get("/ops?scope=pending", headers=HDR).text
    assert rej in ops_rej and pending in ops_pending
    assert client.get(f"/ops/view/{rej}", headers=HDR).status_code == 200


def test_incomplete_evaluation_card_is_hidden_from_interviewers_and_listed_as_pending():
    client, store, _ = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    row = store.load(tid)
    dossier = {**row["dossier"], "interview_eligible": False}
    dossier["decision"] = {**dossier["decision"], "final_decision": "평가 미완료"}
    store.save(tid, "completed", "compose_card", dossier=dossier)

    assert tid not in client.get("/", headers=HDR).text
    assert client.get(f"/view/{tid}", headers=HDR).status_code == 403
    pending = client.get("/ops?scope=pending", headers=HDR).text
    assert tid in pending and "평가 미완료" in pending
    assert tid not in client.get("/ops?scope=rejected", headers=HDR).text


def test_briefing_page_shows_reason_checks_questions_without_hiring_verdict():
    client, _, _ = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    approve(client, tid)
    page = client.get(f"/view/{tid}", headers=HDR).text
    assert "① 왜 만나는가" in page and "원문:" in page
    assert "② 면접에서 확인할 조건" in page
    assert "③ 맞춤 질문 3개" in page
    assert page.index("① 왜") < page.index("② 면접") < page.index("③ 맞춤")
    assert (
        "최종 판정" not in page
        and "채용 여부는 이 시스템에서 결정하지 않습니다" in page
    )


def test_briefing_page_marks_unverified_facts_as_needs_source_check():
    client, store, _ = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    row = store.load(tid)
    fact = row["dossier"]["facts"][0]
    fact.pop("evidence", None)
    fact["verified"] = False
    store.save(tid, "completed", "compose_card", dossier=row["dossier"])
    approve(client, tid)
    page = client.get(f"/view/{tid}", headers=HDR).text
    assert "원문 확인 필요" in page


def _opinion(participant, stance, round_no=1, status="ok", conditions=()):
    return {
        "role": "tech",
        "participant": participant,
        "round": round_no,
        "stance": stance,
        "reason": f"{participant} {stance}",
        "conditions": list(conditions),
        "status": status,
    }


def test_debate_rounds_compare_each_answer_with_the_previous_one():
    card = {
        "tech_review": {
            "initial_opinions": [
                _opinion("codex", "approve"),
                _opinion("gemini", "reject"),
            ],
            "responses": [
                _opinion("codex", "approve", 1),
                _opinion("gemini", "reject", 1, status="failed"),
                _opinion("codex", "conditional", 2, conditions=["확인"]),
                _opinion("gemini", "approve", 2),
            ],
        },
        "hr_review": {"initial_opinions": [], "responses": []},
        "reconciliation": {"reasons": ["[조정 1회] 조정안: 확인"]},
    }

    first, second, third = build_debate_rounds(card)

    assert first["title"] == "최초 독립 평가" and first["proposal"] is None
    assert [e["changed"] for e in second["entries"]] == [False, False]
    assert second["entries"][1]["failed"] is True
    assert third["proposal"] == "확인"
    codex, gemini = third["entries"]
    assert (codex["previous_label"], codex["stance_label"]) == ("찬성", "조건부")
    # 응답에 실패한 회차는 건너뛰고 마지막 의견과 비교
    assert (gemini["previous_label"], gemini["changed"]) == ("반대", True)


def test_debate_rounds_are_empty_for_cards_without_history():
    assert build_debate_rounds({"tech_review": {"opinions": []}}) == []


def test_briefing_page_shows_each_debate_round():
    client = TestClient(build_web_app())
    client.post("/login", data={"api_key": "demo-key"})
    ids = [
        part.split('"', 1)[0]
        for part in client.get("/ops").text.split("/ops/view/")[1:]
    ]
    pages = [client.get(f"/ops/view/{thread_id}").text for thread_id in ids]

    assert all("최초 독립 평가" in page for page in pages)
    # 조정안을 받아 의견을 바꾼 시연 사례
    changed = [page for page in pages if "의견 변경" in page]
    assert changed and "2회차 토론" in changed[0] and "검토한 조정안:" in changed[0]
    assert "조건부 → " in changed[0] or "찬성 → 조건부" in changed[0]
