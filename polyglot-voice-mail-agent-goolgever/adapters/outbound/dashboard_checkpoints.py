"""LangGraph 초안 노드와 계정별 PostgreSQL 체크포인트 어댑터."""

from contextlib import contextmanager
from hashlib import sha256
from threading import RLock
from datetime import UTC, datetime
from uuid import UUID

from psycopg.conninfo import make_conninfo
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt, Command
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver

from domain.draft_history import DraftState, refine_draft, critique_draft, CheckpointConflict, CheckpointMissing
from domain.activity import ActivityUnavailable


SCHEMA = """CREATE TABLE IF NOT EXISTS voice_mail_draft_threads (
    account TEXT NOT NULL, thread_id TEXT PRIMARY KEY, status TEXT NOT NULL,
    title TEXT NOT NULL, updated_at TEXT NOT NULL
)"""


def request_approval(state):
    """복원·수정된 초안의 명시적 발송 승인 대기."""
    decision = interrupt({"kind": "approval", "subject": state["subject"], "revision": state["revision"]})
    return {"approved": decision is True}


def build_dashboard_graph(saver):
    """외부 발송을 포함하지 않는 초안 보완·형식 검사·승인 그래프 조립."""
    graph = StateGraph(DraftState)
    graph.add_node("refine_draft", refine_draft)
    graph.add_node("critique_draft", critique_draft)
    graph.add_node("request_approval", request_approval)
    graph.add_edge(START, "refine_draft")
    graph.add_edge("refine_draft", "critique_draft")
    graph.add_edge("critique_draft", "request_approval")
    graph.add_edge("request_approval", END)
    return graph.compile(checkpointer=saver)


def config(thread, checkpoint=""):
    return {"configurable": {"thread_id": thread, "checkpoint_ns": "", **({"checkpoint_id": checkpoint} if checkpoint else {})}}


def summary(snapshot):
    return {"checkpoint_id": snapshot.config["configurable"].get("checkpoint_id"),
            "next": list(snapshot.next), "state": dict(snapshot.values), "created_at": snapshot.created_at,
            "parent_checkpoint_id": (snapshot.parent_config or {}).get("configurable", {}).get("checkpoint_id")}


