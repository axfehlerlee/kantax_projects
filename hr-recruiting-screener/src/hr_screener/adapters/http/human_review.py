from typing import Literal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from hr_screener.adapters.http.auth import require_same_origin
from hr_screener.application.human_review import ReviewConflict, review_run
from hr_screener.application.screening import publish_run
from hr_screener.domain.state import validate_thread_id


class ReviewRequest(BaseModel):
    action: Literal["approve", "hold"]
    expected_version: int = Field(ge=0)
    note: str = Field(default="", max_length=1000)
    confirmed: bool = False


# HR 검토 라우터: 인증된 소유 그룹의 명시적 공개 승인·보류 및 발행 재시도


def create_review_router(current_hr, owned_row, active_store, notion_client, tracer):
    router = APIRouter()

    def identify(thread_id, owner):
        try:
            thread_id = validate_thread_id(thread_id)
        except ValueError:
            raise HTTPException(status_code=422, detail="유효한 심사 ID 필요")
        owned_row(thread_id, owner)
        return thread_id

    def apply(thread_id, body, owner):
        thread_id = identify(thread_id, owner)
        try:
            return review_run(
                thread_id,
                active_store(),
                owner,
                body.action,
                body.expected_version,
                body.note,
                body.confirmed,
                notion_client,
                tracer,
            )
        except ReviewConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    @router.post("/v1/candidate/{thread_id}/review")
    def review_api(
        request: Request,
        thread_id: str,
        body: ReviewRequest,
        owner: str = Depends(current_hr),
    ):
        require_same_origin(request)
        return apply(thread_id, body, owner)

    @router.post("/ops/review/{thread_id}")
    def review_form(
        request: Request,
        thread_id: str,
        action: Literal["approve", "hold"] = Form(...),
        expected_version: int = Form(..., ge=0),
        note: str = Form("", max_length=1000),
        confirmed: bool = Form(False),
        owner: str = Depends(current_hr),
    ):
        require_same_origin(request)
        try:
            apply(
                thread_id,
                ReviewRequest(
                    action=action,
                    expected_version=expected_version,
                    note=note,
                    confirmed=confirmed,
                ),
                owner,
            )
        except HTTPException as exc:
            if exc.status_code not in (409, 422):
                raise
            return RedirectResponse(
                f"/ops/view/{thread_id}?review_error={exc.status_code}", status_code=303
            )
        return RedirectResponse(f"/ops/view/{thread_id}", status_code=303)

    @router.post("/ops/review/{thread_id}/publish")
    def publish_form(
        request: Request, thread_id: str, owner: str = Depends(current_hr)
    ):
        require_same_origin(request)
        thread_id = identify(thread_id, owner)
        if notion_client is None:
            raise HTTPException(status_code=503, detail="발행 연결이 설정되지 않음")
        try:
            publish_run(thread_id, active_store(), notion_client, tracer=tracer)
        except ValueError:
            raise HTTPException(status_code=409, detail="완료된 심사 필요")
        return RedirectResponse(f"/ops/view/{thread_id}", status_code=303)

    return router
