import copy
import threading
from datetime import datetime, timezone
from typing import Any


# 심사 실행 기록 저장소(메모리): DB 없이 같은 인터페이스를 쓰는 테스트·로컬 확인용
class MemoryRunStore:
    def __init__(self) -> None:
        self.rows: dict[str, dict[str, Any]] = {}
        self.pubs: dict[str, dict[str, Any]] = {}
        self.history: list[tuple[str, str, str | None]] = (
            []
        )  # (thread_id, status, stage)
        self._lock = threading.Lock()

    def init_schema(self) -> None:
        return None

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def save(
        self,
        thread_id: str,
        status: str,
        current_stage: str | None = None,
        last_error: str | None = None,
        target_role: str | None = None,
        dossier: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            prev = self.rows.get(thread_id, {})
            self.rows[thread_id] = {
                "thread_id": thread_id,
                "status": status,
                "current_stage": current_stage,
                "last_error": last_error,
                "target_role": target_role or prev.get("target_role"),
                "dossier": (
                    copy.deepcopy(dossier)
                    if dossier is not None
                    else prev.get("dossier")
                ),
                "owner": prev.get("owner"),
                "input_hash": prev.get("input_hash"),
                "updated_at": self._now(),
            }
            self.history.append((thread_id, status, current_stage))

    def claim(
        self,
        thread_id: str,
        owner: str,
        input_hash: str,
        target_role: str | None = None,
    ) -> tuple[bool, dict[str, Any]]:
        with self._lock:
            if thread_id in self.rows:
                return False, copy.deepcopy(self.rows[thread_id])
            self.rows[thread_id] = {
                "thread_id": thread_id,
                "status": "pending",
                "current_stage": None,
                "last_error": None,
                "target_role": target_role,
                "dossier": None,
                "owner": owner,
                "input_hash": input_hash,
                "updated_at": self._now(),
            }
            return True, copy.deepcopy(self.rows[thread_id])

    def transition(
        self, thread_id: str, from_statuses: list[str], to_status: str
    ) -> bool:
        with self._lock:
            row = self.rows.get(thread_id)
            if row is None or row["status"] not in from_statuses:
                return False
            row.update(status=to_status, last_error=None, updated_at=self._now())
            return True

    # HR 검토 저장: 버전 비교와 승인 이후 변경 차단의 원자적 처리
    def save_review(
        self, thread_id: str, expected_version: int, review: dict[str, Any]
    ) -> bool:
        with self._lock:
            row = self.rows.get(thread_id)
            if not row or row["status"] != "completed" or not row["dossier"]:
                return False
            current = row["dossier"].get("human_review") or {}
            if (
                current.get("version", 0) != expected_version
                or current.get("status") == "approved"
            ):
                return False
            row["dossier"]["human_review"] = copy.deepcopy(review)
            row["updated_at"] = self._now()
            return True

    def load(self, thread_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.rows.get(thread_id)
            return copy.deepcopy(row) if row else None

    def list_runs(self, owner: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = [copy.deepcopy(r) for r in self.rows.values() if r["owner"] == owner]
        return sorted(rows, key=lambda r: r["updated_at"], reverse=True)

    def delete(self, thread_id: str) -> None:
        with self._lock:
            self.rows.pop(thread_id, None)
            for key in [k for k, v in self.pubs.items() if v["thread_id"] == thread_id]:
                self.pubs.pop(key)

    def claim_publication(
        self, key: str, thread_id: str, card_version: int
    ) -> tuple[bool, dict[str, Any]]:
        with self._lock:
            if key in self.pubs:
                return False, copy.deepcopy(self.pubs[key])
            self.pubs[key] = {
                "publish_key": key,
                "thread_id": thread_id,
                "card_version": card_version,
                "status": "pending",
                "page_id": None,
                "url": None,
                "last_error": None,
                "updated_at": self._now(),
            }
            return True, copy.deepcopy(self.pubs[key])

    def save_publication(
        self,
        key: str,
        status: str,
        page_id: str | None = None,
        url: str | None = None,
        last_error: str | None = None,
    ) -> None:
        with self._lock:
            row = self.pubs[key]
            row.update(
                status=status,
                page_id=page_id or row["page_id"],
                url=url or row["url"],
                last_error=last_error,
                updated_at=self._now(),
            )

    def load_publication(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self.pubs.get(key)
            return copy.deepcopy(row) if row else None
