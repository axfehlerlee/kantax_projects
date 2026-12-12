from datetime import datetime, timezone
import asyncio
from collections.abc import Callable
import uuid
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import ValidationError

from hr_screener.application.ports import RunStore
from hr_screener.adapters.http.schemas import ApplicantInput, ScreenRequest
from hr_screener.adapters.http.auth import require_same_origin

from hr_screener.domain.evidence import content_hash

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
UPLOAD_BODY_LIMIT = MAX_UPLOAD_BYTES + 16 * 1024


# 업로드 문서 구성: 크기·형식 검사와 경로 없는 식별자 생성, 임시 업로드 자원 해제
async def read_document(upload: UploadFile) -> dict[str, Any]:
    try:
        content = await upload.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="PDF는 20MB 이하여야 함")
        if upload.content_type not in (
            "application/pdf",
            "application/octet-stream",
            None,
        ):
            raise HTTPException(status_code=422, detail="PDF 파일을 선택해 주세요")
        if not content.startswith(b"%PDF-"):
            raise HTTPException(status_code=422, detail="PDF 파일을 확인해 주세요")
        name = (upload.filename or "resume.pdf").replace("\\", "/").rsplit("/", 1)[-1]
        return {
            "file_id": f"upload-{content_hash(content)}.pdf",
            "name": name[:200] or "resume.pdf",
            "modified": datetime.now(timezone.utc).isoformat(),
            "content": content,
        }
    finally:
        await upload.close()


# 업로드 라우터 조립: 기존 접수·실행·저장소 경계와 HR 인증의 명시적 연결
def create_upload_router(
    prepare: Callable,
    launch: Callable[[dict[str, Any], str, str], None],
    store: Callable[[], RunStore],
    require_hr: Callable,
    render_ops: Callable,
) -> APIRouter:
    router = APIRouter()

    @router.post(
        "/ops/upload",
        max_body_size=UPLOAD_BODY_LIMIT,
        form_limits={"max_files": 1, "max_fields": 6, "max_part_size": 2048},
    )
    @router.post(
        "/v1/candidate/upload",
        max_body_size=UPLOAD_BODY_LIMIT,
        form_limits={"max_files": 1, "max_fields": 6, "max_part_size": 2048},
    )
    async def upload_candidate(
        request: Request,
        applicant_name: str = Form(..., min_length=1, max_length=100),
        target_role: str = Form(..., min_length=1, max_length=50),
        years_of_exp: float | None = Form(None),
        expected_salary: int | None = Form(None),
        thread_id: str | None = Form(None, max_length=36),
        resume: UploadFile = File(...),
        owner: str = Depends(require_hr),
    ):
        require_same_origin(request)
        browser_form = request.url.path == "/ops/upload"
        try:
            application = ApplicantInput(
                applicant_name=applicant_name,
                target_role=target_role,
                years_of_exp=years_of_exp,
                expected_salary=expected_salary,
            ).model_dump()
            document = await read_document(resume)
            body = ScreenRequest(
                thread_id=thread_id or str(uuid.uuid4()),
                application_file="uploaded",
                resume_file=document["file_id"],
            )
            cached, candidate = await asyncio.to_thread(
                prepare, body, owner, application, document
            )
            if cached is not None:
                return cached
            assert candidate is not None
            if not candidate["resume_facts"]:
                store().save(
                    body.thread_id, "failed", "ingest", last_error="NoResumeFacts"
                )
                raise HTTPException(
                    status_code=422,
                    detail="경력 문장을 추출하지 못했습니다. PDF 원문과 OCR 설정을 확인해 주세요",
                )
            try:
                launch(candidate, body.thread_id, owner)
            except Exception as exc:
                store().save(
                    body.thread_id, "failed", "start", last_error=type(exc).__name__
                )
                raise HTTPException(status_code=500, detail="심사를 시작하지 못함")
        except ValidationError:
            if browser_form:
                return render_ops(
                    request, owner, "all", "지원자 입력 형식을 확인해 주세요", 422
                )
            raise HTTPException(
                status_code=422, detail="지원자 입력 형식을 확인해 주세요"
            )
        except HTTPException as exc:
            if browser_form:
                return render_ops(
                    request, owner, "all", str(exc.detail), exc.status_code
                )
            raise
        if browser_form:
            return RedirectResponse(f"/ops/view/{body.thread_id}", status_code=303)
        return JSONResponse(
            status_code=202,
            content={
                "thread_id": body.thread_id,
                "status": "pending",
                "dossier_url": f"/v1/candidate/{body.thread_id}/dossier",
            },
        )

    return router
