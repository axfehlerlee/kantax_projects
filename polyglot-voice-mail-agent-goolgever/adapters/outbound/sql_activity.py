"""PostgreSQL 영구 이력 및 명시적 로컬 SQLite 검사 어댑터."""

from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime
import json
import os
from pathlib import Path
import sqlite3

from domain.activity import ActivityResult, ActivityUnavailable


SCHEMA = """CREATE TABLE IF NOT EXISTS voice_mail_activity (
    account TEXT NOT NULL, kind TEXT NOT NULL, intent TEXT NOT NULL,
    status TEXT NOT NULL, details TEXT NOT NULL, provider_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    PRIMARY KEY (account, kind, intent)
)"""


class SqlActivityRepository:
    @property
    def configured(self):
        return bool(self._dsn() or os.getenv("VOICE_MAIL_HISTORY_SQLITE_PATH", "").strip())

    @staticmethod
    def _dsn():
        return os.getenv("VOICE_MAIL_HISTORY_DATABASE_URL", "").strip() or os.getenv("DATABASE_URL", "").strip()

    @contextmanager
    def connection(self):
        if not self.configured:
            raise ActivityUnavailable("이력 저장소 연결이 필요해요.")
        conn = None
        try:
            dsn = self._dsn()
            if dsn:
                import psycopg
                conn = psycopg.connect(dsn, connect_timeout=5)
                marker = "%s"
            else:
                path = Path(os.environ["VOICE_MAIL_HISTORY_SQLITE_PATH"]).expanduser()
                path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(path, timeout=5)
                marker = "?"
            with conn:
                conn.execute(SCHEMA)
                yield conn, marker
        except ActivityUnavailable:
            raise
        except Exception:
            raise ActivityUnavailable("이력 저장소에 연결할 수 없어요. 잠시 후 다시 확인해 주세요.") from None
        finally:
            if conn is not None:
                conn.close()

    def reserve(self, entry):
        now = datetime.now(UTC).isoformat()
        key = (entry.account.casefold(), entry.kind, entry.intent)
        with self.connection() as (conn, p):
            fields = ",".join([p] * 8)
            claim = conn.execute(
                f"INSERT INTO voice_mail_activity (account,kind,intent,status,details,provider_id,created_at,updated_at) VALUES ({fields}) "
                "ON CONFLICT (account,kind,intent) DO UPDATE SET status='pending', details=excluded.details, updated_at=excluded.updated_at "
                "WHERE voice_mail_activity.status='failed' RETURNING status",
                (*key, "pending", json.dumps(asdict(entry), ensure_ascii=False), "", now, now),
            ).fetchone()
            row = conn.execute(f"SELECT status,provider_id FROM voice_mail_activity WHERE account={p} AND kind={p} AND intent={p}", key).fetchone()
            return ActivityResult(row[0], row[1], claimed=claim is not None)

    def finish(self, entry, status, provider_id=""):
        if status not in {"succeeded", "failed", "uncertain"}:
            raise ValueError("유효하지 않은 이력 상태")
        with self.connection() as (conn, p):
            conn.execute(f"UPDATE voice_mail_activity SET status={p},provider_id={p},updated_at={p} WHERE account={p} AND kind={p} AND intent={p} AND status<>'succeeded'",
                         (status, provider_id, datetime.now(UTC).isoformat(), entry.account.casefold(), entry.kind, entry.intent))

    def recent(self, account):
        with self.connection() as (conn, p):
            rows = []
            for kind in ("mail", "calendar"):
                rows.extend(conn.execute(f"SELECT kind,status,details,provider_id,created_at FROM voice_mail_activity WHERE account={p} AND kind={p} ORDER BY created_at DESC LIMIT 20", (account.casefold(), kind)).fetchall())
            counts = conn.execute(f"SELECT kind,COUNT(*) FROM voice_mail_activity WHERE account={p} AND status='succeeded' GROUP BY kind", (account.casefold(),)).fetchall()
        entries = []
        for kind, status, details, provider_id, created_at in rows:
            entry = json.loads(details)
            entry.update(kind=kind, status=status, provider_id=provider_id, created_at=created_at)
            entries.append(entry)
        return {"entries": entries, "counts": dict(counts)}

    def duplicates(self, entry):
        if not entry.fingerprint:
            return 0
        with self.connection() as (conn, p):
            rows = conn.execute(f"SELECT details FROM voice_mail_activity WHERE account={p} AND kind={p} AND intent<>{p} AND status IN ('succeeded','pending','uncertain')",
                                (entry.account.casefold(), entry.kind, entry.intent)).fetchall()
        return sum(json.loads(row[0]).get("fingerprint") == entry.fingerprint for row in rows)

    def legacy_duplicates(self, entry):
        with self.connection() as (conn, p):
            rows = conn.execute(f"SELECT details FROM voice_mail_activity WHERE account={p} AND kind='mail' AND intent<>{p} AND status IN ('succeeded','pending','uncertain')",
                                (entry.account.casefold(), entry.intent)).fetchall()
        entries = [json.loads(row[0]) for row in rows]
        return sum(not old.get("fingerprint") and old.get("recipient", "").casefold() == entry.recipient.casefold()
                   and old.get("title") == entry.title for old in entries)
