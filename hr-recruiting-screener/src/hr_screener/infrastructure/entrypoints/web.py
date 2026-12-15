import os
import shutil
from pathlib import Path
from typing import Any, NamedTuple

from fastapi import FastAPI
from langgraph.checkpoint.memory import InMemorySaver

from hr_screener.adapters.agents.cli_provider import CliAgentProvider
from hr_screener.adapters.agents.demo_runner import demo_runner
from hr_screener.adapters.http.api import (
    API_KEYS_ENV,
    compute_input_hash,
    create_app,
    parse_api_keys,
)
from hr_screener.adapters.memory.prompt_store import MemoryPromptStore
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.application.ingestion import ingest_candidate
from hr_screener.application.human_review import review_run
from hr_screener.application.ports import (
    AgentRunner,
    NotionClient,
    PromptStore,
    SalaryLookup,
    ScreeningTracer,
)
from hr_screener.application.prompts import PromptSession, seed_default_prompts
from hr_screener.application.screening import run_screening
from hr_screener.domain.errors import DocumentFetchError
from hr_screener.domain.briefing import is_interview_candidate
from hr_screener.adapters.http.auth import INTERVIEWER_KEYS_ENV
from hr_screener.infrastructure.clients.cli_runner import run_cli
from hr_screener.infrastructure.clients.gemini_api import API_KEY_ENV as GEMINI_KEY_ENV
from hr_screener.infrastructure.clients.langfuse_prompt_store import LangfusePromptStore
from hr_screener.infrastructure.clients.notion_client import create_notion_client
from hr_screener.infrastructure.clients.langfuse_tracer import (
    LangfuseTracer,
    create_langfuse_client,
)
from hr_screener.infrastructure.clients.salary_mcp_client import (
    make_sync_salary_lookup,
)
from hr_screener.infrastructure.config import (
    get_database_url,
    get_langfuse_enabled,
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
from hr_screener.infrastructure.runtime_settings import (
    RUNTIME_MODE_ENV,
    get_runtime_mode,
    parse_pilot_keys,
    validate_pilot_settings,
)

PROJECT_ROOT = Path(__file__).resolve().parents[4]
FIXTURES_DIR = PROJECT_ROOT / "fixtures"
DEFAULT_DEMO_KEYS = {"kant-hr": "demo-key"}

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


EVALUATOR_ENV = "HR_SCREENER_EVALUATOR"


# 평가 제공자 조립: 중앙 프롬프트 저장소(버전 고정) + 직무 루브릭 + 트레이서 결합
def make_agent_provider(
    rubrics: dict[str, Any],
    target_role: str = "backend",
    prompt_store: PromptStore | None = None,
    tracer: ScreeningTracer | None = None,
    runner: AgentRunner = demo_runner,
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
    runner: AgentRunner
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
        provider = make_agent_provider(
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


def _load_runtime_mode(value: str | None) -> str:
    # 명시적인 공개 데모는 파일럿 .env를 읽거나 외부 연결을 만들지 않음.
    requested = value if value is not None else os.environ.get(RUNTIME_MODE_ENV)
    if requested is not None and requested.strip().lower() == "public_demo":
        return get_runtime_mode(requested)
    load_dotenv_file(PROJECT_ROOT / ".env")
    return get_runtime_mode(value)


def _validate_public_demo(
    fixtures_dir: Path,
    api_keys: dict[str, str] | None,
    interviewer_keys: dict[str, str] | None,
    use_langfuse: bool | None,
    notion_client: NotionClient | None,
) -> None:
    if (
        fixtures_dir.resolve() != FIXTURES_DIR.resolve()
        or api_keys is not None
        or interviewer_keys is not None
        or use_langfuse
        or notion_client is not None
    ):
        raise ValueError("public_demo: 내장 합성 자료·시연 키만 사용 가능")


# 웹 앱 조립(Composition Root): 4계층의 드라이버·어댑터·유스케이스를 연결한 FastAPI 앱 반환
def build_web_app(
    fixtures_dir: Path = FIXTURES_DIR,
    api_keys: dict[str, str] | None = None,
    seed_demo: bool = True,
    use_langfuse: bool | None = None,
    notion_client: NotionClient | None = None,
    interviewer_keys: dict[str, str] | None = None,
    runtime_mode: str | None = None,
) -> FastAPI:
    mode = _load_runtime_mode(runtime_mode)
    if mode == "pilot":
        raise ValueError("pilot: PostgreSQL을 사용하는 build_async_web_app 필요")
    if mode == "public_demo":
        _validate_public_demo(
            fixtures_dir, api_keys, interviewer_keys, use_langfuse, notion_client
        )
        evaluator = Evaluator(demo_runner, 1, 120.0)
        salary_lookup, use_langfuse = None, False
        keys, interviewer_keys = dict(DEFAULT_DEMO_KEYS), {}
    else:
        if use_langfuse is None:
            use_langfuse = get_langfuse_enabled()
        evaluator = create_evaluator()
        salary_lookup = create_salary_lookup()
        if notion_client is None:
            notion_client = create_notion_client()
        keys = (
            api_keys
            if api_keys is not None
            else (
                parse_api_keys(os.environ.get(API_KEYS_ENV)) or dict(DEFAULT_DEMO_KEYS)
            )
        )
    bands = load_json(fixtures_dir / "salary_bands.json")
    rubrics = load_json(fixtures_dir / "role_rubrics.json")
    store = MemoryRunStore()
    saver = InMemorySaver()
    doc_source = (
        LocalDocumentSource(fixtures_dir)
        if mode == "public_demo"
        else create_document_source(fixtures_dir)
    )
    app_loader = _make_application_loader(fixtures_dir)

    prompt_store: PromptStore | None = None
    tracer: ScreeningTracer | None = None
    if use_langfuse:
        lf_client, lf_public_key = create_langfuse_client()
        prompt_store = LangfusePromptStore(lf_client)
        tracer = LangfuseTracer(lf_client, lf_public_key)

    if (seed_demo or mode == "public_demo") and keys:
        demo_owner = next(iter(keys))
        seeded = seed_demo_runs(
            store,
            saver,
            bands,
            rubrics,
            fixtures_dir,
            demo_owner,
            prompt_store=prompt_store,
            tracer=tracer,
        )
        if mode == "public_demo":
            for thread_id in seeded.values():
                row = store.load(thread_id)
                if row and is_interview_candidate(row["dossier"]):
                    review_run(
                        thread_id,
                        store,
                        demo_owner,
                        "approve",
                        0,
                        note="합성 자료의 공개 데모용 승인 예시",
                        confirmed=True,
                    )

    def graph_factory(candidate: dict[str, Any]):
        provider = make_agent_provider(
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
            salary_lookup=salary_lookup,
            agent_provider=provider,
            tracer=tracer,
        )

    return create_app(
        store=store,
        graph_factory=graph_factory,
        document_source=doc_source,
        pdf_extractor=(
            extract_pages if mode == "public_demo" else create_pdf_extractor()
        ),
        notion_client=notion_client,
        api_keys=keys,
        interviewer_keys=interviewer_keys,
        target_roles=tuple(rubrics["roles"]),
        application_loader=app_loader,
        timeout_seconds=evaluator.timeout_seconds,
        tracer=tracer,
        form_examples=_form_examples(fixtures_dir, doc_source),
        runtime_mode=mode,
    )


# 비동기 웹 앱 조립: FastAPI lifespan + AsyncPostgresSaver + astream + HR 검토 이후 별도 Notion 발행
def build_async_web_app(
    database_url: str | None = None,
    fixtures_dir: Path = FIXTURES_DIR,
    api_keys: dict[str, str] | None = None,
    use_langfuse: bool | None = None,
    notion_client: NotionClient | None = None,
    interviewer_keys: dict[str, str] | None = None,
    timeout_seconds: float | None = None,
    runtime_mode: str | None = None,
) -> FastAPI:
    mode = _load_runtime_mode(runtime_mode)
    if mode == "public_demo":
        if database_url is not None:
            raise ValueError("public_demo: 외부 DB 주입 불가")
        return build_web_app(
            fixtures_dir=fixtures_dir,
            api_keys=api_keys,
            interviewer_keys=interviewer_keys,
            use_langfuse=use_langfuse,
            notion_client=notion_client,
            runtime_mode=mode,
        )
    resolved_db_url = database_url if database_url is not None else get_database_url()
    if mode == "pilot":
        keys = (
            api_keys
            if api_keys is not None
            else parse_pilot_keys(os.environ.get(API_KEYS_ENV), API_KEYS_ENV)
        )
        interviewer_keys = (
            interviewer_keys
            if interviewer_keys is not None
            else parse_pilot_keys(
                os.environ.get(INTERVIEWER_KEYS_ENV), INTERVIEWER_KEYS_ENV
            )
        )
        validate_pilot_settings(resolved_db_url, keys, interviewer_keys)
    else:
        keys = (
            api_keys
            if api_keys is not None
            else (
                parse_api_keys(os.environ.get(API_KEYS_ENV)) or dict(DEFAULT_DEMO_KEYS)
            )
        )
    if use_langfuse is None:
        use_langfuse = get_langfuse_enabled()

    evaluator = create_evaluator()
    salary_lookup = create_salary_lookup()
    if notion_client is None:
        notion_client = create_notion_client()
    if timeout_seconds is None:
        timeout_seconds = evaluator.timeout_seconds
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
        provider = make_agent_provider(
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
            salary_lookup=salary_lookup,
            agent_provider=provider,
            tracer=tracer,
        )

    return create_app(
        store=None,
        graph_factory=graph_factory,
        document_source=doc_source,
        pdf_extractor=create_pdf_extractor(),
        notion_client=notion_client,
        api_keys=keys,
        interviewer_keys=interviewer_keys,
        target_roles=tuple(rubrics["roles"]),
        application_loader=app_loader,
        timeout_seconds=timeout_seconds,
        tracer=tracer,
        lifespan=lifespan,
        use_async=True,
        form_examples=_form_examples(fixtures_dir, doc_source),
        runtime_mode=mode,
    )


def build_public_demo_app() -> FastAPI:
    """합성 자료·읽기 전용 공개 포트폴리오 진입점."""
    return build_web_app(runtime_mode="public_demo")


# 웹 서버 실행 진입점: 기본 비동기 서비스 및 명시적 메모리 시연 선택
def main(host: str = "127.0.0.1", port: int = 8090, demo: bool = False) -> None:
    import uvicorn

    app = build_public_demo_app() if demo else build_async_web_app()
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="채용 심사 웹 서버")
    parser.add_argument(
        "--demo", action="store_true", help="합성 자료 3건의 읽기 전용 공개 데모"
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    main(host=args.host, port=args.port, demo=args.demo)
