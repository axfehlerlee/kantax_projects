import asyncio
import hashlib
import json
import logging
import os
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from hr_screener.adapters.http.auth import (
    API_KEYS_ENV,
    COOKIE_NAME,
    INTERVIEWER_KEYS_ENV,
    ApiKeyAuth,
    parse_api_keys,
    require_same_origin,
)
from hr_screener.adapters.http.uploads import create_upload_router
from hr_screener.adapters.http.presenters import (
    build_briefing_view,
    filter_runs_by_scope,
    is_run_stale,
)
from hr_screener.adapters.http.schemas import (
    ApplicantInput,
    DossierResponse,
    ScreenRequest,
)
from hr_screener.application.ingestion import ingest_document
from hr_screener.application.ports import (
    DocumentSource,
    NotionClient,
    PdfExtractor,
    RunStore,
    ScreeningTracer,
)
from hr_screener.application.screening import arun_screening, publish_run, run_screening
from hr_screener.domain.human_review import can_share_briefing
from hr_screener.adapters.http.human_review import create_review_router
from hr_screener.domain.errors import DocumentFetchError, DocumentReadError
from hr_screener.domain.evidence import content_hash
from hr_screener.domain.state import validate_thread_id

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
logger = logging.getLogger(__name__)


# 백그라운드 실행 결과 기록: 심사 ID·오류 종류만 기록, 입력·예외 원문 제외
def log_background_failure(completed: Any, thread_id: str) -> None:
    if completed.cancelled():
        logger.warning("screening_cancelled thread_id=%s", thread_id)
        return
    error = completed.exception()
    if error is not None:
        logger.error(
            "screening_failed thread_id=%s error_type=%s",
            thread_id,
            type(error).__name__,
        )


