import hmac
import ipaddress
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID, uuid4

import psycopg
from a2wsgi import WSGIMiddleware
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field

from adapters.outbound.slack_approvals import (
    APPROVAL_PATH,
    APPROVAL_RESPONSE_HEADERS,
    ApprovalConfigurationError,
    ApprovalDeliveryError,
    ApprovalLinkSettings,
    ExpiredApprovalToken,
    InvalidApprovalToken,
    install_approval_log_redaction,
    render_approval_page,
    send_slack_approval_link,
    verify_approval_token,
)
from adapters.inbound.web.dashboard import app as dashboard, templates
from adapters.outbound.configuration import demo_mode
from adapters.outbound.langgraph_workflow import build_mail_graph


ThreadId = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[\w-]+$")]


# 음성 메일 실행 요청 형식
class ProcessRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    audio_path: str = Field(min_length=1, max_length=4096, pattern=r"^[^\x00-\x1f\x7f]+$")
    thread_id: ThreadId


class RecipientSelection(BaseModel):
    checkpoint_id: UUID
    email: str = Field(min_length=1, max_length=254)


class TimeTravelRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    checkpoint_id: UUID
    expected_head: UUID
    subject: str | None = Field(default=None, min_length=1)
    body: str | None = Field(default=None, min_length=1)
    feedback: str | None = Field(default=None, min_length=1)


# 서버 수명에 맞춘 체크포인트 연결 관리
@asynccontextmanager
async def lifespan(app: FastAPI):
    install_approval_log_redaction()
    db_url = os.environ["VOICE_MAIL_DATABASE_URL"]
    async with AsyncPostgresSaver.from_conn_string(db_url) as saver:
        await saver.setup()
        app.state.checkpointer = saver
        app.state.mail_graph = build_mail_graph(checkpointer=saver)
        yield


app = FastAPI(lifespan=lifespan)


@app.middleware("http")
async def approval_headers(request: Request, call_next):
    if not request.url.path.startswith(APPROVAL_PATH):
        return await call_next(request)
    response = await call_next(request)
    response.headers.update(APPROVAL_RESPONSE_HEADERS)
    return response


