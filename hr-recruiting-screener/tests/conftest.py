import os
import uuid

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from hr_screener.infrastructure.config import get_test_database_url
from hr_screener.infrastructure.entrypoints import web


@pytest.fixture(autouse=True)
def isolated_app_settings(monkeypatch, tmp_path):
    """실제 실행 설정과 합성 검사의 분리 및 검사별 환경 복원."""
    monkeypatch.setattr(os, "environ", os.environ.copy())
    test_controls = {"HR_SCREENER_TEST_DATABASE_URL", "HR_SCREENER_REQUIRE_OCR_TEST"}
    for name in list(os.environ):
        if name.startswith(("HR_SCREENER_", "LANGFUSE_", "GEMINI_")):
            if name not in test_controls:
                monkeypatch.delenv(name)
    monkeypatch.setattr(web, "PROJECT_ROOT", tmp_path)
    # 합성 회귀 검사는 명시적인 개발 모드. 배포 기본값(pilot)은 별도 검사.
    monkeypatch.setenv("HR_SCREENER_RUNTIME_MODE", "development")


@pytest.fixture
def test_database_url():
    """명시적인 테스트 DB 안의 검사별 독립 스키마 제공."""
    database_url = get_test_database_url()
    if not database_url:
        pytest.skip("HR_SCREENER_TEST_DATABASE_URL 미설정")
    try:
        settings = conninfo_to_dict(database_url)
    except psycopg.Error:
        pytest.fail("테스트 DB 접속 설정 형식 오류", pytrace=False)
    if not settings.get("dbname", "").endswith("_test"):
        pytest.fail("테스트 DB 이름의 _test 접미사 필요", pytrace=False)

    schema = f"hr_screener_test_{uuid.uuid4().hex}"
    try:
        connection = psycopg.connect(database_url, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.fail("명시된 테스트 DB 연결 실패", pytrace=False)
    with connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            yield make_conninfo(
                database_url,
                options=f"-csearch_path={schema}",
                connect_timeout=3,
            )
        finally:
            connection.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )
