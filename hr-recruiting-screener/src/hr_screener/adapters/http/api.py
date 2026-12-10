import asyncio
import hashlib
import hmac
import json
import logging
import os
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError

from hr_screener.adapters.http.presenters import (
    build_briefing_view,
    filter_runs_by_scope,
    is_run_stale,
)
from hr_screener.adapters.http.schemas import DossierResponse, ScreenRequest
from hr_screener.application.ingestion import ingest_candidate
from hr_screener.application.ports import (
    DocumentSource,
    NotionClient,
    PdfExtractor,
    RunStore,
    ScreeningTracer,
)
from hr_screener.application.screening import arun_screening, publish_run, run_screening
from hr_screener.domain.briefing import is_interview_candidate
from hr_screener.domain.errors import DocumentFetchError, DocumentReadError
from hr_screener.domain.evidence import content_hash
from hr_screener.domain.state import validate_thread_id

API_KEYS_ENV = "HR_SCREENER_API_KEYS"
COOKIE_NAME = "hr_screener_key"
TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
logger = logging.getLogger(__name__)


# 브라우저 폼 출처 검증: 교차 사이트·같은 사이트의 다른 출처 제출 차단
def require_same_origin(request: Request) -> None:
    site = request.headers.get("sec-fetch-site")
    if site is not None and site not in ("same-origin", "none"):
        raise HTTPException(status_code=403, detail="같은 출처에서만 제출할 수 있음")
    source = request.headers.get("origin") or request.headers.get("referer")
    if source is None:
        return

    def origin(url: str):
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            raise ValueError("유효하지 않은 출처")
        return (
            parsed.scheme,
            parsed.hostname,
            parsed.port or (443 if parsed.scheme == "https" else 80),
        )

    try:
        matches = origin(source) == origin(str(request.base_url))
    except ValueError:
        matches = False
    if not matches:
        raise HTTPException(status_code=403, detail="같은 출처에서만 제출할 수 있음")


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


# API 키 파싱: "이름:키,이름:키" 형식 환경 변수 값을 {이름: 키}로 변환
def parse_api_keys(raw: str | None) -> dict[str, str]:
    keys = {}
    for item in (raw or "").split(","):
        name, sep, key = item.strip().partition(":")
        if sep and name and key:
            keys[name] = key
    return keys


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
) -> FastAPI:
    app = FastAPI(title="HR Screener", docs_url=None, redoc_url=None, lifespan=lifespan)
    keys = (
        api_keys
        if api_keys is not None
        else parse_api_keys(os.environ.get(API_KEYS_ENV))
    )
    executor = ThreadPoolExecutor(max_workers=4)

    def active_store() -> RunStore:
        current = store if store is not None else getattr(app.state, "run_store", None)
        if current is None:
            raise HTTPException(status_code=503, detail="저장소가 초기화되지 않음")
        return current

    # 호출자 확인: 헤더 또는 쿠키의 키를 상수 시간으로 비교해 소유자 이름 반환 (키가 설정되지 않으면 모두 거부)
    def current_owner(request: Request) -> str:
        supplied = (
            request.headers.get("x-api-key") or request.cookies.get(COOKIE_NAME) or ""
        )
        for name, key in keys.items():
            if hmac.compare_digest(supplied.encode(), key.encode()):
                return name
        raise HTTPException(status_code=401, detail="인증 필요")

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
        body: ScreenRequest, owner: str
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        run_store = active_store()
        try:
            application = (application_loader or _no_loader)(body.application_file)
            resume = document_source.fetch(body.resume_file)
        except DocumentFetchError:
            raise HTTPException(status_code=404, detail="문서를 찾을 수 없음")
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
            candidate = ingest_candidate(
                application,
                document_source,
                body.resume_file,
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
            scope if scope in ("all", "pending", "rejected", "finalists") else "all"
        )
        runs, counts = filter_runs_by_scope(
            active_store().list_runs(owner), valid_scope
        )
        return TEMPLATES.TemplateResponse(
            request,
            "index.html",
            {
                "owner": owner,
                "runs": runs,
                "counts": counts,
                "scope": valid_scope,
                "ops": True,
                "examples": form_examples or {},
                "form_error": error,
            },
            status_code=status,
        )

    # 화면 심사 접수: 심사 ID를 서버가 만들고, 실행을 맡긴 뒤 바로 상세 화면으로 이동
    def submit_form(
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
            _, candidate = prepare_screen(body, owner)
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

        @app.post("/ops/screen")
        async def screen_form_async(
            request: Request,
            application_file: str = Form(..., max_length=200),
            resume_file: str = Form(..., max_length=200),
            owner: str = Depends(current_owner),
        ):
            return submit_form(
                request, application_file, resume_file, owner, launch_async
            )

        @app.post("/v1/candidate/screen")
        async def screen_async(
            body: ScreenRequest, owner: str = Depends(current_owner)
        ):
            cached, candidate = prepare_screen(body, owner)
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

        @app.post("/ops/screen")
        def screen_form(
            request: Request,
            application_file: str = Form(..., max_length=200),
            resume_file: str = Form(..., max_length=200),
            owner: str = Depends(current_owner),
        ):
            return submit_form(request, application_file, resume_file, owner, launch)

        @app.post("/v1/candidate/screen")
        def screen(body: ScreenRequest, owner: str = Depends(current_owner)):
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

    @app.get("/v1/candidate/{thread_id}/dossier")
    def dossier(thread_id: str, owner: str = Depends(current_owner)):
        row = owned_row(parse_id(thread_id), owner)
        status = 200 if row["status"] in ("completed", "failed") else 202
        return JSONResponse(status_code=status, content=_jsonable(public_view(row)))

    @app.post("/v1/candidate/{thread_id}/publish")
    def publish(thread_id: str, owner: str = Depends(current_owner)):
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
        status = {"published": 200, "in_progress": 202, "not_eligible": 409}.get(
            result["status"], 502
        )
        return JSONResponse(status_code=status, content=result)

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
            owner = current_owner(request)
        except HTTPException:
            return TEMPLATES.TemplateResponse(request, "login.html", {"error": None})
        return render_ops(request, owner, scope)

    @app.post("/login")
    def login(request: Request, api_key: str = Form(...)):
        for key in keys.values():
            if hmac.compare_digest(api_key.encode(), key.encode()):
                response = RedirectResponse("/", status_code=303)
                response.set_cookie(
                    COOKIE_NAME, api_key, httponly=True, samesite="strict"
                )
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
        if not is_interview_candidate(row.get("dossier")):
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
    def ops_view(request: Request, thread_id: str, owner: str = Depends(current_owner)):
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
            },
        )

    return app


def _no_loader(name: str):
    raise DocumentFetchError("지원서 로더가 설정되지 않음")


def _no_pdf_extractor(content: bytes) -> list[dict[str, Any]]:
    raise DocumentReadError("PDF 추출기가 설정되지 않음")


def _jsonable(data: dict[str, Any]) -> Any:
    return json.loads(json.dumps(data, default=str, ensure_ascii=False))
