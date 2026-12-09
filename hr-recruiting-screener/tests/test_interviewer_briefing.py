import uuid

from tests.test_api import HDR, body, make_app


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
    page = client.get(f"/view/{tid}", headers=HDR).text
    assert "① 왜 만나는가" in page and "원문:" in page
    assert "② 면접에서 확인할 조건" in page
    assert "③ 맞춤 질문 3개" in page
    assert page.index("① 왜") < page.index("② 면접") < page.index("③ 맞춤")
    assert "최종 판정" not in page and "채용 여부는 이 시스템에서 결정하지 않습니다" in page


def test_briefing_page_marks_unverified_facts_as_needs_source_check():
    client, store, _ = make_app()
    tid = str(uuid.uuid4())
    client.post("/v1/candidate/screen", json=body(tid), headers=HDR)
    row = store.load(tid)
    fact = row["dossier"]["facts"][0]
    fact.pop("evidence", None)
    fact["verified"] = False
    store.save(tid, "completed", "compose_card", dossier=row["dossier"])
    page = client.get(f"/view/{tid}", headers=HDR).text
    assert "원문 확인 필요" in page