def _local(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def require_operator(request: Request):
    key = os.environ.get("VOICE_MAIL_API_TOKEN", "")
    if key:
        supplied = request.headers.get("Authorization", "")
        if hmac.compare_digest(supplied.encode(), ("Bearer " + key).encode()):
            return
    elif (
        not os.environ.get("APPROVAL_BASE_URL")
        and request.client and _local(request.client.host)
        and _local(request.url.hostname or "")
    ):
        return
    raise HTTPException(401, "운영 API 인증이 필요합니다.", headers={"WWW-Authenticate": "Bearer"})


operator = [Depends(require_operator)]


def _config(thread_id: str, checkpoint_id: str | None = None):
    fields = {"thread_id": thread_id}
    if checkpoint_id:
        fields["checkpoint_id"] = checkpoint_id
    return {"configurable": fields}


# 같은 작업의 선택·승인·재실행 직렬화
@asynccontextmanager
async def _thread_lock(thread_id: str):
    async with await psycopg.AsyncConnection.connect(os.environ["VOICE_MAIL_DATABASE_URL"]) as conn:
        query = await conn.execute(
            "SELECT pg_try_advisory_xact_lock(hashtextextended(%s, 0))", (thread_id,)
        )
        if not (await query.fetchone())[0]:
            raise HTTPException(409, "이 작업이 처리 중입니다. 잠시 후 다시 시도해 주세요.")
        yield


def _audio_path(value: str) -> Path:
    root = Path(os.environ.get("VOICE_MAIL_AUDIO_DIR", "uploads")).resolve()
    try:
        path = (root / value).resolve(strict=False)
    except (OSError, ValueError, RuntimeError):
        raise HTTPException(422, "사용할 수 없는 녹음 경로입니다.") from None
    if not path.is_relative_to(root) or path.suffix.lower() not in {".mp3", ".m4a", ".wav"}:
        raise HTTPException(422, "녹음 폴더 안의 WAV, MP3 또는 M4A 파일이 필요합니다.")
    return path


def _id(snapshot):
    return snapshot.config["configurable"].get("checkpoint_id") if snapshot.created_at else None


def _pending(snapshot):
    return snapshot.interrupts[0].value if snapshot.interrupts else None


def _require_mail_flow(snapshot):
    if snapshot.values.get("workflow_version") != 1 and snapshot.metadata.get("voice_mail_flow") != 1:
        raise HTTPException(409, "이전 실행 형식의 이력입니다. 새 작업 번호를 사용해 주세요.")


def _summary(snapshot):
    values = snapshot.values
    pending = _pending(snapshot)
    if pending:
        status = "awaiting_" + pending["kind"]
    elif snapshot.next:
        status = "in_progress"
    else:
        status = values.get("send_status", "completed")
    return {
        "checkpoint_id": _id(snapshot), "status": status, "pending": pending,
        "next": snapshot.next, "state": values,
    }


async def _snapshot(graph, thread_id, checkpoint_id=None):
    state = await graph.aget_state(_config(thread_id, checkpoint_id))
    if not _id(state):
        raise HTTPException(404, "작업 또는 체크포인트를 찾을 수 없습니다.")
    return state


def _expect(state, checkpoint_id, kind):
    pending = _pending(state)
    if _id(state) != str(checkpoint_id) or not pending or pending.get("kind") != kind:
        raise HTTPException(409, "현재 대기 중인 요청과 일치하지 않습니다.")
    return pending


async def _notify(thread_id, checkpoint_id):
    try:
        settings = ApprovalLinkSettings.from_env()
        await send_slack_approval_link(thread_id, checkpoint_id, settings)
    except ApprovalConfigurationError:
        return "configuration_required"
    except ApprovalDeliveryError:
        return "delivery_failed"
    return "sent"


async def _advance(graph, thread_id, input_data, config):
    try:
        await graph.ainvoke(input_data, config=config, durability="sync")
    except psycopg.Error:
        raise HTTPException(503, "체크포인트 저장소에 연결할 수 없습니다.") from None
    except FileNotFoundError:
        raise HTTPException(404, "녹음 파일을 찾을 수 없습니다.") from None
    except Exception:
        raise HTTPException(502, "작업을 완료할 수 없습니다. 실행 이력을 확인한 뒤 다시 시도해 주세요.") from None
    state = await _snapshot(graph, thread_id)
    result = _summary(state)
    if result["status"] == "awaiting_approval":
        result["notification"] = await _notify(thread_id, _id(state))
    return result


@app.post("/v1/voice-mail/process", dependencies=operator)
async def process(payload: ProcessRequest):
    path = _audio_path(payload.audio_path)
    graph = app.state.mail_graph
    config = _config(payload.thread_id)
    async with _thread_lock(payload.thread_id):
        current = await graph.aget_state(config)
        if _id(current):
            _require_mail_flow(current)
            original = current.metadata.get("voice_mail_audio") or current.values.get("audio_path")
            if original != str(path):
                raise HTTPException(409, "이 작업 번호는 다른 녹음에 사용되었습니다.")
            if _pending(current) or not current.next:
                return _summary(current)
            return await _advance(graph, payload.thread_id, None, config)
        if not path.is_file():
            raise HTTPException(404, "녹음 파일을 찾을 수 없습니다.")
        config["metadata"] = {"voice_mail_audio": str(path), "voice_mail_flow": 1}
        initial = {"audio_path": str(path), "iteration_count": 0, "workflow_version": 1}
        return await _advance(graph, payload.thread_id, initial, config)


@app.get("/v1/voice-mail/{thread_id}/history", dependencies=operator)
async def history(thread_id: ThreadId):
    graph = app.state.mail_graph
    # 같은 조회에서 최신 상태와 이력 일치
    async with _thread_lock(thread_id):
        current = await _snapshot(graph, thread_id)
        items = []
        async for item in graph.aget_state_history(_config(thread_id)):
            parent = (item.parent_config or {}).get("configurable", {})
            items.append({
                **_summary(item), "created_at": item.created_at,
                "parent_checkpoint_id": parent.get("checkpoint_id"),
            })
        return {"thread_id": thread_id, "latest": _summary(current), "history": items}


@app.post("/v1/voice-mail/{thread_id}/recipient", dependencies=operator)
async def select_recipient(thread_id: ThreadId, payload: RecipientSelection):
    graph = app.state.mail_graph
    async with _thread_lock(thread_id):
        current = await _snapshot(graph, thread_id)
        pending = _expect(current, payload.checkpoint_id, "recipient")
        if payload.email not in {c["email"] for c in pending["candidates"]}:
            raise HTTPException(422, "후보에 포함된 이메일을 선택해 주세요.")
        return await _advance(graph, thread_id, Command(resume=payload.email), _config(thread_id))


@app.post("/v1/voice-mail/{thread_id}/notify", dependencies=operator)
async def notify_again(thread_id: ThreadId, checkpoint_id: UUID):
    async with _thread_lock(thread_id):
        current = await _snapshot(app.state.mail_graph, thread_id)
        _expect(current, checkpoint_id, "approval")
        return {"notification": await _notify(thread_id, str(checkpoint_id))}


@app.post("/v1/voice-mail/{thread_id}/time-travel", dependencies=operator)
async def time_travel(thread_id: ThreadId, payload: TimeTravelRequest):
    graph = app.state.mail_graph
    async with _thread_lock(thread_id):
        current = await _snapshot(graph, thread_id)
        if _id(current) != str(payload.expected_head):
            raise HTTPException(409, "작업이 갱신되었습니다. 이력을 다시 확인해 주세요.")
        source = await _snapshot(graph, thread_id, str(payload.checkpoint_id))
        _require_mail_flow(source)
        if source.next not in {("critique_draft",), ("refine_draft",)} or not source.values.get("recipient_email"):
            raise HTTPException(422, "평가 또는 보완 직전의 체크포인트를 선택해 주세요.")
        if source.next == ("refine_draft",):
            if payload.subject is not None or payload.body is not None:
                raise HTTPException(422, "보완 직전에는 보완 피드백을 수정할 수 있습니다.")
            changes = {"feedback": payload.feedback or source.values["feedback"]}
        else:
            if payload.feedback is not None:
                raise HTTPException(422, "평가 직전에는 초안 제목과 본문을 수정할 수 있습니다.")
            changes = {
                "subject": payload.subject or source.values["subject"],
                "body": payload.body or source.values["body"],
                "quality_score": None, "feedback": None,
            }
        changes.update(approved=None, send_status=None)
        fork = await graph.aupdate_state(source.config, changes)
        return await _advance(graph, thread_id, None, fork)


def _claims(token):
    try:
        return verify_approval_token(token)
    except ApprovalConfigurationError:
        raise HTTPException(503, "승인 링크 설정이 필요합니다.", headers=APPROVAL_RESPONSE_HEADERS) from None
    except ExpiredApprovalToken:
        raise HTTPException(410, "승인 링크가 만료되었습니다.", headers=APPROVAL_RESPONSE_HEADERS) from None
    except InvalidApprovalToken:
        raise HTTPException(403, "유효하지 않은 승인 링크입니다.", headers=APPROVAL_RESPONSE_HEADERS) from None


@app.get("/v1/voice-mail/approvals/{token}", response_class=HTMLResponse, include_in_schema=False)
async def approval_page(token: str):
    claims = _claims(token)
    current = await _snapshot(app.state.mail_graph, claims.thread_id)
    draft = _expect(current, claims.checkpoint_id, "approval")
    html = render_approval_page(token, draft["body"], subject=draft["subject"], recipient=draft["recipient_email"])
    return HTMLResponse(html, headers=APPROVAL_RESPONSE_HEADERS)


@app.post("/v1/voice-mail/approvals/{token}", response_class=HTMLResponse, include_in_schema=False)
async def submit_approval(token: str, decision: Literal["approve", "reject"]):
    claims = _claims(token)
    async with _thread_lock(claims.thread_id):
        _claims(token)
        current = await _snapshot(app.state.mail_graph, claims.thread_id)
        _expect(current, claims.checkpoint_id, "approval")
        await _advance(
            app.state.mail_graph, claims.thread_id,
            Command(resume=decision == "approve"), _config(claims.thread_id),
        )
        text = "승인했습니다." if decision == "approve" else "거절했습니다."
        return HTMLResponse(text, headers=APPROVAL_RESPONSE_HEADERS)


def require_recording_demo(request: Request):
    require_operator(request)
    if not demo_mode() or os.environ.get("SLACK_APPROVAL_WEBHOOK_URL"):
        raise HTTPException(403, "로컬 모의 발송 모드에서 사용할 수 있어요.")
    if request.headers.get("X-Recording-UI") != "1" or request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "녹음 작성 화면을 다시 열어 주세요.")


