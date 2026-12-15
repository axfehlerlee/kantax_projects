import json
import time
import pytest
from fastapi.testclient import TestClient
from showcase.worker import create_app, evaluate, factory
from showcase.api.live import valid, forward

KEY = "a"*64
HEADERS = {"Authorization":"Bearer "+KEY,"X-Client":"b"*64}


def offline(who, prompt, timeout):
    if "면접 가이드 작성자" in prompt:
        return json.dumps({"interview_questions":[
            {"basis":"0","question":"맡은 범위와 설계 결정을 설명해 주세요."},
            {"basis":"salary" if prompt.count("salary_over") > 1 else "practice0","question":"협의할 수 있는 범위를 말씀해 주세요."},
            {"basis":"work","question":"협업하며 의견이 갈렸던 경험이 있나요?"}]})
    return json.dumps(dict(stance="approve",reason=who+" 검토",conditions=[],evidence_refs=[]))


@pytest.mark.parametrize("data",[{"sample":i} for i in range(7)]+[{"role":i,"skills":[1]} for i in range(3)])
def test_graph(data):
    out = evaluate(data,lambda s:None,offline)
    assert {n["model"] for n in out["notes"]}=={"claude_code","gemini","codex"}
    assert len(out["notes"])==5 and len(out["questions"])==3
    assert "peer_review" in out["stages"] and "compose_card" in out["stages"]


@pytest.mark.parametrize("data",[{"sample":True},{"sample":7},{"sample":1,"pdf":"x"},
    {"role":0,"skills":[1,1]},{"role":0,"skills":[1],"years":1},{"role":0,"skills":["x"]},
    {"role":False,"skills":[0]},{"role":1,"skills":[]},{"ticket":"a"*64}])
def test_allowlist(data):
    assert not valid(data)


@pytest.mark.parametrize("failure",[None,"codex","gemini","claude_code","questions"])
def test_api(failure):
    def runner(who,prompt,timeout):
        if who==failure or (failure=="questions" and "면접 가이드 작성자" in prompt):
            return "broken"
        return offline(who,prompt,timeout)
    with TestClient(create_app(KEY,runner)) as client:
        post = client.post
        url="/public/jobs"
        assert post(url,json={"sample":1}).status_code==403
        for path in ["/ops","/v1/candidate/screen","/v1/candidate/x/publish","/docs"]:
            assert post(path,headers=HEADERS).status_code==404
        assert post(url,headers=HEADERS,json={"sample":0,"name":"test"}).status_code==400
        res=post(url,headers=HEADERS,json={"sample":1})
        assert res.status_code==202
        assert post(url,headers=HEADERS,json={"sample":1}).status_code==429
        body={"ticket":res.json()["ticket"]}
        assert post("/public/status",headers={**HEADERS,"X-Client":"c"*64},json=body).status_code==404
        for _ in range(30):
            result=post("/public/status",headers=HEADERS,json=body).json()
            if result["state"] in ("failed","done"):
                break
            time.sleep(.05)
        if failure:
            assert result=={"state":"failed"}
        else:
            assert result["state"]=="done"
            assert "card" not in result["result"]


def test_off(monkeypatch):
    monkeypatch.delenv("SHOWCASE_ALLOW_PAID",raising=False)
    monkeypatch.delenv("SHOWCASE_ENABLED",raising=False)
    with pytest.raises(RuntimeError):
        factory()
    with pytest.raises(RuntimeError):
        forward({"sample":0},None,"127.0.0.1")


def test_bridge(monkeypatch):
    import http.client
    seen = []
    class Connection:
        def __init__(self, host, timeout):
            assert host=="worker.example.org"
        def request(self, method, path, body, headers):
            assert method=="POST" and headers["Authorization"]=="Bearer "+KEY
            assert "192.0.2.1" not in str(headers)
            seen.append((path,json.loads(body)))
        def getresponse(self):
            return self
        status=202
        def read(self,n):
            return b'{"state":"queued"}'
        def close(self):
            pass
    monkeypatch.setattr(http.client,"HTTPSConnection",Connection)
    monkeypatch.setenv("SHOWCASE_ENABLED","1")
    monkeypatch.setenv("SHOWCASE_WORKER_HOST","worker.example.org")
    monkeypatch.setenv("SHOWCASE_BRIDGE_KEY",KEY)
    forward({"role":1,"skills":[2]},None,"192.0.2.1")
    forward({}, "d"*64,"192.0.2.1")
    assert seen==[("/public/jobs",{"role":1,"skills":[2]}),("/public/status",{"ticket":"d"*64})]


def test_reconcile():
    def runner(who,prompt,timeout):
        if "합의 조정자" in prompt:
            return json.dumps({"selected_conditions":["협업 사례 확인"]})
        if "면접 가이드 작성자" in prompt:
            return offline(who,prompt,timeout)
        if who=="gemini" or "2회차 토론이다" in prompt:
            return json.dumps(dict(stance="conditional",reason="협업",conditions=["협업 사례 확인"]))
        return offline(who,prompt,timeout)
    result=evaluate({"sample":1},lambda s:None,runner)
    assert result["rounds"]>=1 and "협업 사례 확인" in result["checks"]


def test_one_time_trial(tmp_path):
    from showcase.trial_job import trial
    marker = tmp_path/"once.lock"
    assert len(trial(marker,offline)["notes"]) == 5
    with pytest.raises(FileExistsError):
        trial(marker,offline)


def test_gemini_outage_stops_before_other_calls():
    calls = []
    def unavailable(who, prompt, timeout):
        calls.append(who)
        raise RuntimeError("503")
    with pytest.raises(RuntimeError):
        evaluate({"sample": 1}, lambda _: None, unavailable)
    assert calls == ["gemini"]


def test_initial_gemini_review_not_duplicated():
    calls = []
    def record(who, prompt, timeout):
        calls.append(who)
        return offline(who, prompt, timeout)
    evaluate({"sample": 1}, lambda _: None, record)
    assert calls[0] == "gemini"
    assert len(calls) == 11  # five opinions, five debate responses, one draft


def test_pdf_to_all_roles_and_ticket(monkeypatch):
    from showcase.pdf_trial import sample_payload
    from showcase.api.live import forward
    import http.client
    from threading import Event

    payload = sample_payload()
    calls = []
    started, release = Event(), Event()
    def runner(who, prompt, timeout):
        calls.append((who,prompt))
        started.set()
        assert release.wait(3)
        return offline(who,prompt,timeout)

    monkeypatch.setenv("SHOWCASE_WORKER_HOST","worker.example.org")
    monkeypatch.setenv("SHOWCASE_BRIDGE_KEY",KEY)
    monkeypatch.setenv("SHOWCASE_ENABLED","1")
    ip = "192.0.2.14"
    with TestClient(create_app(KEY,runner)) as client:
        class Bridge:
            def __init__(self, host, timeout):
                assert host == "worker.example.org"
            def request(self, method, path, body, headers):
                assert ip not in str(headers)
                self.result=client.post(path, content=body, headers=headers)
                self.status=self.result.status_code
            def getresponse(self):
                return self
            def read(self,n):
                return self.result.content[:n]
            def close(self):
                pass
        monkeypatch.setattr(http.client,"HTTPSConnection",Bridge)
        assert forward({},None,ip,probe=True)==(200,{"ready":True,"roles":6})
        assert not calls
        status, receipt=forward(payload,None,ip)
        assert status==202
        ticket=receipt["ticket"]
        assert started.wait(3)
        running=forward({},ticket,ip)[1]
        assert running["panel"][2]["active"]=="opinion"
        assert "동기화" not in str(running)
        assert forward({},ticket,"192.0.2.15")[0]==404
        assert forward(payload,None,ip)[0]==429
        release.set()
        for _ in range(35):
            result=forward({},ticket,ip)[1]
            if result["state"]=="done":
                break
            time.sleep(.05)
        out=result["result"]
        assert len(calls)==11
        assert len(out["panel"])==6 and out["panel"][-1]["steps"]==["interview_questions"]
        assert all(x["steps"]==["opinion","response"] for x in out["panel"][:-1])
        assert len(out["notes"])==5 and len(out["questions"])==3
        assert payload["excerpts"][0]["text"] in out["questions"][0]
        assert all("이합의" not in p and "동기화" in p for _,p in calls)
        assert not {"final_decision","card","applicant","pdf"} & out.keys()


@pytest.mark.parametrize("mutation", [
    {"consent":False},{"consent":1},{"name":"개인정보"},{"pdf":"not allowed"},
    {"excerpts":[]},{"excerpts":[{"page":True,"text":"프로젝트를 설계했습니다"}]},
    {"excerpts":[{"page":21,"text":"프로젝트를 설계했습니다"}]},
    {"excerpts":[{"page":1,"text":"x"*181}]},
    {"excerpts":[{"page":1,"text":"문의 010-0000-1111"}]},
    {"excerpts":[{"page":1,"text":"email a@example.org"}]},
    {"excerpts":[{"page":1,"text":"개발 경험은 여기에", "url":"unknown"}]},
    {"excerpts":[{"page":1,"text":"중복 데이터 확인 중"}]*2},
])
def test_reject_private_or_invalid_excerpt(mutation):
    data={"role":0,"skills":[],"excerpts":[{"page":2,"text":"배차 API를 운영했습니다"}],"consent":True}
    assert valid(data)
    assert not valid({**data,**mutation})


