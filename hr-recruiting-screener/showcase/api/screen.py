"""Stateless portfolio endpoint. No PDF, text, identity or model credentials."""

import json
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from uuid import uuid4
from hr_screener.domain.state import make_initial_state
from hr_screener.infrastructure.graph.workflow import build_graph
from hr_screener.domain.review import PARTICIPANTS_BY_ROLE

ROOT = Path(__file__).resolve().parents[1]
CAT = json.loads((ROOT / "catalog.json").read_text())
AI = json.loads((ROOT / "opinions.json").read_text())
ROLES = ["backend", "da", "ai"]
BANDS = {
    "version": "portfolio-v1",
    "bands": [
        dict(role=r, min_years=a, max_years=b, max_salary=v * 10000)
        for r, a, b, v in [
            ("backend", 0, 2, 4800),
            ("backend", 2, 5, 6000),
            ("backend", 5, 99, 8500),
            ("da", 0, 99, 5000),
        ]
    ],
}
QS = [
    [
        "예약 요청이 중복될 때 API의 결과를 어떻게 일관되게 유지하겠습니까?",
        "해외 창고와 재고가 어긋나면 어떤 순서로 대조하겠습니까?",
        "통관 연동 장애를 발견하면 재발 방지까지 어떻게 진행하겠습니까?",
    ],
    [
        "SQL에서 항로별 운송 시간을 계산할 때 시차를 어떻게 보정하겠습니까?",
        "결항 건과 운송 중인 건을 지연율 분모에 어떻게 반영하겠습니까?",
        "물동량이 적은 노선의 이상치를 어떤 차트로 전달하겠습니까?",
    ],
    [
        "송장과 포장명세서의 수량이 다를 때 원문을 어떻게 대조하겠습니까?",
        "새 송장 서식에 대한 모델 성능을 어떻게 측정하겠습니까?",
        "폐기된 운송 지침이 검색되는 문제를 어떻게 해결하겠습니까?",
    ],
]


class Panel:
    generates_text = True

    def __init__(self, r, skills, notes):
        self.r, self.skills, self.notes = r, skills, notes

    def opinion(self, role, participant, round_no, resume_facts):
        i = PARTICIPANTS_BY_ROLE[role].index(participant) + (3 if role == "hr" else 0)
        criteria = CAT["roles"][self.r][1]
        status = resume_facts["salary_check"]["status"]
        reasons = [
            ("선택 항목 · " if j in self.skills else "추가로 설명할 항목 · ") + x
            for j, x in enumerate(criteria)
        ] + [
            "처우 · " + ("개별 협의" if self.r == 2 else status),
            "팀 과제에서 본인이 기여한 범위를 확인합니다.",
        ]
        conditions = []
        if i < 3 and not self.skills:
            conditions = ["직무 관련 사례 보충"]
        elif i == 3 and status == "초과":
            conditions = ["연봉 조정 가능 범위 확인"]
        elif i == 3 and self.r != 2 and status == "입력 부족":
            conditions = ["희망 연봉 협의"]
        elif i == 4 and len(self.skills) == 1:
            conditions = ["본인 기여 범위 확인"]
        return dict(
            role=role,
            participant=participant,
            round=round_no,
            stance="conditional" if conditions else "approve",
            reason=self.notes[i] if self.notes else reasons[i],
            conditions=conditions,
            evidence_refs=[],
            status="ok",
        )

    def response(
        self, role, participant, round_no, own, others, reconciliation_proposal=None
    ):
        if not reconciliation_proposal:
            return own
        issues = sorted({c for x in [own, *others] for c in x["conditions"]})
        return dict(
            own,
            stance="conditional" if issues else "approve",
            conditions=issues,
            round=round_no,
        )

    def propose(self, state, attempt):
        return None

    def draft_questions(self, state):
        if self.notes:
            return self.notes[5:]
        salary = state["resume_facts"]["salary_check"]["status"]
        first = next(iter(self.skills), 0)
        second = next(
            (x for x in range(3) if x not in self.skills and x != first),
            (first + 1) % 3,
        )
        return [
            QS[self.r][first],
            QS[self.r][second],
            (
                "희망 연봉의 근거와 조정 가능한 범위를 말씀해 주세요."
                if salary == "초과"
                else "팀에서 직접 맡은 일과 결과를 확인한 방법을 설명해 주세요."
            ),
        ]


def screen(data):
    if type(data) != dict:
        raise ValueError
    notes = None
    if set(data) == {"sample"}:
        i = data["sample"]
        if type(i) != int or not 0 <= i < len(CAT["samples"]):
            raise ValueError
        name, r, years, salary, skills, _ = CAT["samples"][i]
        notes = AI["rows"][i]
    elif set(data) == {"role", "years", "salary", "skills"}:
        name = "직접 체험"
        r, years, salary, skills = (
            data[k] for k in ("role", "years", "salary", "skills")
        )
        if (
            type(r) != int
            or r not in range(3)
            or type(years) != int
            or not 0 <= years <= 60
        ):
            raise ValueError
        if salary is not None and (
            type(salary) != int or not 1 <= salary <= 99999 or r == 2
        ):
            raise ValueError
        if (
            type(skills) != list
            or len(skills) > 3
            or any(type(x) != int or x not in range(3) for x in skills)
            or len(set(skills)) != len(skills)
        ):
            raise ValueError
    else:
        raise ValueError
    candidate = dict(
        applicant_name=name,
        target_role=ROLES[r],
        years_of_exp=years,
        expected_salary=salary * 10000 if salary else None,
        resume_facts=[
            dict(
                fact_id=str(j),
                statement=CAT["roles"][r][1][j],
                verified=False,
                category="self_report",
                evidence=[],
            )
            for j in skills
        ],
    )
    graph = build_graph(candidate, BANDS, agent_provider=Panel(r, skills, notes))
    stages = []
    for step in graph.stream(make_initial_state(candidate), stream_mode="updates"):
        stages.extend(step.keys())
        if "compose_card" in step:
            card = step["compose_card"]["card"]
    votes = [
        v for k in ("tech_review", "hr_review") for v in card[k]["initial_opinions"]
    ]
    cap = card["salary_check"]["cap"]
    return dict(
        run=str(uuid4()),
        stages=stages,
        source=AI["model"] if notes else "rules",
        rounds=card["reconciliation"]["attempts"],
        cap=cap // 10000 if cap else None,
        salaryStatus="개별 협의" if r == 2 else card["salary_check"]["status"],
        notes=[v["reason"] for v in votes],
        checks=sorted({c for v in votes for c in v["conditions"]}),
        questions=card["interview_questions"],
    )


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (
                not 0 < size <= 256
                or self.headers.get_content_type() != "application/json"
            ):
                raise ValueError
            data = json.loads(self.rfile.read(size))
            result = screen(data)
            code = 200
        except (ValueError, TypeError, RecursionError):
            code, result = 400, dict(error="invalid_input")
        except Exception:
            code, result = 503, dict(error="engine_unavailable")
        body = json.dumps(result, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

