import json
import os
from pathlib import Path

from hr_screener.application.ports import DocumentSource
from hr_screener.infrastructure.files.drive_source import DriveDocumentSource
from hr_screener.infrastructure.files.local_source import LocalDocumentSource

DOCUMENT_SOURCE_ENV = "HR_SCREENER_DOCUMENT_SOURCE"
DRIVE_FOLDER_ID_ENV = "HR_SCREENER_DRIVE_FOLDER_ID"
DRIVE_CREDENTIALS_FILE_ENV = "HR_SCREENER_DRIVE_CREDENTIALS_FILE"


# 문서 수집기 선택: 환경 변수로 local(기본)·drive 중 선택, 설정 오류 시 변수 이름만 알림
def create_document_source(fixtures_dir: Path) -> DocumentSource:
    kind = (os.environ.get(DOCUMENT_SOURCE_ENV) or "local").strip().lower()
    if kind == "local":
        return LocalDocumentSource(fixtures_dir)
    if kind == "drive":
        return _create_drive_source()
    raise ValueError(f"{DOCUMENT_SOURCE_ENV}는 local 또는 drive만 허용")


# Drive 수집기 조립: 폴더 ID와 서비스 계정 키 파일 경로를 환경 변수에서 읽음 (키 내용은 출력하지 않음)
def _create_drive_source() -> DriveDocumentSource:
    folder_id = (os.environ.get(DRIVE_FOLDER_ID_ENV) or "").strip()
    key_path = (os.environ.get(DRIVE_CREDENTIALS_FILE_ENV) or "").strip()
    missing = [
        name
        for name, value in (
            (DRIVE_FOLDER_ID_ENV, folder_id),
            (DRIVE_CREDENTIALS_FILE_ENV, key_path),
        )
        if not value
    ]
    if missing:
        raise ValueError(f"Drive 사용 설정 누락: {', '.join(missing)}")
    path = Path(key_path).expanduser()
    try:
        credentials = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(
            f"{DRIVE_CREDENTIALS_FILE_ENV}의 파일을 읽을 수 없음"
        ) from exc
    return DriveDocumentSource(folder_id, credentials)
