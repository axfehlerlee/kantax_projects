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
