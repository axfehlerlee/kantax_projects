import json
from typing import Any

from hr_screener.domain.salary import SalaryStatus

SALARY_CONDITION = "면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"
SALARY_MISSING_CONDITION = "희망 연봉 확인 필요"


def _extract_after(prompt: str, marker: str) -> dict[str, Any]:
    _, sep, tail = prompt.partition(marker)
    if not sep:
        return {}
    decoder = json.JSONDecoder()
    value, _ = decoder.raw_decode(tail.lstrip())
    return value if isinstance(value, dict) else {}


# 로컬 시연용 결정적 평가 실행기: 외부 API 없이 체크리스트·점수·조정안 수용 흐름을 재현
def demo_runner(participant: str, prompt: str) -> str:
    is_debate = "토론이다" in prompt
    is_tech = "실무 평가자" in prompt
    facts_section = prompt.split("검증된 팩트(JSON):", 1)[-1]

    if not is_debate and is_tech:
        if '"verified": false' in facts_section:
            if participant in ("codex", "claude_code"):
                return json.dumps(
                    {
                        "stance": "reject",
                        "score": 2,
                        "reason": "시니어 핵심 분산 설계 주장의 원문 근거 미확인",
                        "conditions": [],
                        "evidence_refs": [],
                        "checked_items": {
                            "T1": "fail",
                            "T2": "fail",
                            "T3": "warn",
                            "T4": "unknown",
                        },
                        "special_notes": [
                            "이력서 핵심 분산 결제 설계 주장의 원문 근거 미확인 — 시니어 기준 미달"
                        ],
                    },
                    ensure_ascii=False,
                )
            return json.dumps(
                {
                    "stance": "conditional",
                    "score": 3,
                    "reason": "원문 근거 보강 시 추가 검토 여지 존재",
                    "conditions": ["실무 과제 또는 포트폴리오 추가 제출 필요"],
                    "evidence_refs": [],
                    "checked_items": {
                        "T1": "warn",
                        "T2": "warn",
                        "T3": "warn",
                        "T4": "unknown",
                    },
                },
                ensure_ascii=False,
            )
        if "좌석 예약 API" in facts_section:
            return json.dumps(
                {
                    "stance": "approve",
                    "score": 4,
                    "reason": "좌석 예약 API(낙관적 락) 구현 근거가 직무와 부합해 기술 면접 제안",
                    "conditions": [],
                    "evidence_refs": ["f1"],
                    "checked_items": {
                        "T1": "pass",
                        "T2": "warn",
                        "T3": "pass",
                        "T4": "unknown",
                    },
                    "special_notes": [
                        "좌석 예약 API의 동시 충돌 재시도 전략·트래픽 규모 현장 검증 필요"
                    ],
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "stance": "approve",
                "score": 5,
                "reason": "물류 배차·재고 동기화 API 설계와 3년 안정 운영 근거가 명확함",
                "conditions": [],
                "evidence_refs": ["f1", "f2"],
                "checked_items": {
                    "T1": "pass",
                    "T2": "pass",
                    "T3": "pass",
                    "T4": "pass",
                },
            },
            ensure_ascii=False,
        )

    if not is_debate:
        salary_check = _extract_after(prompt, "처우 조회 결과(JSON):")
        salary_status = salary_check.get("status")
        conditions: list[str] = []
        reasons: list[str] = []
        special_notes: list[str] = []
        checked_items = {"H1": "pass", "H2": "pass", "H3": "pass", "H4": "pass"}
        score = 5

        if salary_status not in (
            SalaryStatus.MATCH.value,
            SalaryStatus.OVER.value,
        ):
            condition = (
                SALARY_MISSING_CONDITION
                if salary_status == SalaryStatus.MISSING_INPUT.value
                else SalaryStatus.LOOKUP_FAILED.value
            )
            conditions.append(condition)
            reasons.append(f"처우 판단 보류: {condition}")
            special_notes.append(condition)
            checked_items["H1"] = "unknown"
            score = 3
        elif salary_status == SalaryStatus.OVER.value:
            conditions.append(SALARY_CONDITION)
            reasons.append("희망 연봉이 조회된 사내 밴드 상한을 초과")
            special_notes.append(
                "오퍼 결렬 방지를 위해 대면 면접에서 연봉 협의 의사 확인 필수"
            )
            checked_items["H1"] = "warn"
            score = 3

        # 처우 상태와 독립적인 근속 안정성 확인 조건 병합
        evidence_refs = [] if conditions else ["f2"]
        if "4개 회사를 단기 이직" in facts_section:
            conditions.append("최근 3년간 잦은 단기 이직 사유 및 근속 계획 확인")
            reasons.append("최근 3년간 4회 단기 이직으로 근속 안정성 확인 필요")
            special_notes.append("최근 3년간 4개 회사 단기 이직 배경 확인 필요")
            checked_items.update({"H2": "warn", "H3": "unknown"})
            evidence_refs = ["f2"]
            score = 2

        return json.dumps(
            {
                "stance": "conditional" if conditions else "approve",
                "score": score,
                "reason": (
                    " / ".join(reasons)
                    if reasons
                    else "희망 연봉이 밴드 내에 있고 3년 근속 안정성이 우수함"
                ),
                "conditions": conditions,
                "evidence_refs": evidence_refs,
                "checked_items": checked_items,
                "special_notes": special_notes,
            },
            ensure_ascii=False,
        )

    # 토론 단계: 직전 조정안에 연봉 협의 조건이 들어오면 2회차에서 실무도 조건을 수용해 합의 도달
    own = _extract_after(prompt, "본인의 현재 의견(JSON):")
    if (
        is_tech
        and "2회차 토론이다" in prompt
        and f"직전 조정안: {SALARY_CONDITION}" in prompt
    ):
        return json.dumps(
            {
                "stance": "conditional",
                "score": 4,
                "reason": "조정안을 수용해 처우 협의 전제 1차 기술 면접 진행에 동의",
                "conditions": [SALARY_CONDITION],
                "evidence_refs": ["f1"],
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "stance": own.get("stance", "conditional"),
            "reason": own.get("reason", "기존 입장 유지"),
            "conditions": own.get("conditions", []),
            "evidence_refs": [],
        },
        ensure_ascii=False,
    )