# 입력 해시: 지원서 내용과 이력서 문서 해시를 합친 식별값 (같은 심사 ID에 다른 입력이 오는지 판별)
def compute_input_hash(application: dict[str, Any], resume_bytes: bytes) -> str:
    canonical = json.dumps(application, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(
        (canonical + content_hash(resume_bytes)).encode("utf-8")
    ).hexdigest()


# 앱 생성: 저장소·그래프 생성기·문서 수집기·PDF 추출기·lifespan·비동기 모드를 주입받아 FastAPI 앱 구성
def create_app(
    store: RunStore | None,
    graph_factory: Callable[[dict[str, Any]], Any],
    document_source: DocumentSource,
    pdf_extractor: PdfExtractor | None = None,
    notion_client: NotionClient | None = None,
    api_keys: dict[str, str] | None = None,
    application_loader: Callable[[str], dict[str, Any]] | None = None,
    timeout_seconds: float = 120.0,
    tracer: ScreeningTracer | None = None,
    lifespan: Any = None,
    form_examples: dict[str, list[str]] | None = None,
    use_async: bool = False,
    interviewer_keys: dict[str, str] | None = None,
    target_roles: tuple[str, ...] | None = None,
    runtime_mode: str = "development",
) -> FastAPI:
    @asynccontextmanager
    async def managed_lifespan(app: FastAPI):
        async with AsyncExitStack() as stack:
            if lifespan is not None:
                await stack.enter_async_context(lifespan(app))
            try:
                yield
            finally:
                if tracer is not None:
                    await asyncio.to_thread(tracer.flush)

    app = FastAPI(
        title="HR Screener",
        docs_url=None,
        redoc_url=None,
        lifespan=managed_lifespan,
        max_body_size=1024 * 1024,
    )
    app.state.runtime_mode = runtime_mode
    if runtime_mode == "public_demo":

        @app.middleware("http")
        async def public_demo_read_only(request: Request, call_next):
            if request.method not in {"GET", "HEAD", "OPTIONS"} and not (
                request.method == "POST" and request.url.path == "/login"
            ):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "공개 데모는 합성 자료 조회만 제공함"},
                )
            return await call_next(request)

    keys = (
        api_keys
        if api_keys is not None
        else parse_api_keys(os.environ.get(API_KEYS_ENV))
    )
    viewer_keys = (
        interviewer_keys
        if interviewer_keys is not None
        else parse_api_keys(os.environ.get(INTERVIEWER_KEYS_ENV))
    )
    auth = ApiKeyAuth(keys, viewer_keys)
    current_owner, current_hr = auth.owner, auth.hr
    executor = ThreadPoolExecutor(max_workers=4)

    def active_store() -> RunStore:
        current = store if store is not None else getattr(app.state, "run_store", None)
        if current is None:
            raise HTTPException(status_code=503, detail="저장소가 초기화되지 않음")
        return current

    def parse_id(thread_id: str) -> str:
        try:
            return validate_thread_id(thread_id)
        except ValueError:
            raise HTTPException(
                status_code=422, detail="심사 ID는 UUIDv4 형식이어야 함"
            )

    # 소유 기록 조회: 없거나 다른 사람 기록이면 같은 404 (존재 여부 비노출)
    def owned_row(thread_id: str, owner: str) -> dict[str, Any]:
        row = active_store().load(thread_id)
        if row is None or row.get("owner") != owner:
            raise HTTPException(status_code=404, detail="심사 기록 없음")
        return row

    def public_view(row: dict[str, Any], publication=None) -> dict[str, Any]:
        # 내부 오류 문구는 노출하지 않고 실패 단계만 안내
        return DossierResponse(
            thread_id=row["thread_id"],
            status=row["status"],
            current_stage=row["current_stage"],
            last_error="처리 중 오류가 발생함" if row["status"] == "failed" else None,
            dossier=row["dossier"],
            publication=publication,
        ).model_dump()

    def prepare_screen(
        body: ScreenRequest,
        owner: str,
        application: dict[str, Any] | None = None,
        resume: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        run_store = active_store()
        try:
            if application is None:
                application = (application_loader or _no_loader)(body.application_file)
            if resume is None:
                resume = document_source.fetch(body.resume_file)
        except DocumentFetchError:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없음")
        try:
            ApplicantInput.model_validate(
                {name: application.get(name) for name in ApplicantInput.model_fields},
                strict=True,
            )
        except ValidationError:
            raise HTTPException(
                status_code=422, detail="지원자 입력 형식을 확인해 주세요"
            )
        if target_roles is not None and application["target_role"] not in target_roles:
            raise HTTPException(status_code=422, detail="지원하지 않는 직무")
        input_hash = compute_input_hash(application, resume["content"])

        created, row = run_store.claim(
            body.thread_id, owner, input_hash, application.get("target_role")
        )
        if not created:
            if row.get("owner") != owner:
                raise HTTPException(status_code=404, detail="심사 기록 없음")
            if row.get("input_hash") != input_hash:
                raise HTTPException(
                    status_code=409, detail="같은 심사 ID에 다른 입력이 지정됨"
                )
            if row["status"] == "completed":
                return public_view(row), None
            if row["status"] == "failed":
                # 실패 기록 재개: 한 요청만 선점하고 나머지는 진행 중으로 응답
                if not run_store.transition(body.thread_id, ["failed"], "pending"):
                    raise HTTPException(status_code=409, detail="이미 진행 중인 심사")
            else:
                raise HTTPException(status_code=409, detail="이미 진행 중인 심사")

        try:
            candidate = ingest_document(
                application,
                resume,
                pdf_extractor or _no_pdf_extractor,
            )
        except DocumentReadError:
            run_store.save(
                body.thread_id, "failed", "ingest", last_error="DocumentReadError"
            )
            raise HTTPException(status_code=422, detail="문서를 읽을 수 없음")
        return None, candidate

    def render_ops(
        request: Request, owner: str, scope: str, error: str | None = None, status=200
    ):
        valid_scope = (
            scope
            if scope in ("all", "pending", "review", "rejected", "finalists")
            else "all"
        )
        runs, counts = filter_runs_by_scope(
            active_store().list_runs(owner), valid_scope
        )
        return TEMPLATES.TemplateResponse(
            request,
            "index.html",
            {
                "owner": owner,
                "is_hr": auth.identify(request).role == "hr",
                "runs": runs,
                "counts": counts,
                "scope": valid_scope,
                "ops": True,
                "examples": form_examples or {},
                "target_roles": target_roles or ("backend",),
                "form_error": error,
            },
            status_code=status,
        )

    # 화면 심사 접수: 심사 ID를 서버가 만들고, 실행을 맡긴 뒤 바로 상세 화면으로 이동
    async def submit_form(
        request: Request,
        application_file: str,
        resume_file: str,
        owner: str,
        launch: Callable[[dict[str, Any], str, str], None],
    ):
        require_same_origin(request)
        try:
            body = ScreenRequest(
                thread_id=str(uuid.uuid4()),
                application_file=application_file.strip(),
                resume_file=resume_file.strip(),
            )
        except ValidationError:
            return render_ops(
                request, owner, "all", "지원서·이력서 파일 이름을 입력해 주세요", 422
            )
        try:
            _, candidate = await asyncio.to_thread(prepare_screen, body, owner)
        except HTTPException as exc:
            return render_ops(request, owner, "all", str(exc.detail), exc.status_code)
        assert candidate is not None
        try:
            launch(candidate, body.thread_id, owner)
        except Exception as exc:
            active_store().save(
                body.thread_id, "failed", "start", last_error=type(exc).__name__
            )
            logger.error(
                "screening_start_failed thread_id=%s error_type=%s",
                body.thread_id,
                type(exc).__name__,
            )
            return render_ops(request, owner, "all", "심사를 시작하지 못함", 500)
        return RedirectResponse(f"/ops/view/{body.thread_id}", status_code=303)

    def timeout_response(thread_id: str) -> JSONResponse:
        return JSONResponse(
            status_code=504,
            content={
                "detail": "처리 시간 초과, 조회 경로에서 진행 상태 확인",
                "thread_id": thread_id,
                "dossier_url": f"/v1/candidate/{thread_id}/dossier",
            },
        )

    if use_async:
        # 응답을 먼저 돌려준 뒤에도 계속 도는 심사 작업 (참조를 잡아 중간에 사라지지 않게 함)
        running: set[asyncio.Task] = set()

        def forget(task: asyncio.Task, thread_id: str) -> None:
            running.discard(task)
            log_background_failure(task, thread_id)

        def launch_async(candidate: dict[str, Any], thread_id: str, owner: str) -> None:
            task = asyncio.create_task(
                arun_screening(
                    graph_factory(candidate),
                    candidate,
                    thread_id,
                    active_store(),
                    tracer,
                    owner,
                )
            )
            running.add(task)
            task.add_done_callback(lambda done: forget(done, thread_id))

        launch_job = launch_async

        @app.post("/v1/candidate/screen")
        async def screen_async(body: ScreenRequest, owner: str = Depends(current_hr)):
            cached, candidate = await asyncio.to_thread(prepare_screen, body, owner)
            if cached is not None:
                return cached
            assert candidate is not None
            run_store = active_store()
            task = asyncio.create_task(
                arun_screening(
                    graph_factory(candidate),
                    candidate,
                    body.thread_id,
                    run_store,
                    tracer,
                    owner,
                )
            )
            running.add(task)
            task.add_done_callback(lambda done: forget(done, body.thread_id))
            try:
                # 시간이 초과돼도 심사는 취소하지 않음 (결과는 조회 경로에서 확인)
                await asyncio.wait_for(asyncio.shield(task), timeout=timeout_seconds)
            except asyncio.TimeoutError:
                return timeout_response(body.thread_id)
            except Exception:
                raise HTTPException(status_code=500, detail="심사 중 오류가 발생함")
            return public_view(run_store.load(body.thread_id))

    else:

        def launch(candidate: dict[str, Any], thread_id: str, owner: str) -> None:
            future = executor.submit(
                run_screening,
                graph_factory(candidate),
                candidate,
                thread_id,
                active_store(),
                tracer,
                owner,
            )
            future.add_done_callback(
                lambda done: log_background_failure(done, thread_id)
            )

        launch_job = launch

        @app.post("/v1/candidate/screen")
        def screen(body: ScreenRequest, owner: str = Depends(current_hr)):
            cached, candidate = prepare_screen(body, owner)
            if cached is not None:
                return cached
            assert candidate is not None
            run_store = active_store()
            future = executor.submit(
                run_screening,
                graph_factory(candidate),
                candidate,
                body.thread_id,
                run_store,
                tracer,
                owner,
            )
            try:
                future.result(timeout=timeout_seconds)
            except FutureTimeout:
                # 실행은 계속되며 결과는 조회 경로에서 확인
                return timeout_response(body.thread_id)
            except Exception:
                raise HTTPException(status_code=500, detail="심사 중 오류가 발생함")
            return public_view(run_store.load(body.thread_id))

    @app.post("/ops/screen")
    async def screen_form(
        request: Request,
        application_file: str = Form(..., max_length=200),
        resume_file: str = Form(..., max_length=200),
        owner: str = Depends(current_hr),
    ):
        return await submit_form(
            request, application_file, resume_file, owner, launch_job
        )

    app.include_router(
        create_upload_router(
            prepare_screen,
            launch_job,
            active_store,
            current_hr,
            render_ops,
        )
    )

    @app.get("/v1/candidate/{thread_id}/dossier")
    def dossier(request: Request, thread_id: str, owner: str = Depends(current_owner)):
        row = owned_row(parse_id(thread_id), owner)
        if auth.identify(request).role != "hr" and not can_share_briefing(
            row.get("dossier")
        ):
            raise HTTPException(status_code=404, detail="심사 기록 없음")
        status = 200 if row["status"] in ("completed", "failed") else 202
        return JSONResponse(status_code=status, content=_jsonable(public_view(row)))

    @app.post("/v1/candidate/{thread_id}/publish")
    def publish(thread_id: str, owner: str = Depends(current_hr)):
        thread_id = parse_id(thread_id)
        owned_row(thread_id, owner)
        if notion_client is None:
            raise HTTPException(status_code=503, detail="발행 연결이 설정되지 않음")
        try:
            result = publish_run(
                thread_id, active_store(), notion_client, tracer=tracer
            )
        except ValueError:
            raise HTTPException(status_code=409, detail="완료된 심사만 발행할 수 있음")
        status = {
            "published": 200,
            "in_progress": 202,
            "not_eligible": 409,
            "not_approved": 409,
        }.get(result["status"], 502)
        return JSONResponse(status_code=status, content=result)

    app.include_router(
        create_review_router(current_hr, owned_row, active_store, notion_client, tracer)
    )

    # ---------- 화면 ----------

    # 면접관 보드: 대면 면접 후보군만 노출 (평가 미완료·서류 탈락은 HR 운영 화면에서만 확인)
    @app.get("/", response_class=HTMLResponse)
    def index(request: Request):
        try:
            owner = current_owner(request)
        except HTTPException:
            return TEMPLATES.TemplateResponse(request, "login.html", {"error": None})
        runs, counts = filter_runs_by_scope(
            active_store().list_runs(owner), "finalists"
        )
        return TEMPLATES.TemplateResponse(
            request,
            "index.html",
            {
                "owner": owner,
                "is_hr": auth.identify(request).role == "hr",
                "runs": runs,
                "counts": counts,
                "scope": "finalists",
                "ops": False,
            },
        )

    # HR 운영 화면: 전체·평가 미완료·서류 탈락·면접 후보 분류 확인
    @app.get("/ops", response_class=HTMLResponse)
    def ops_index(request: Request, scope: str = "all"):
        try:
            owner = current_hr(request)
        except HTTPException as exc:
            if exc.status_code != 401:
                raise
            return TEMPLATES.TemplateResponse(request, "login.html", {"error": None})
        return render_ops(request, owner, scope)

    @app.post("/login")
    def login(request: Request, api_key: str = Form(...)):
        require_same_origin(request)
        try:
            auth.authenticate(api_key)
        except HTTPException:
            pass
        else:
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(COOKIE_NAME, api_key, httponly=True, samesite="strict")
            return response
        return HTMLResponse(
            TEMPLATES.get_template("login.html").render(
                request=request, error="키가 올바르지 않음"
            ),
            status_code=401,
        )

    # 면접관 브리핑: 대면 면접 후보만 열람 (그 외는 카드 내용 없이 안내만 제공)
    @app.get("/view/{thread_id}", response_class=HTMLResponse)
    def view(request: Request, thread_id: str, owner: str = Depends(current_owner)):
        row = owned_row(parse_id(thread_id), owner)
        if not can_share_briefing(row.get("dossier")):
            if auth.identify(request).role != "hr":
                raise HTTPException(status_code=404, detail="심사 기록 없음")
            return TEMPLATES.TemplateResponse(
                request,
                "dossier.html",
                {"row": row, "briefing": None, "ops": False, "restricted": True},
                status_code=403,
            )
        return TEMPLATES.TemplateResponse(
            request,
            "dossier.html",
            {
                "row": row,
                "briefing": build_briefing_view(row),
                "ops": False,
                "restricted": False,
            },
        )

    # HR 운영용 상세: 후보 여부와 무관하게 심사 기록 확인
    @app.get("/ops/view/{thread_id}", response_class=HTMLResponse)
    def ops_view(
        request: Request,
        thread_id: str,
        review_error: int | None = None,
        owner: str = Depends(current_hr),
    ):
        row = owned_row(parse_id(thread_id), owner)
        return TEMPLATES.TemplateResponse(
            request,
            "dossier.html",
            {
                "row": row,
                "briefing": build_briefing_view(row),
                "ops": True,
                "restricted": False,
                "stale_run": is_run_stale(row, timeout_seconds),
                "review_error": review_error,
                "can_publish": notion_client is not None,
            },
        )

    return app


def _no_loader(name: str):
    raise DocumentFetchError("지원서 로더가 설정되지 않음")


def _no_pdf_extractor(content: bytes) -> list[dict[str, Any]]:
    raise DocumentReadError("PDF 추출기가 설정되지 않음")


def _jsonable(data: dict[str, Any]) -> Any:
    return json.loads(json.dumps(data, default=str, ensure_ascii=False))
