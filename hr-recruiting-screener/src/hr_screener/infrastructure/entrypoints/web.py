import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from fastapi import FastAPI
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.agents.cli_provider import CliAgentProvider
from hr_screener.adapters.http.api import (
    API_KEYS_ENV,
    compute_input_hash,
    create_app,
    parse_api_keys,
)
from hr_screener.adapters.memory.prompt_store import MemoryPromptStore
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application.ingestion import ingest_candidate
from hr_screener.application.ports import (
    NotionClient,
    PromptStore,
    SalaryLookup,
    ScreeningTracer,
)
from hr_screener.application.prompts import PromptSession, seed_default_prompts
from hr_screener.application.screening import run_screening
from hr_screener.domain.errors import DocumentFetchError
from hr_screener.domain.salary import SalaryStatus
from hr_screener.infrastructure.clients.cli_runner import run_cli
from hr_screener.infrastructure.clients.gemini_api import API_KEY_ENV as GEMINI_KEY_ENV
from hr_screener.infrastructure.clients.langfuse_prompt_store import LangfusePromptStore
from hr_screener.infrastructure.clients.langfuse_tracer import (
    LangfuseTracer,
    create_langfuse_client,
)
from hr_screener.infrastructure.clients.salary_mcp_client import (
    make_sync_salary_lookup,
)
from hr_screener.infrastructure.config import (
    get_database_url,
    get_salary_mcp_url,
    load_dotenv_file,
    load_json,
)
from hr_screener.infrastructure.files.local_source import LocalDocumentSource
from hr_screener.infrastructure.files.source_factory import create_document_source
from hr_screener.infrastructure.files.ocr import create_pdf_extractor
from hr_screener.infrastructure.files.pdf_reader import extract_pages
from hr_screener.infrastructure.graph.workflow import build_graph
from hr_screener.infrastructure.persistence.async_checkpointer import (
    AsyncRuntime,
    create_async_lifespan,
)

PROJECT_ROOT = Path(__file__).resolve().parents[4]
FIXTURES_DIR = PROJECT_ROOT / "fixtures"
DEFAULT_DEMO_KEYS = {"kant-hr": "demo-key"}
SALARY_CONDITION = "면접 일정 확정 전 연봉 범위 내 협의 가능 여부 확인"

# 로컬 시연용 합성 지원자 3종 (UUIDv4 고정): S1 조건부합격 · S2 즉시 합격 · S3 실무 과반 불합격
DEMO_CASES = (
    (
        "s1_conditional",
        "11111111-1111-4111-8111-111111111111",
        "candidate_backend.json",
        "resume_backend.pdf",
    ),
    (
        "s2_pass",
        "22222222-2222-4222-8222-222222222222",
        "candidate_pass.json",
        "resume_pass.pdf",
    ),
    (
        "s3_reject",
        "33333333-3333-4333-8333-333333333333",
        "candidate_reject.json",
        "resume_reject.pdf",
    ),
)


# 설정 기반 처우 조회 함수 생성
def create_salary_lookup() -> SalaryLookup | None:
    server_url = get_salary_mcp_url()
    if server_url is None:
        return None
    return make_sync_salary_lookup(server_url)


def _extract_after(prompt: str, marker: str) -> dict[str, Any]:
    _, sep, tail = prompt.partition(marker)
    if not sep:
        return {}
    decoder = json.JSONDecoder()
    value, _ = decoder.raw_decode(tail.lstrip())
    return value if isinstance(value, dict) else {}


EVALUATOR_ENV = "HR_SCREENER_EVALUATOR"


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

        if salary_status not in (
            SalaryStatus.MATCH.value,
            SalaryStatus.OVER.value,
        ):
            condition = (
                "희망 연봉 확인 필요"
                if salary_status == SalaryStatus.MISSING_INPUT.value
                else SalaryStatus.LOOKUP_FAILED.value
            )
            return json.dumps(
                {
                    "stance": "conditional",
                    "score": 3,
                    "reason": f"처우 판단 보류: {condition}",
                    "conditions": [condition],
                    "evidence_refs": [],
                    "checked_items": {
                        "H1": "unknown",
                        "H2": "pass",
                        "H3": "pass",
                        "H4": "pass",
                    },
                    "special_notes": [condition],
                },
                ensure_ascii=False,
            )

        if salary_status == SalaryStatus.OVER.value:
            return json.dumps(
                {
                    "stance": "conditional",
                    "score": 3,
                    "reason": "희망 연봉이 조회된 사내 밴드 상한을 초과",
                    "conditions": [SALARY_CONDITION],
                    "evidence_refs": [],
                    "checked_items": {
                        "H1": "warn",
                        "H2": "pass",
                        "H3": "pass",
                        "H4": "pass",
                    },
                    "special_notes": [
                        "오퍼 결렬 방지를 위해 대면 면접에서 연봉 협의 의사 확인 필수"
                    ],
                },
                ensure_ascii=False,
            )
        if "4개 회사를 단기 이직" in facts_section:
            return json.dumps(
                {
                    "stance": "conditional",
                    "score": 2,
                    "reason": "최근 3년간 4회 단기 이직으로 근속 안정성 확인 필요",
                    "conditions": ["최근 3년간 잦은 단기 이직 사유 및 근속 계획 확인"],
                    "evidence_refs": ["f2"],
                    "checked_items": {
                        "H1": "pass",
                        "H2": "warn",
                        "H3": "unknown",
                        "H4": "pass",
                    },
                    "special_notes": ["최근 3년간 4개 회사 단기 이직 배경 확인 필요"],
                },
                ensure_ascii=False,
            )
        return json.dumps(
            {
                "stance": "approve",
                "score": 5,
                "reason": "희망 연봉이 밴드 내에 있고 3년 근속 안정성이 우수함",
                "conditions": [],
                "evidence_refs": ["f2"],
                "checked_items": {
                    "H1": "pass",
                    "H2": "pass",
                    "H3": "pass",
                    "H4": "pass",
                },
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


# 시연용 평가 제공자 조립: 중앙 프롬프트 저장소(버전 고정) + 직무 루브릭 + 트레이서 결합
def make_demo_provider(
    rubrics: dict[str, Any],
    target_role: str = "backend",
    prompt_store: PromptStore | None = None,
    tracer: ScreeningTracer | None = None,
    runner: Callable[[str, str], str] = demo_runner,
    max_workers: int = 1,
    generates_text: bool = False,
    mode: str = "demo",
) -> CliAgentProvider:
    if prompt_store is None:
        prompt_store = MemoryPromptStore()
        seed_default_prompts(prompt_store, target_role)
    session = PromptSession(prompt_store, target_role)
    return CliAgentProvider(
        runner=runner,
        prompt_session=session,
        rubrics=rubrics,
        tracer=tracer,
        max_workers=max_workers,
        generates_text=generates_text,
        mode=mode,
    )


# 평가 설정: 실행기와 그에 맞는 동시 호출 수·심사 응답 대기 시간
class Evaluator(NamedTuple):
    runner: Callable[[str, str], str]
    max_workers: int
    timeout_seconds: float
    # 조정안·면접 질문도 AI가 작성할지
    generates_text: bool = False
    # 감사 기록에 남기는 평가 방식
    mode: str = "demo"


# 평가 실행기 선택: 환경 변수 HR_SCREENER_EVALUATOR로 demo(기본, 대역)·cli(실제 AI) 중 선택
def create_evaluator() -> Evaluator:
    kind = (os.environ.get(EVALUATOR_ENV) or "demo").strip().lower()
    if kind == "demo":
        return Evaluator(demo_runner, 1, 120.0)
    if kind == "cli":
        missing = [name for name in ("codex", "claude") if shutil.which(name) is None]
        if missing:
            raise ValueError(f"CLI 없음: {', '.join(missing)} 설치·로그인 후 다시 시작")
        # 평가자 구성이 하나라도 빠진 채 판정하지 않도록 시작할 때 막음
        if not (os.environ.get(GEMINI_KEY_ENV) or "").strip():
            raise ValueError(f"{GEMINI_KEY_ENV} 없음: .env에 설정하고 다시 시작")
        # 실제 AI는 여러 번 호출하므로 대기를 길게 (초과하면 504, 조회로 확인)
        return Evaluator(run_cli, 3, 600.0, generates_text=True, mode="cli")
    raise ValueError(f"{EVALUATOR_ENV}는 demo 또는 cli만 허용")


def _make_application_loader(root: Path):
    resolved_root = root.resolve()

    def load_application(name: str) -> dict[str, Any]:
        path = (resolved_root / name).resolve()
        if resolved_root not in path.parents or not path.is_file():
            raise DocumentFetchError("지원서를 찾을 수 없음")
        return load_json(path)

    return load_application


# 로컬 시연 데이터 시드: 김가상(조건부합격)·이합의(합격)·박필터(불합격) 3건 실행·저장
def seed_demo_runs(
    store: MemoryRunStore,
    saver: InMemorySaver,
    bands: dict[str, Any],
    rubrics: dict[str, Any],
    fixtures_dir: Path,
    owner: str,
    prompt_store: PromptStore | None = None,
    tracer: ScreeningTracer | None = None,
) -> dict[str, str]:
    doc_source = LocalDocumentSource(fixtures_dir)
    app_loader = _make_application_loader(fixtures_dir)
    seeded: dict[str, str] = {}

    for key, thread_id, app_file, resume_file in DEMO_CASES:
        application = app_loader(app_file)
        resume = doc_source.fetch(resume_file)
        input_hash = compute_input_hash(application, resume["content"])
        store.claim(thread_id, owner, input_hash, application.get("target_role"))
        candidate = ingest_candidate(
            application, doc_source, resume_file, extract_pages
        )
        provider = make_demo_provider(
            rubrics,
            candidate["target_role"],
            prompt_store=prompt_store,
            tracer=tracer,
        )
        graph = build_graph(
            candidate, bands, checkpointer=saver, agent_provider=provider, tracer=tracer
        )
        run_screening(graph, candidate, thread_id, store, tracer=tracer, owner=owner)
        seeded[key] = thread_id

    if tracer is not None:
        tracer.flush()
    return seeded


# 요청 폼 예시: 로컬 문서 소스일 때 fixtures의 지원서·이력서 파일 이름
def _form_examples(fixtures_dir: Path, doc_source: Any) -> dict[str, list[str]]:
    examples = {
        "applications": sorted(p.name for p in fixtures_dir.glob("candidate_*.json"))
    }
    if isinstance(doc_source, LocalDocumentSource):
        examples["resumes"] = sorted(p.name for p in fixtures_dir.glob("*.pdf"))
    return examples


# 웹 앱 조립(Composition Root): 4계층의 드라이버·어댑터·유스케이스를 연결한 FastAPI 앱 반환
def build_web_app(
    fixtures_dir: Path = FIXTURES_DIR,
    api_keys: dict[str, str] | None = None,
    seed_demo: bool = True,
    use_langfuse: bool = False,
) -> FastAPI:
    load_dotenv_file(PROJECT_ROOT / ".env")

    evaluator = create_evaluator()
    keys = (
        api_keys
        if api_keys is not None
        else (parse_api_keys(os.environ.get(API_KEYS_ENV)) or dict(DEFAULT_DEMO_KEYS))
    )
    bands = load_json(fixtures_dir / "salary_bands.json")
    rubrics = load_json(fixtures_dir / "role_rubrics.json")
    store = MemoryRunStore()
    saver = InMemorySaver()
    doc_source = create_document_source(fixtures_dir)
    app_loader = _make_application_loader(fixtures_dir)

    prompt_store: PromptStore | None = None
    tracer: ScreeningTracer | None = None
    if use_langfuse:
        lf_client, lf_public_key = create_langfuse_client()
        prompt_store = LangfusePromptStore(lf_client)
        tracer = LangfuseTracer(lf_client, lf_public_key)

    if seed_demo and keys:
        demo_owner = next(iter(keys))
        seed_demo_runs(
            store,
            saver,
            bands,
            rubrics,
            fixtures_dir,
            demo_owner,
            prompt_store=prompt_store,
            tracer=tracer,
        )

    def graph_factory(candidate: dict[str, Any]):
        provider = make_demo_provider(
            rubrics,
            candidate["target_role"],
            prompt_store=prompt_store,
            tracer=tracer,
            runner=evaluator.runner,
            max_workers=evaluator.max_workers,
            generates_text=evaluator.generates_text,
            mode=evaluator.mode,
        )
        return build_graph(
            candidate,
            bands,
            checkpointer=saver,
            salary_lookup=create_salary_lookup(),
            agent_provider=provider,
            tracer=tracer,
        )

    return create_app(
        store=store,
        graph_factory=graph_factory,
        document_source=doc_source,
        pdf_extractor=create_pdf_extractor(),
        api_keys=keys,
        application_loader=app_loader,
        timeout_seconds=evaluator.timeout_seconds,
        tracer=tracer,
        form_examples=_form_examples(fixtures_dir, doc_source),
    )


# 비동기 웹 앱 조립: FastAPI lifespan + AsyncPostgresSaver + astream + 선택적 자동 Notion 발행
def build_async_web_app(
    database_url: str | None = None,
    fixtures_dir: Path = FIXTURES_DIR,
    api_keys: dict[str, str] | None = None,
    use_langfuse: bool = False,
    notion_client: NotionClient | None = None,
    timeout_seconds: float | None = None,
) -> FastAPI:
    load_dotenv_file(PROJECT_ROOT / ".env")

    evaluator = create_evaluator()
    if timeout_seconds is None:
        timeout_seconds = evaluator.timeout_seconds
    keys = (
        api_keys
        if api_keys is not None
        else (parse_api_keys(os.environ.get(API_KEYS_ENV)) or dict(DEFAULT_DEMO_KEYS))
    )
    resolved_db_url = database_url if database_url is not None else get_database_url()
    bands = load_json(fixtures_dir / "salary_bands.json")
    rubrics = load_json(fixtures_dir / "role_rubrics.json")
    doc_source = create_document_source(fixtures_dir)
    app_loader = _make_application_loader(fixtures_dir)

    prompt_store: PromptStore | None = None
    tracer: ScreeningTracer | None = None
    if use_langfuse:
        lf_client, lf_public_key = create_langfuse_client()
        prompt_store = LangfusePromptStore(lf_client)
        tracer = LangfuseTracer(lf_client, lf_public_key)

    runtime = AsyncRuntime()
    lifespan = create_async_lifespan(resolved_db_url, runtime)

    def graph_factory(candidate: dict[str, Any]):
        provider = make_demo_provider(
            rubrics,
            candidate["target_role"],
            prompt_store=prompt_store,
            tracer=tracer,
            runner=evaluator.runner,
            max_workers=evaluator.max_workers,
            generates_text=evaluator.generates_text,
            mode=evaluator.mode,
        )
        return build_graph(
            candidate,
            bands,
            checkpointer=runtime.checkpointer,
            salary_lookup=create_salary_lookup(),
            agent_provider=provider,
            tracer=tracer,
            notion_client=notion_client,
            run_store=runtime.store,
        )

    return create_app(
        store=None,
        graph_factory=graph_factory,
        document_source=doc_source,
        pdf_extractor=create_pdf_extractor(),
        notion_client=notion_client,
        api_keys=keys,
        application_loader=app_loader,
        timeout_seconds=timeout_seconds,
        tracer=tracer,
        lifespan=lifespan,
        use_async=True,
        form_examples=_form_examples(fixtures_dir, doc_source),
    )


# 로컬 시연 서버 실행 진입점: 127.0.0.1에서 FastAPI·Jinja2 브리핑 화면 서빙
def main(host: str = "127.0.0.1", port: int = 8090) -> None:
    import uvicorn

    app = build_web_app()
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
