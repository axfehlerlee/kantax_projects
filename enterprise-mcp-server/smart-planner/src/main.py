from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from hmac import compare_digest
from shared.core.config import settings
from fastapi.staticfiles import StaticFiles
from business.presentation.routers.v1.router import router as business_router
from marketing.presentation.routers.v1.router import router as marketing_router
from planner.presentation.routers.v1.router import router as planner_router
from planner.presentation.routers.v1.slack_router import router as slack_router
from planner.presentation.web import ASSETS_DIR, router as web_router
from shared.core.exception_handlers import register_exception_handlers
from shared.core.logger import get_logger
from wiring import init_infrastructure, shutdown_infrastructure, wire_dependencies

logger = get_logger("main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("애플리케이션 시작: 전역 인프라 및 체크포인터 초기화...")
    await init_infrastructure()
    yield
    logger.info("애플리케이션 종료: 리소스 해제...")
    await shutdown_infrastructure()

app = FastAPI(
    title="워크플로우 오케스트레이션 실습",
    version="1.0.0",
    lifespan=lifespan,
)

register_exception_handlers(app)

@app.middleware("http")
async def protect_workflow_api(request: Request, call_next):
    # 외부 공개 SaaS가 아닌 로컬 실습 API. Slack은 자체 서명 검증을 사용한다.
    if request.url.path.startswith("/v1/") and request.url.path != "/v1/slack/interactions":
        local = request.client is not None and request.client.host in {"127.0.0.1", "::1"}
        origin = request.headers.get("origin")
        expected_origin = f"{request.url.scheme}://{request.url.netloc}"
        same_origin = origin is None or origin == expected_origin
        token = settings.PLANNER_ADMIN_TOKEN
        supplied = request.headers.get("x-planner-admin-token", "")
        if token:
            allowed = bool(supplied) and compare_digest(supplied.encode(), token.encode())
        else:
            allowed = local and same_origin and request.url.hostname in {"127.0.0.1", "localhost", "::1"}
        if not allowed:
            return JSONResponse({"detail": "Workflow API access denied"}, status_code=403)
    return await call_next(request)

# 의존성 조립 및 라우터 등록
wire_dependencies(app)
app.include_router(planner_router)
app.include_router(slack_router)
app.include_router(web_router)
app.mount("/planner-assets", StaticFiles(directory=ASSETS_DIR), name="planner_assets")

app.include_router(marketing_router)
app.include_router(business_router)