def test_no_unrelated_first_question():
    def unrelated(who,prompt,timeout):
        return offline(who,prompt,timeout).replace('"basis": "0"', '"basis": "1"')
    with pytest.raises(RuntimeError,match="interview_questions/supervisor/claude_code"):
        evaluate({"role":0,"skills":[1],"excerpts":[{"page":1,"text":"배차 API를 운영했습니다"}],
                  "consent":True}, lambda _:None, unrelated)


def test_one_active_one_waiting_and_six_per_hour(monkeypatch):
    from threading import Event
    from types import SimpleNamespace
    from showcase import worker

    clock=[10000.]
    monkeypatch.setattr(worker, "time", SimpleNamespace(monotonic=lambda:clock[0]))
    started,release=Event(),Event()
    def held(*args):
        started.set()
        assert release.wait(4)
        return {}
    monkeypatch.setattr(worker,"evaluate",held)
    with TestClient(create_app(KEY,offline)) as client:
        def post(i,ticket=None):
            return client.post("/public/jobs" if ticket is None else "/public/status",
                json={"sample":1} if ticket is None else {"ticket":ticket},
                headers={**HEADERS,"X-Client":format(i,'064x')})
        def completed(i,ticket):
            for _ in range(15):
                if post(i,ticket).json()["state"]=="done":
                    return
                time.sleep(.02)
            pytest.fail("test job did not complete")
        a=post(1).json()["ticket"]
        assert started.wait(2)
        b=post(2).json()["ticket"]
        assert post(1,a).json()["state"]=="running"
        assert post(2,b).json()["state"]=="queued"
        assert post(3).status_code==429
        release.set()
        completed(1,a)
        completed(2,b)
        clock[0]+=599
        assert post(1).status_code==429
        clock[0]+=1
        for i in (1,3,4,5):
            res=post(i)
            assert res.status_code==202
            completed(i,res.json()["ticket"])
        assert post(6).status_code==429
        clock[0]+=300
        assert post(1,a).status_code==404
        clock[0]+=2699
        assert post(6).status_code==429
        clock[0]+=1
        assert post(6).status_code==202


def test_dual_pdf_six_distinct_roles_no_google():
    from showcase.pdf_trial import sample_payload
    calls=[]
    def record(who,prompt,timeout):
        assert who in ("codex","claude_code")
        assert "gemini" not in prompt.lower()
        calls.append((who,prompt))
        return offline(who,prompt,timeout)
    out=evaluate(sample_payload(),lambda _:None,record,dual=True)
    assert len(calls)==11 and len(out["notes"])==5 and len(out["questions"])==3
    assert [(x["seat"],x["model"]) for x in out["panel"]]==[
        ("implementation","codex"),("fit","claude_code"),("reliability","codex"),
        ("terms","codex"),("collaboration","claude_code"),("chair","claude_code")]
    assert all(("동기화" in p and "이번 역할의 검토 범위" in p) for _,p in calls)
    assert "gemini" not in str(out).lower()


def test_dual_two_rounds_limit_and_missing_role():
    from showcase.pdf_trial import sample_payload
    calls=[]
    def disagree(who,prompt,timeout):
        calls.append(who)
        if "합의 조정자" in prompt:
            return json.dumps({"selected_conditions":["기여 확인"]})
        if who=="codex":
            return json.dumps({"stance":"conditional","reason":"확인","conditions":["기여 확인"]})
        return offline(who,prompt,timeout)
    out=evaluate(sample_payload(),lambda _:None,disagree,dual=True)
    assert out["rounds"]==2 and len(calls)==23 and "gemini" not in calls
    assert out["panel"][-1]["steps"]==["reconcile","reconcile","interview_questions"]
    def fail(who,prompt,timeout):
        return "broken" if "이번 역할의 검토 범위 · 운영 중 장애" in prompt else offline(who,prompt,timeout)
    with pytest.raises(RuntimeError,match="opinion/tech/reliability"):
        evaluate(sample_payload(),lambda _:None,fail,dual=True)


def test_dual_probe_requires_only_two_clis(monkeypatch):
    import shutil
    monkeypatch.setenv("SHOWCASE_ALLOW_PAID","1")
    monkeypatch.setenv("SHOWCASE_BRIDGE_KEY",KEY)
    monkeypatch.delenv("GEMINI_API_KEY",raising=False)
    monkeypatch.setattr(shutil,"which",lambda x:x if x in {"claude","codex"} else None)
    with TestClient(factory()) as client:
        probe=client.post("/public/status",headers=HEADERS,json={"probe":1})
        assert probe.json()=={"ready":True,"roles":6,"profile":"dual-v1"}
