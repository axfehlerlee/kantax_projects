import json
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

from hr_screener.application import prompts
from hr_screener.application.ports import PromptTemplate, ScreeningTracer
from hr_screener.application.prompts import PromptSession
from hr_screener.domain.card import collect_special_notes
from hr_screener.domain.errors import AgentCallError, AgentResponseError
from hr_screener.domain.review import SUPERVISOR

STANCES = {"approve", "conditional", "reject"}
CHECK_STATUSES = {"pass", "warn", "fail", "unknown"}
PROPOSAL_MAX_CHARS = 500
QUESTION_MAX_CHARS = 300
# 지원자에게 읽어 줄 질문에 들어가면 안 되는 심사 결과 표현
DECISION_WORDS = ("합격", "탈락", "채용 여부", "채용 결정")


# JSON 객체 추출: 코드 블록 표시나 앞뒤 설명이 섞여 있어도 첫 JSON 객체를 읽음
def extract_json_object(text: str) -> dict[str, Any]:
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue
        try:
            value, _ = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise AgentResponseError("JSON 객체 없음")


# 의견 검증: stance·reason·conditions·선택 필드(score·checked_items·special_notes) 형식 확인
def validate_opinion(data: dict[str, Any], known_fact_ids: set[str]) -> dict[str, Any]:
    stance = data.get("stance")
    if stance not in STANCES:
        raise AgentResponseError(f"허용되지 않은 stance: {stance!r}")
    reason = data.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise AgentResponseError("reason 없음")
    conditions = data.get("conditions", [])
    if not isinstance(conditions, list) or not all(
        isinstance(c, str) and c.strip() for c in conditions
    ):
        raise AgentResponseError("conditions 형식 오류")
    refs = data.get("evidence_refs", [])
    if not isinstance(refs, list):
        raise AgentResponseError("evidence_refs 형식 오류")

    result: dict[str, Any] = {
        "stance": stance,
        "reason": reason.strip(),
        "conditions": [c.strip() for c in conditions],
        "evidence_refs": [r for r in refs if r in known_fact_ids],
    }

    # 선택 필드: 1~5 점수
    if "score" in data and data["score"] is not None:
        score = data["score"]
        if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 5:
            raise AgentResponseError(f"허용되지 않은 score: {score!r}")
        result["score"] = score

    # 선택 필드: 부서 체크리스트 항목별 상태(pass·warn·fail·unknown)
    if "checked_items" in data and data["checked_items"] is not None:
        items = data["checked_items"]
        if not isinstance(items, dict) or not all(
            isinstance(k, str) and v in CHECK_STATUSES for k, v in items.items()
        ):
            raise AgentResponseError("checked_items 형식 오류")
        result["checked_items"] = dict(items)

    # 선택 필드: 대면 면접관 브리핑용 특이사항 메모
    if "special_notes" in data and data["special_notes"] is not None:
        notes = data["special_notes"]
        if not isinstance(notes, list) or not all(isinstance(n, str) for n in notes):
            raise AgentResponseError("special_notes 형식 오류")
        result["special_notes"] = [n.strip() for n in notes if n.strip()]

    return result


# 조정안 검증: proposal 문자열을 한 줄·제한 길이로 정리
def validate_proposal(data: dict[str, Any]) -> str:
    proposal = data.get("proposal")
    if not isinstance(proposal, str) or not proposal.strip():
        raise AgentResponseError("proposal 없음")
    return " ".join(proposal.split())[:PROPOSAL_MAX_CHARS]


# 면접 질문 검증: 길이가 제한된 질문 정확히 3개, 심사 결과 표현 없음
def validate_drafted_questions(data: dict[str, Any]) -> list[str]:
    questions = data.get("interview_questions")
    if (
        not isinstance(questions, list)
        or len(questions) != 3
        or not all(isinstance(q, str) and q.strip() for q in questions)
    ):
        raise AgentResponseError("interview_questions는 문자열 3개여야 함")
    cleaned = [" ".join(q.split()) for q in questions]
    if any(len(q) > QUESTION_MAX_CHARS for q in cleaned):
        raise AgentResponseError("질문이 너무 김")
    if any(word in q for q in cleaned for word in DECISION_WORDS):
        raise AgentResponseError("질문에 심사 결과 표현 포함")
    return cleaned


