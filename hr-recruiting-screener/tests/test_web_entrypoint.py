import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hr_screener.infrastructure.entrypoints.web import (
    DEFAULT_DEMO_KEYS,
    DEMO_CASES,
    build_web_app,
)

DEMO_HDR = {"X-API-Key": DEFAULT_DEMO_KEYS["kant-hr"]}


def test_build_web_app_seeds_three_scenarios_and_filters_finalists():
    client = TestClient(build_web_app())
    s1_id = DEMO_CASES[0][1]
    s2_id = DEMO_CASES[1][1]
    s3_id = DEMO_CASES[2][1]

    # 전체 목록: 3명 모두 노출
    all_page = client.get("/ops?scope=all", headers=DEMO_HDR)
    assert all_page.status_code == 200
    for name in ("김가상", "이합의", "박필터"):
        assert name in all_page.text

    # 최종 대면 면접 대상: 김가상(조건부합격)·이합의(합격)만 노출, 박필터(불합격) 제외
    finalists = client.get("/", headers=DEMO_HDR).text
    assert "김가상" in finalists and "이합의" in finalists
    assert "박필터" not in finalists

    # 서류 탈락 탭: 박필터만 노출
    rejected = client.get("/ops?scope=rejected", headers=DEMO_HDR).text
    assert "박필터" in rejected
    assert "김가상" not in rejected and "이합의" not in rejected

    # S1 김가상 브리핑: 조정안 수용으로 합의 도달, 조건부합격 + 처우 초과 특이사항 + 점수 표시
    s1 = client.get(f"/view/{s1_id}", headers=DEMO_HDR).text
    assert "조건 확인 후 면접 진행" in s1
    assert "희망 연봉이 사내 밴드 상한 초과" in s1
    assert "동시 충돌 재시도 전략" in s1

    # S2 이합의 브리핑: 즉시 합격, 특이사항 없음
    s2 = client.get(f"/view/{s2_id}", headers=DEMO_HDR).text
    assert "서류 심사 의견: 면접 진행 권고" in s2
    assert "기록된 특이사항이 없습니다" in s2

    # S3 박필터 브리핑: 실무 과반 반대로 불합격 + 근거 미확인·단기 이직 특이사항
    assert client.get(f"/view/{s3_id}", headers=DEMO_HDR).status_code == 403
    s3 = client.get(f"/ops/view/{s3_id}", headers=DEMO_HDR).text
    assert "서류 심사 의견: 대면 면접 대상 아님" in s3
    assert "대면 면접 대상 아님" in s3
    assert "원문 근거 미확인" in s3
    assert "단기 이직" in s3


def _ops_client():
    client = TestClient(build_web_app(seed_demo=False))
    client.post("/login", data={"api_key": "demo-key"})
    return client


def _wait_for_result(client, location):
    for _ in range(100):
        page = client.get(location).text
        if "심사 진행 중" not in page:
            return page
        time.sleep(0.05)
    raise AssertionError("심사가 끝나지 않음")


def test_ops_form_starts_a_screening_and_shows_the_result():
    client = _ops_client()
    ops = client.get("/ops").text
    assert 'action="/ops/screen"' in ops
    assert "candidate_backend.json" in ops and "resume_backend.pdf" in ops

    response = client.post(
        "/ops/screen",
        data={
            "application_file": "candidate_backend.json",
            "resume_file": "resume_backend.pdf",
        },
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith("/ops/view/")
    assert "맞춤 질문 3개" in _wait_for_result(client, response.headers["location"])


@pytest.mark.parametrize(
    "application, resume, status",
    [
        ("없는파일.json", "resume_backend.pdf", 404),
        ("candidate_backend.json", "../pyproject.toml", 404),
        ("   ", "resume_backend.pdf", 404),
    ],
)
def test_ops_form_reports_bad_input_on_the_same_page(application, resume, status):
    client = _ops_client()
    response = client.post(
        "/ops/screen",
        data={"application_file": application, "resume_file": resume},
    )
    assert response.status_code == status
    assert "문서를 찾을 수 없음" in response.text and "새 심사 요청" in response.text


def test_ops_form_requires_login():
    client = TestClient(build_web_app(seed_demo=False))
    data = {"application_file": "candidate_backend.json", "resume_file": "x.pdf"}
    assert client.post("/ops/screen", data=data).status_code == 401
    assert 'action="/ops/screen"' not in client.get("/ops").text


def test_ops_form_works_on_the_async_app():
    from langgraph.checkpoint.memory import InMemorySaver

    from hr_screener.adapters.http.api import create_app
    from hr_screener.adapters.memory.run_store import MemoryRunStore
    from hr_screener.infrastructure.config import load_json
    from hr_screener.infrastructure.files.local_source import LocalDocumentSource
    from hr_screener.infrastructure.files.ocr import create_pdf_extractor
    from hr_screener.infrastructure.graph.workflow import build_graph

    fixtures = Path(__file__).parent.parent / "fixtures"
    bands = load_json(fixtures / "salary_bands.json")
    saver = InMemorySaver()
    app = create_app(
        store=MemoryRunStore(),
        graph_factory=lambda candidate: build_graph(
            candidate, bands, checkpointer=saver
        ),
        document_source=LocalDocumentSource(fixtures),
        pdf_extractor=create_pdf_extractor(),
        api_keys={"o": "demo-key"},
        application_loader=lambda name: load_json(fixtures / name),
        use_async=True,
    )
    with TestClient(app) as client:
        client.post("/login", data={"api_key": "demo-key"})
        response = client.post(
            "/ops/screen",
            data={
                "application_file": "candidate_backend.json",
                "resume_file": "resume_backend.pdf",
            },
            follow_redirects=False,
        )
        assert response.status_code == 303
        page = _wait_for_result(client, response.headers["location"])
    assert "맞춤 질문 3개" in page