@app.get("/recording", response_class=HTMLResponse, include_in_schema=False)
async def recording_page():
    return HTMLResponse(templates.get_template("recording.html").render(account={}, demo=demo_mode()),
                        headers={"Cache-Control": "no-store"})


@app.post("/recording/analyze", dependencies=[Depends(require_recording_demo)])
async def analyze_recording(request: Request, extension: Literal["wav", "mp3", "m4a"]):
    thread_id = "recording-" + uuid4().hex
    path = _audio_path(f"{thread_id}.{extension}")
    path.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with path.open("xb") as audio:
            async for block in request.stream():
                size += len(block)
                if size > 20 * 1024 * 1024:
                    raise HTTPException(413, "20 MB 이하의 파일을 선택해 주세요.")
                audio.write(block)
        if not size:
            raise HTTPException(422, "빈 파일입니다.")
        result = await process(ProcessRequest(thread_id=thread_id, audio_path=path.name))
        return {"thread_id": thread_id, **result}
    finally:
        path.unlink(missing_ok=True)


class RecordingDecision(BaseModel):
    checkpoint_id: UUID
    approved: bool


@app.post("/recording/{thread_id}/decision", dependencies=[Depends(require_recording_demo)])
async def recording_decision(thread_id: ThreadId, payload: RecordingDecision):
    if not thread_id.startswith("recording-"):
        raise HTTPException(404, "녹음 작업을 찾을 수 없어요.")
    graph = app.state.mail_graph
    async with _thread_lock(thread_id):
        current = await _snapshot(graph, thread_id)
        _expect(current, payload.checkpoint_id, "approval")
        return await _advance(graph, thread_id, Command(resume=payload.approved), _config(thread_id))


# API 경로 등록 후 대시보드와 미팅 편집기 연결
app.mount("/", WSGIMiddleware(dashboard), name="dashboard")