def _generation_name(kind: str, role: str) -> str:
    if kind == "reconcile":
        return "generate-reconciliation"
    if kind == "interview_questions":
        return "generate-interview-questions"
    if kind == "response":
        return "generate-peer-debate"
    return "generate-tech-opinion" if role == "tech" else "generate-hr-opinion"


# CLI 평가 어댑터: Langfuse 중앙 프롬프트(PromptSession)·트레이서·실행기(runner) 결합
class CliAgentProvider:
    def __init__(
        self,
        runner: Callable[[str, str], str],
        trace: Callable[[dict[str, Any]], None] | None = None,
        prompt_session: PromptSession | None = None,
        rubrics: dict[str, Any] | None = None,
        tracer: ScreeningTracer | None = None,
        max_workers: int = 1,
        generates_text: bool = False,
    ):
        self.runner = runner
        # 동시에 호출할 평가자 수 (1이면 순서대로)
        self.max_workers = max_workers
        # 조정안·면접 질문까지 AI가 작성할지 (중앙 프롬프트 세션이 있어야 함)
        self.generates_text = generates_text and prompt_session is not None
        self.trace = trace
        self.prompt_session = prompt_session
        self.rubrics = rubrics
        self.tracer = tracer
        self.versions: dict[str, Any] = (
            dict(prompt_session.versions)
            if prompt_session is not None
            else dict(prompts.PROMPT_VERSIONS)
        )

    # 추적 기록: 입력·출력을 마스킹해 프롬프트 이름·고정 버전과 함께 콜백으로 전달
    def _record(
        self,
        kind: str,
        role: str,
        participant: str,
        round_no: int,
        prompt: str,
        output: str,
        error: str | None,
        prompt_name: str | None,
        prompt_version: Any,
    ) -> None:
        if self.trace is None:
            return
        record: dict[str, Any] = {
            "kind": kind,
            "role": role,
            "participant": participant,
            "round": round_no,
            "prompt_version": prompt_version,
            "input": prompts.mask_sensitive(prompt),
            "output": prompts.mask_sensitive(output),
            "error": error,
        }
        if prompt_name is not None:
            record["prompt_name"] = prompt_name
        self.trace(record)

    def _call(
        self,
        kind: str,
        role: str,
        participant: str,
        round_no: int,
        prompt: str,
        parse: Callable[[dict[str, Any]], Any],
        prompt_obj: PromptTemplate | None,
        prompt_name: str | None,
        prompt_version: Any,
    ) -> tuple[Any, str | None]:
        output, error = "", None
        metadata: dict[str, Any] = {
            "role": role,
            "participant": participant,
            "round": round_no,
            "prompt_version": prompt_version,
        }
        if prompt_name is not None:
            metadata["prompt_name"] = prompt_name

        obs_cm = (
            self.tracer.observe_generation(
                name=_generation_name(kind, role),
                model=participant,
                prompt=prompt_obj,
                input_data=prompts.mask_sensitive(prompt),
                metadata=metadata,
            )
            if self.tracer is not None
            else nullcontext(None)
        )

        with obs_cm as obs:
            try:
                output = self.runner(participant, prompt)
                parsed = parse(extract_json_object(output))
                if obs is not None:
                    obs.update(
                        output=prompts.mask_data(parsed),
                        metadata={
                            **metadata,
                            "input_chars": len(prompt),
                            "output_chars": len(output),
                        },
                    )
                return parsed, None
            except (AgentCallError, AgentResponseError) as exc:
                error = (
                    exc.kind if isinstance(exc, AgentCallError) else "invalid_response"
                )
                if obs is not None:
                    obs.update(
                        output={"error": error, "raw": prompts.mask_sensitive(output)},
                        level="ERROR",
                        status_message=str(exc),
                    )
                return None, error
            finally:
                self._record(
                    kind,
                    role,
                    participant,
                    round_no,
                    prompt,
                    output,
                    error,
                    prompt_name,
                    prompt_version,
                )

    # 독립 평가: 중앙 프롬프트(또는 기본 템플릿) 컴파일 → 실행기 호출 → 응답 검증
    def opinion(
        self, role: str, participant: str, round_no: int, resume_facts: dict[str, Any]
    ) -> dict[str, Any]:
        target_role = resume_facts.get("target_role", "")
        prompt_obj: PromptTemplate | None = None
        if self.prompt_session is not None:
            prompt_key = "tech_opinion" if role == "tech" else "hr_opinion"
            variables = prompts.build_opinion_vars(
                role, participant, target_role, resume_facts, self.rubrics
            )
            prompt, prompt_obj = self.prompt_session.render_with_template(
                prompt_key, **variables
            )
            prompt_name, prompt_version = prompt_obj.name, prompt_obj.version
        else:
            prompt = prompts.render_opinion(
                role, participant, target_role, resume_facts, self.rubrics
            )
            prompt_name, prompt_version = None, self.versions["opinion"]

        known = {f["fact_id"] for f in resume_facts["facts"]}
        parsed, error = self._call(
            "opinion",
            role,
            participant,
            round_no,
            prompt,
            lambda data: validate_opinion(data, known),
            prompt_obj,
            prompt_name,
            prompt_version,
        )
        base = {"participant": participant, "role": role, "round": round_no}
        if parsed is None:
            return {
                **base,
                "stance": "none",
                "reason": f"호출 실패: {error}",
                "evidence_refs": [],
                "conditions": [],
                "status": "failed",
                "error": error,
            }
        return {**base, **parsed, "status": "ok"}

    # 토론 응답: 본인·다른 평가자 의견과 직전 조정안을 읽고 최종 의견 갱신
    def response(
        self,
        role: str,
        participant: str,
        round_no: int,
        own: dict[str, Any],
        others: list[dict[str, Any]],
        reconciliation_proposal: str | None = None,
    ) -> dict[str, Any]:
        prompt_obj: PromptTemplate | None = None
        if self.prompt_session is not None:
            variables = prompts.build_debate_vars(
                role, participant, round_no, own, others, reconciliation_proposal
            )
            prompt, prompt_obj = self.prompt_session.render_with_template(
                "peer_debate", **variables
            )
            prompt_name, prompt_version = prompt_obj.name, prompt_obj.version
        else:
            prompt = prompts.render_response(
                role, participant, round_no, own, others, reconciliation_proposal
            )
            prompt_name, prompt_version = None, self.versions["response"]

        known = set(own.get("evidence_refs", []))
        parsed, error = self._call(
            "response",
            role,
            participant,
            round_no,
            prompt,
            lambda data: validate_opinion(data, known),
            prompt_obj,
            prompt_name,
            prompt_version,
        )
        base = {
            "participant": participant,
            "role": role,
            "round": round_no,
            "responds_to": [f"{o['role']}/{o['participant']}" for o in others],
        }
        if parsed is None:
            return {
                **base,
                "acknowledged_issues": [],
                "stance": own["stance"],
                "reason": own["reason"],
                "conditions": list(own["conditions"]),
                "status": "failed",
                "error": error,
            }
        issues = [
            o["reason"] for o in others if o["stance"] != "approve" or o["conditions"]
        ]
        return {
            **base,
            "acknowledged_issues": list(dict.fromkeys(issues)),
            **parsed,
            "status": "ok",
        }

    # 위원장 작성: 중앙 프롬프트 컴파일 → 호출 → 검증 (실패 시 None, 호출 측이 규칙으로 대체)
    def _write(
        self,
        kind: str,
        round_no: int,
        variables: dict[str, Any],
        parse: Callable[[dict[str, Any]], Any],
    ) -> Any:
        prompt, prompt_obj = self.prompt_session.render_with_template(
            kind, **variables
        )
        parsed, _ = self._call(
            kind,
            "supervisor",
            SUPERVISOR,
            round_no,
            prompt,
            parse,
            prompt_obj,
            prompt_obj.name,
            prompt_obj.version,
        )
        return parsed

    # 조정안 작성: 실무·HR 최신 의견을 읽고 양측이 검토할 단일 조정안 생성
    def propose(self, state: dict[str, Any], attempt: int) -> str | None:
        variables = prompts.build_reconcile_vars(
            attempt,
            state["tech_review"]["opinions"],
            state["hr_review"]["opinions"],
            self.rubrics,
        )
        return self._write("reconcile", attempt, variables, validate_proposal)

    # 면접 질문 작성: 확정 의견·팩트·특이사항·조정 기록 기반 질문 3개 생성
    def draft_questions(self, state: dict[str, Any]) -> list[str] | None:
        variables = prompts.build_interview_vars(state, collect_special_notes(state))
        return self._write(
            "interview_questions",
            state["reconciliation_attempts"],
            variables,
            validate_drafted_questions,
        )
