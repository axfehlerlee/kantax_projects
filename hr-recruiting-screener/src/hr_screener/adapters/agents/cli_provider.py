import json
import logging
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

from hr_screener.application import prompts
from hr_screener.application.ports import (
    AgentResult,
    AgentRunner,
    PromptTemplate,
    ScreeningTracer,
)
from hr_screener.application.prompts import PromptSession
from hr_screener.domain.drafting import (
    assemble_questions,
    build_proposal,
    collect_conditions,
    question_bases,
)
from hr_screener.domain.errors import AgentCallError, AgentResponseError
from hr_screener.domain.review import (
    NO_CONDITION_PROPOSAL,
    SUPERVISOR,
    generate_interview_questions,
)

STANCES = {"approve", "conditional", "reject"}
CHECK_STATUSES = {"pass", "warn", "fail", "unknown"}
# 모든 심사가 거치는 평가·토론 프롬프트 (세션이 없는 하위 호환 템플릿 이름 포함)
EVALUATION_PROMPTS = (
    "tech_opinion",
    "hr_opinion",
    "peer_debate",
    "opinion",
    "response",
)
# 면접 질문을 AI가 작성하는 판정 (면접 대상이 아니면 규칙 질문 사용)
DRAFTING_DECISIONS = ("합격", "조건부합격")

logger = logging.getLogger(__name__)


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
        runner: AgentRunner,
        trace: Callable[[dict[str, Any]], None] | None = None,
        prompt_session: PromptSession | None = None,
        rubrics: dict[str, Any] | None = None,
        tracer: ScreeningTracer | None = None,
        max_workers: int = 1,
        generates_text: bool = False,
        mode: str = "demo",
    ):
        self.runner = runner
        # 동시에 호출할 평가자 수 (1이면 순서대로)
        self.max_workers = max_workers
        # 평가 방식 표시 (demo: 대역, cli: 실제 AI)
        self.mode = mode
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
                model=None,
                prompt=prompt_obj,
                input_data=prompts.mask_sensitive(prompt),
                metadata=metadata,
            )
            if self.tracer is not None
            else nullcontext(None)
        )

        with obs_cm as obs:
            try:
                result = self.runner(participant, prompt)
                if isinstance(result, str):
                    result = AgentResult(result, model=participant)
                output = result.text
                metadata["model_reported"] = result.model is not None
                if obs is not None:
                    obs.update(
                        model=result.model,
                        usage_details=result.usage_details,
                        cost_details=result.cost_details,
                        metadata=metadata,
                    )
                if result.error is not None:
                    output = ""
                    raise AgentCallError(result.error, participant)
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

    # 작성 프롬프트 판별: 재개해도 같은 결과가 나오도록 심사 상태에서 계산
    def _written_prompts(self, state: dict[str, Any]) -> set[str]:
        if not self.generates_text:
            return set()
        written = set()
        # 확인 조건이 있었던 조정만 조정안 작성을 호출함
        if any(
            "] 조정안:" in reason and not reason.endswith(NO_CONDITION_PROPOSAL)
            for reason in state["conflict_reasons"]
        ):
            written.add("reconcile")
        if state["final_decision"] in DRAFTING_DECISIONS:
            written.add("interview_questions")
        return written

    # 감사 정보: 평가 방식·고정한 프롬프트 버전·면접 질문 작성 주체
    def describe_run(self, state: dict[str, Any]) -> dict[str, Any]:
        # 규칙 질문은 상태만으로 다시 만들 수 있으므로 비교해 작성 주체를 판별
        drafted = self.generates_text and (
            state["interview_questions"]
            != generate_interview_questions(state)["interview_questions"]
        )
        used = {*EVALUATION_PROMPTS, *self._written_prompts(state)}
        return {
            "mode": self.mode,
            # 평가·토론은 항상 실행, 작성 프롬프트는 호출한 것만
            "prompt_versions": {
                key: version for key, version in self.versions.items() if key in used
            },
            "questions_by": "ai" if drafted else "rules",
        }

    # 위원장 작성: 중앙 프롬프트 컴파일 → 호출 → 근거 대조 (실패 시 None, 호출 측이 규칙으로 대체)
    def _write(
        self,
        kind: str,
        round_no: int,
        variables: dict[str, Any],
        check: Callable[[dict[str, Any]], Any],
    ) -> Any:
        def parse(data: dict[str, Any]) -> Any:
            try:
                return check(data)
            except ValueError as exc:
                raise AgentResponseError(str(exc)) from exc

        # 프롬프트 저장소·실행기의 어떤 오류도 심사를 멈추지 않음
        try:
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
        except Exception as exc:
            logger.warning("%s 작성 실패, 규칙으로 대체: %s", kind, type(exc).__name__)
            return None
        return parsed

    # 조정안 작성: 평가자들이 낸 조건 중 양측이 검토할 것을 고름
    def propose(self, state: dict[str, Any], attempt: int) -> str | None:
        tech = state["tech_review"]["opinions"]
        hr = state["hr_review"]["opinions"]
        conditions = collect_conditions(tech + hr)
        if not conditions:
            return None
        variables = prompts.build_reconcile_vars(attempt, tech, hr, self.rubrics)
        return self._write(
            "reconcile",
            attempt,
            variables,
            lambda data: build_proposal(conditions, data.get("selected_conditions")),
        )

    # 면접 질문 작성: 코드가 만든 근거 목록에서 3개를 골라 이어지는 질문만 작성
    def draft_questions(self, state: dict[str, Any]) -> list[str] | None:
        if state["final_decision"] not in DRAFTING_DECISIONS:
            return None
        bases = question_bases(state)
        return self._write(
            "interview_questions",
            state["reconciliation_attempts"],
            prompts.build_interview_vars(bases),
            lambda data: assemble_questions(bases, data.get("interview_questions")),
        )
