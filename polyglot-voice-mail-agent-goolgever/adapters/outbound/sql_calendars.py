"""계정별 음성 일정 전용 캘린더의 영구 연결값 보관."""

from datetime import UTC, datetime


SCHEMA = """CREATE TABLE IF NOT EXISTS voice_mail_calendars (
    account TEXT PRIMARY KEY, status TEXT NOT NULL,
    calendar_id TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL
)"""


class SqlCalendarBindings:
    def __init__(self, storage):
        self.storage = storage

    def claim(self, account):
        if not isinstance(account, str) or not account:
            raise ValueError("캘린더를 연결할 Google 계정을 확인해 주세요.")
        with self.storage.connection() as (conn, p):
            conn.execute(SCHEMA)
            values = ",".join([p] * 4)
            claim = conn.execute(
                f"INSERT INTO voice_mail_calendars (account,status,calendar_id,updated_at) VALUES ({values}) "
                "ON CONFLICT (account) DO UPDATE SET status='pending',updated_at=excluded.updated_at "
                "WHERE voice_mail_calendars.status='failed' RETURNING status",
                (account, "pending", "", datetime.now(UTC).isoformat()),
            ).fetchone()
            row = conn.execute(f"SELECT status,calendar_id FROM voice_mail_calendars WHERE account={p}", (account,)).fetchone()
            return row[0], row[1], claim is not None

    def finish(self, account, status, calendar_id=""):
        if status not in {"ready", "failed", "uncertain"} or (status == "ready" and not calendar_id):
            raise ValueError("캘린더 연결 결과를 확인해 주세요.")
        with self.storage.connection() as (conn, p):
            conn.execute(SCHEMA)
            conn.execute(f"UPDATE voice_mail_calendars SET status={p},calendar_id={p},updated_at={p} WHERE account={p} AND status<>'ready'",
                         (status, calendar_id, datetime.now(UTC).isoformat(), account))
