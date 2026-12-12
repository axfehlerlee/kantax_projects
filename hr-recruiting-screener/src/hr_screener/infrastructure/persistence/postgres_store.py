from typing import Any

from psycopg.types.json import Jsonb

SCHEMA_SQL = [
    """
    create table if not exists screening_runs (
        thread_id     uuid primary key,
        status        text not null,
        current_stage text,
        last_error    text,
        target_role   text,
        dossier       jsonb,
        created_at    timestamptz not null default now(),
        updated_at    timestamptz not null default now()
    )
    """,
    "alter table screening_runs add column if not exists owner text",
    "alter table screening_runs add column if not exists input_hash text",
    """
    create table if not exists publications (
        publish_key  text primary key,
        thread_id    uuid not null,
        card_version integer not null,
        status       text not null,
        page_id      text,
        url          text,
        last_error   text,
        created_at   timestamptz not null default now(),
        updated_at   timestamptz not null default now()
    )
    """,
]

RUN_COLUMNS = "thread_id, status, current_stage, last_error, target_role, dossier, owner, input_hash, updated_at"
RUN_KEYS = (
    "thread_id",
    "status",
    "current_stage",
    "last_error",
    "target_role",
    "dossier",
    "owner",
    "input_hash",
    "updated_at",
)
PUB_COLUMNS = (
    "publish_key, thread_id, card_version, status, page_id, url, last_error, updated_at"
)
PUB_KEYS = (
    "publish_key",
    "thread_id",
    "card_version",
    "status",
    "page_id",
    "url",
    "last_error",
    "updated_at",
)


def _run_row(row) -> dict[str, Any]:
    data = dict(zip(RUN_KEYS, row))
    data["thread_id"] = str(data["thread_id"])
    return data


def _pub_row(row) -> dict[str, Any]:
    data = dict(zip(PUB_KEYS, row))
    data["thread_id"] = str(data["thread_id"])
    return data


# 심사 실행 기록 저장소(PostgreSQL): screening_runs·publications 테이블의 생성·저장·조회
class PostgresRunStore:
    def __init__(self, conn):
        self.conn = conn

    # 스키마 생성: 이미 있으면 변경 없음, 이전 버전 테이블에는 열 추가
    def init_schema(self) -> None:
        for statement in SCHEMA_SQL:
            self.conn.execute(statement)
        self.conn.commit()

    # 실행 기록 저장: thread_id 기준 upsert (dossier는 값이 있을 때만 갱신, 소유자·입력 해시는 유지)
    def save(
        self,
        thread_id: str,
        status: str,
        current_stage: str | None = None,
        last_error: str | None = None,
        target_role: str | None = None,
        dossier: dict[str, Any] | None = None,
    ) -> None:
        self.conn.execute(
            """
            insert into screening_runs
                (thread_id, status, current_stage, last_error, target_role, dossier)
            values (%s, %s, %s, %s, %s, %s)
            on conflict (thread_id) do update set
                status        = excluded.status,
                current_stage = excluded.current_stage,
                last_error    = excluded.last_error,
                target_role   = coalesce(excluded.target_role, screening_runs.target_role),
                dossier       = coalesce(excluded.dossier, screening_runs.dossier),
                updated_at    = now()
            """,
            (
                thread_id,
                status,
                current_stage,
                last_error,
                target_role,
                Jsonb(dossier) if dossier is not None else None,
            ),
        )
        self.conn.commit()

    # 실행 선점: 새 심사 ID면 소유자·입력 해시와 함께 등록(원자적), 이미 있으면 기존 기록 반환
    def claim(
        self,
        thread_id: str,
        owner: str,
        input_hash: str,
        target_role: str | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        row = self.conn.execute(
            f"""
            insert into screening_runs (thread_id, status, target_role, owner, input_hash)
            values (%s, 'pending', %s, %s, %s)
            on conflict (thread_id) do nothing
            returning {RUN_COLUMNS}
            """,
            (thread_id, target_role, owner, input_hash),
        ).fetchone()
        self.conn.commit()
        if row is not None:
            return True, _run_row(row)
        return False, self.load(thread_id)

    # 상태 전환: 현재 상태가 허용 목록에 있을 때만 새 상태로 바꿈(원자적), 바꿨으면 True
    def transition(
        self, thread_id: str, from_statuses: list[str], to_status: str
    ) -> bool:
        row = self.conn.execute(
            """
            update screening_runs set status = %s, last_error = null, updated_at = now()
            where thread_id = %s and status = any(%s)
            returning thread_id
            """,
            (to_status, thread_id, from_statuses),
        ).fetchone()
        self.conn.commit()
        return row is not None

    # 실행 기록 조회: 없으면 None
    # HR 검토 저장: JSONB 버전 비교 갱신과 승인 이후 변경 차단
    def save_review(
        self, thread_id: str, expected_version: int, review: dict[str, Any]
    ) -> bool:
        row = self.conn.execute(
            """
            update screening_runs
            set dossier = jsonb_set(dossier, '{human_review}', %s::jsonb), updated_at = now()
            where thread_id = %s and status = 'completed' and dossier is not null
              and coalesce(dossier #> '{human_review,version}', '0'::jsonb) = %s::jsonb
              and coalesce(dossier #>> '{human_review,status}', 'pending') <> 'approved'
            returning thread_id
            """,
            (Jsonb(review), thread_id, Jsonb(expected_version)),
        ).fetchone()
        self.conn.commit()
        return row is not None

    def load(self, thread_id: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            f"select {RUN_COLUMNS} from screening_runs where thread_id = %s",
            (thread_id,),
        ).fetchone()
        return _run_row(row) if row else None

    # 소유자별 실행 목록: 최근 변경 순
    def list_runs(self, owner: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            f"select {RUN_COLUMNS} from screening_runs where owner = %s order by updated_at desc",
            (owner,),
        ).fetchall()
        return [_run_row(r) for r in rows]

    # 실행 기록 삭제: 테스트 정리용
    def delete(self, thread_id: str) -> None:
        self.conn.execute(
            "delete from screening_runs where thread_id = %s", (thread_id,)
        )
        self.conn.execute("delete from publications where thread_id = %s", (thread_id,))
        self.conn.commit()

    # 발행 선점: 발행 식별자가 새것이면 대기 상태로 등록(원자적), 있으면 기존 기록 반환
    def claim_publication(
        self, key: str, thread_id: str, card_version: int
    ) -> tuple[bool, dict[str, Any]]:
        row = self.conn.execute(
            f"""
            insert into publications (publish_key, thread_id, card_version, status)
            values (%s, %s, %s, 'pending')
            on conflict (publish_key) do nothing
            returning {PUB_COLUMNS}
            """,
            (key, thread_id, card_version),
        ).fetchone()
        self.conn.commit()
        if row is not None:
            return True, _pub_row(row)
        return False, self.load_publication(key)

    # 발행 상태 저장
    def save_publication(
        self,
        key: str,
        status: str,
        page_id: str | None = None,
        url: str | None = None,
        last_error: str | None = None,
    ) -> None:
        self.conn.execute(
            """
            update publications set status = %s, page_id = coalesce(%s, page_id),
                url = coalesce(%s, url), last_error = %s, updated_at = now()
            where publish_key = %s
            """,
            (status, page_id, url, last_error, key),
        )
        self.conn.commit()

    # 발행 기록 조회
    def load_publication(self, key: str) -> dict[str, Any] | None:
        row = self.conn.execute(
            f"select {PUB_COLUMNS} from publications where publish_key = %s", (key,)
        ).fetchone()
        return _pub_row(row) if row else None
