"""HTTPS 개인 대시보드의 단일 프로세스 배포 진입점."""

from urllib.parse import urlsplit

from a2wsgi import WSGIMiddleware
from fastapi import FastAPI

from adapters.outbound.configuration import access_restricted, demo_mode
from adapters.inbound.web.dashboard import app as dashboard, identity
from bootstrap import activity_repository


def hosted_dashboard(environ, start_response):
    if demo_mode() or not access_restricted() or not identity.configured or not identity.origin.startswith("https://"):
        start_response("503 Service Unavailable", [("Content-Type", "text/plain; charset=utf-8"), ("Cache-Control", "no-store")])
        return ["실제 발송 모드, 실습 계정과 HTTPS Google 로그인 설정을 확인해 주세요.".encode()]
    if not activity_repository.configured:
        start_response("503 Service Unavailable", [("Content-Type", "text/plain; charset=utf-8"), ("Cache-Control", "no-store")])
        return ["메일·일정 이력의 영구 저장소 연결이 필요해요.".encode()]
    if environ.get("HTTP_HOST", "").lower() != urlsplit(identity.origin).netloc:
        start_response("400 Bad Request", [("Content-Type", "text/plain; charset=utf-8")])
        return ["등록된 대시보드 주소에서 열어 주세요.".encode()]
    # 호스팅 입구에서 TLS가 종료되는 등록 도메인의 원래 스킴
    environ["wsgi.url_scheme"] = "https"
    environ["voice_mail.dashboard_only"] = True
    return dashboard(environ, start_response)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.get("/health")
def health():
    return {"status": "ok"}


app.mount("/", WSGIMiddleware(hosted_dashboard))
