import re
from difflib import SequenceMatcher
from typing import Any

from hr_screener.domain.briefing import is_source_verified
from hr_screener.domain.state import CandidateScreeningState

# AI 작성 대조: 조정안·면접 질문을 이미 있는 조건과 서류 사실에 묶어 두는 규칙
PROPOSAL_CONDITION_LIMIT = 3
QUESTION_MAX_CHARS = 300
SIMILAR_QUESTION_RATIO = 0.8
SALARY_WORDS = ("연봉", "처우")
# 지원자에게 읽어 줄 질문에 들어가면 안 되는 심사 결과·입사 의사 표현
RESULT_PATTERN = re.compile(
    r"불합격|조건부\s*합격|탈락|서류\s*합격|합격\s*(?:여부|의견|판정|결과)"
    r"|(?:입사|채용)\s*(?:여부|의향|의사|결정)"
)
# 근거 대조 대상: 영문 용어(기술 이름 등)와 숫자
TERM_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9+#.]*|\d[\d,]*")


# 처우 조건 판별: 연봉·처우를 다루는 확인 조건인지 확인
def is_salary_condition(condition: str) -> bool:
    return any(word in condition for word in SALARY_WORDS)


# 유효 조건 수집: 호출에 성공한 의견의 확인 조건 (정렬, 중복 제거)
def collect_conditions(opinions: list[dict[str, Any]]) -> list[str]:
    return sorted(
        {c.strip() for o in opinions if o["status"] == "ok" for c in o["conditions"]}
    )


# 조정안 구성: 고른 문장이 모두 기존 조건일 때만 이어 붙임
def build_proposal(conditions: list[str], selected: Any) -> str:
    known = {" ".join(c.split()): c for c in conditions}
    if (
        not isinstance(selected, list)
        or not 1 <= len(selected) <= PROPOSAL_CONDITION_LIMIT
        or not all(isinstance(s, str) for s in selected)
    ):
        raise ValueError(f"조건은 1~{PROPOSAL_CONDITION_LIMIT}개를 골라야 함")
    keys = [" ".join(s.split()) for s in selected]
    if any(key not in known for key in keys):
        raise ValueError("평가 의견에 없는 조건")
    return " / ".join(known[key] for key in dict.fromkeys(keys))


# 질문 근거 목록: 서류 사실·처우 격차·평가 조건. lead는 질문 앞에 코드가 붙이는 문장
def question_bases(state: CandidateScreeningState) -> list[dict[str, str]]:
    resume = state["resume_facts"]
    bases = []

    for fact in resume["facts"]:
        if is_source_verified(fact):
            source = fact["source"]
            kind = "fact"
            lead = (
                f"이력서의 '{fact['statement']}'"
                f"({source['document']} {source['page']}쪽)에 관해 여쭙겠습니다."
            )
        else:
            kind = "unverified"
            lead = (
                f"이력서의 '{fact['statement']}'은 제출 문서에서 원문 근거를 "
                "찾지 못했습니다."
            )
        bases.append(
            {"basis": fact["fact_id"], "kind": kind, "lead": lead, "text": ""}
        )

    opinions = state["tech_review"]["opinions"] + state["hr_review"]["opinions"]
    conditions = collect_conditions(opinions)
    salary = [c for c in conditions if is_salary_condition(c)]
    check = resume["salary_check"]
    expected, cap = resume.get("expected_salary"), check.get("cap")
    over = check["status"] == "초과" and expected is not None and cap is not None
    if over or salary:
        lead = (
            f"희망 연봉 {expected:,}원은 사내 상한 {cap:,}원보다 "
            f"{expected - cap:,}원 높습니다."
            if over
            else f"처우 관련 확인 사항이 있습니다: {' / '.join(salary)}."
        )
        bases.append(
            {
                "basis": "salary",
                "kind": "salary_over" if over else "salary",
                "lead": lead,
                "text": " / ".join(salary),
            }
        )

    others = [c for c in conditions if not is_salary_condition(c)]
    for number, condition in enumerate(others, start=1):
        bases.append(
            {
                "basis": f"c{number}",
                "kind": "condition",
                "lead": f"확인하고 싶은 사항은 '{condition}'입니다.",
                "text": condition,
            }
        )

    bases.append({"basis": "work", "kind": "general", "lead": "", "text": ""})
    return bases


# 근거 밖 용어: 질문 본문의 영문 용어·숫자 중 근거에 없는 것
def _unsupported_terms(body: str, source: str) -> set[str]:
    def terms(text: str) -> set[str]:
        return {t.rstrip(".,").lower() for t in TERM_PATTERN.findall(text)}

    return terms(body) - terms(source)


# 면접 질문 조립: 근거 지정·중복·필수 확인 항목을 대조한 뒤 lead와 본문을 결합
def assemble_questions(bases: list[dict[str, str]], drafts: Any) -> list[str]:
    if (
        not isinstance(drafts, list)
        or len(drafts) != 3
        or not all(
            isinstance(d, dict)
            and isinstance(d.get("basis"), str)
            and isinstance(d.get("question"), str)
            and d["question"].strip()
            for d in drafts
        )
    ):
        raise ValueError("질문은 근거와 본문이 있는 3개여야 함")

    known = {b["basis"]: b for b in bases}
    chosen = [d["basis"] for d in drafts]
    if any(basis not in known for basis in chosen):
        raise ValueError("목록에 없는 근거")
    if len(set(chosen)) != 3:
        raise ValueError("같은 근거를 두 번 사용")

    kinds = [known[basis]["kind"] for basis in chosen]
    available = {b["kind"] for b in bases}
    if available & {"fact", "unverified"} and kinds[0] not in ("fact", "unverified"):
        raise ValueError("첫 질문은 서류 사실 확인이어야 함")
    for required in ("unverified", "salary_over"):
        if required in available and required not in kinds:
            raise ValueError(f"필수 확인 항목 누락: {required}")

    verified = " ".join(b["lead"] for b in bases if b["kind"] == "fact")
    bodies = [" ".join(d["question"].split()) for d in drafts]
    for basis, body in zip(chosen, bodies):
        entry = known[basis]
        if len(body) > QUESTION_MAX_CHARS:
            raise ValueError("질문이 너무 김")
        if RESULT_PATTERN.search(body):
            raise ValueError("질문에 심사 결과·입사 의사 표현 포함")
        source = (
            verified
            if entry["kind"] == "general"
            else f"{entry['lead']} {entry['text']}"
        )
        if _unsupported_terms(body, source):
            raise ValueError("근거에 없는 용어·숫자 포함")

    for index, body in enumerate(bodies):
        for other in bodies[index + 1 :]:
            if SequenceMatcher(None, body, other).ratio() >= SIMILAR_QUESTION_RATIO:
                raise ValueError("서로 비슷한 질문")

    return [
        f"{known[basis]['lead']} {body}".strip() for basis, body in zip(chosen, bodies)
    ]