class DashboardCheckpoints:
    def __init__(self, storage):
        self.storage = storage
        self.memory = InMemorySaver()
        self.memory_rows = {}
        self.lock = RLock()
        self.ready = set()

    @contextmanager
    def _session(self, owner, thread, *, demo, create=False):
        if not owner or (thread and (len(thread) != 64 or any(c not in "0123456789abcdef" for c in thread))):
            raise CheckpointMissing("이 계정의 초안 작업을 선택해 주세요.")
        persistent = bool(self.storage._dsn()) and not demo
        if not persistent and not demo and not self.storage.configured:
            raise ActivityUnavailable("초안 체크포인트를 저장할 데이터베이스 연결이 필요해요.")
        if not persistent:
            with self.lock:
                key = (owner, thread)
                if create:
                    self.memory_rows.setdefault(key, {"thread_id": thread, "status": "draft", "title": "", "updated_at": ""})
                rows = [dict(row) for (account, _), row in self.memory_rows.items() if account == owner]
                meta = self.memory_rows.get(key)
                if thread and not meta:
                    raise CheckpointMissing("이 계정에서 해당 초안을 찾을 수 없어요.")
                yield build_dashboard_graph(self.memory), meta, rows, False
            return
        # 동시 인덱스 생성 전 기존 업무 트랜잭션의 대기 방지
        with self.lock:
            if self.storage._dsn() not in self.ready:
                try:
                    with PostgresSaver.from_conn_string(make_conninfo(self.storage._dsn(), connect_timeout=5)) as initial:
                        initial.setup()
                except Exception:
                    raise ActivityUnavailable("초안 저장소를 준비할 수 없어요. 잠시 후 다시 확인해 주세요.") from None
                self.ready.add(self.storage._dsn())
        with self.storage.connection() as (conn, marker):
            conn.execute(SCHEMA)
            if thread:
                conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))", (thread,))
                if create:
                    conn.execute("INSERT INTO voice_mail_draft_threads VALUES (%s,%s,'draft','',%s) ON CONFLICT DO NOTHING",
                                 (owner, thread, datetime.now(UTC).isoformat()))
            rows = [{"thread_id": row[0], "status": row[1], "title": row[2], "updated_at": row[3]}
                    for row in conn.execute("SELECT thread_id,status,title,updated_at FROM voice_mail_draft_threads WHERE account=%s ORDER BY updated_at DESC LIMIT 30", (owner,)).fetchall()]
            requested = conn.execute("SELECT thread_id,status,title,updated_at FROM voice_mail_draft_threads WHERE account=%s AND thread_id=%s", (owner, thread)).fetchone() if thread else None
            meta = ({"thread_id": requested[0], "status": requested[1], "title": requested[2], "updated_at": requested[3]} if requested else None)
            if thread and not meta:
                raise CheckpointMissing("이 계정에서 해당 초안을 찾을 수 없어요.")
            if not thread:
                yield None, None, rows, True
                return
            # 그래프 상태와 작업 메타데이터의 동일 트랜잭션 확정
            yield build_dashboard_graph(PostgresSaver(conn)), meta, rows, True
            conn.execute("UPDATE voice_mail_draft_threads SET status=%s,title=%s,updated_at=%s WHERE account=%s AND thread_id=%s",
                         (meta["status"], meta["title"], datetime.now(UTC).isoformat(), owner, thread))

    @staticmethod
    def _head(graph, thread, expected):
        snapshot = graph.get_state(config(thread))
        current = snapshot.config["configurable"].get("checkpoint_id", "") if snapshot.created_at else ""
        if current != expected:
            raise CheckpointConflict("초안이 다른 화면에서 바뀌었어요. 최신 이력을 다시 불러와 주세요.")
        return snapshot

    def record(self, owner, task, payload, expected_head, *, demo):
        thread = sha256(("dashboard-draft-v1/" + owner + "/" + task).encode()).hexdigest()
        with self._session(owner, thread, demo=demo, create=True) as (graph, meta, _, persistent):
            if meta["status"] != "draft":
                raise CheckpointConflict("이미 발송한 초안은 변경하거나 복원할 수 없어요.")
            previous = self._head(graph, thread, expected_head)
            if previous.created_at and all(previous.values.get(key) == value for key, value in payload.items()):
                return thread, previous.config["configurable"]["checkpoint_id"]
            values = {**payload, "revision": previous.values.get("revision", 0) + 1, "approved": None,
                      "subject_edit": "", "body_edit": "", "review_checks": []}
            if previous.created_at:
                fork = graph.update_state(previous.config, values, as_node=START)
                graph.invoke(None, fork, durability="sync")
            else:
                graph.invoke(values, config(thread), durability="sync")
            head = graph.get_state(config(thread))
            meta["title"] = payload["subject"]
            meta["updated_at"] = datetime.now(UTC).isoformat()
            return thread, head.config["configurable"]["checkpoint_id"]

    def history(self, owner, thread, *, demo):
        with self._session(owner, thread, demo=demo) as (graph, meta, rows, persistent):
            items = [summary(item) for item in graph.get_state_history(config(thread), limit=200)] if thread else []
            latest = summary(graph.get_state(config(thread))) if thread else {}
            return {"thread_id": thread, "threads": rows, "history": items, "latest": latest,
                    "persistent": persistent, "status": meta["status"] if meta else ""}

    def restore(self, owner, thread, checkpoint, expected_head, recipient, changes, *, demo):
        try:
            UUID(checkpoint)
        except (ValueError, TypeError, AttributeError):
            raise CheckpointMissing("복원할 저장 지점을 선택해 주세요.") from None
        if any(key not in {"subject", "body"} or not isinstance(value, str) or not value.strip() for key, value in changes.items()):
            raise ValueError("수정할 제목이나 본문을 확인해 주세요.")
        with self._session(owner, thread, demo=demo) as (graph, meta, _, persistent):
            current = self._head(graph, thread, expected_head)
            if meta["status"] != "draft":
                raise CheckpointConflict("이미 발송한 메일과 일정은 복원으로 되돌릴 수 없어요.")
            source = graph.get_state(config(thread, checkpoint))
            if (not source.created_at or source.next not in {("critique_draft",), ("refine_draft",)}
                    or source.values.get("recipient_key") != recipient):
                raise CheckpointConflict("현재 수신자의 평가 또는 보완 직전 저장 지점을 선택해 주세요.")
            critique_draft({**source.values, **changes})
            fork = graph.update_state(source.config, {**changes, "approved": None,
                                      "revision": current.values.get("revision", 0) + 1,
                                      "subject_edit": "", "body_edit": "", "review_checks": []})
            graph.invoke(None, fork, durability="sync")
            result = graph.get_state(config(thread))
            meta["title"] = result.values["subject"]
            return dict(result.values), result.config["configurable"]["checkpoint_id"]

    def approve(self, owner, thread, expected_head, *, demo):
        with self._session(owner, thread, demo=demo) as (graph, meta, _, persistent):
            state = self._head(graph, thread, expected_head)
            if meta["status"] != "draft":
                raise CheckpointConflict("이미 처리한 초안이에요. 발송 이력을 확인해 주세요.")
            if state.values.get("approved") is not True:
                if state.next != ("request_approval",):
                    raise CheckpointConflict("검토할 초안을 다시 불러와 주세요.")
                graph.invoke(Command(resume=True), state.config, durability="sync")
            return graph.get_state(config(thread)).config["configurable"]["checkpoint_id"]

    def close(self, owner, thread, *, demo):
        with self._session(owner, thread, demo=demo) as (_, meta, rows, persistent):
            meta["status"] = "sent"

    def reopen(self, owner, thread, expected_head, *, demo):
        with self._session(owner, thread, demo=demo) as (graph, meta, rows, persistent):
            state = self._head(graph, thread, expected_head)
            if (meta["status"] != "draft" or state.values.get("approved") is not None
                    or state.next != ("request_approval",) or not state.values.get("task_id")):
                raise CheckpointConflict("발송을 요청한 적이 없는 승인 대기 초안만 다시 열 수 있어요. 기존 발송 결과를 먼저 확인해 주세요.")
            return dict(state.values)
