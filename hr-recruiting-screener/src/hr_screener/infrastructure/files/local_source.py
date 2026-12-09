from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from hr_screener.domain.errors import DocumentFetchError


# 로컬 폴더 문서 수집기: 지정한 폴더 안의 파일만 읽음 (Drive MCP 연결 전 대체 구현)
class LocalDocumentSource:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def fetch(self, file_ref: str) -> dict[str, Any]:
        path = (self.root / file_ref).resolve()
        # 경로 이탈 차단: 폴더 밖 경로(.., 절대 경로)는 거부
        if self.root not in path.parents:
            raise DocumentFetchError("허용되지 않은 문서 경로")
        if not path.is_file():
            raise DocumentFetchError("문서를 찾을 수 없음")
        stat = path.stat()
        return {
            "file_id": file_ref,
            "name": path.name,
            "modified": datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(),
            "content": path.read_bytes(),
        }
