from enum import Enum
from typing import Any


# 처우 판정 상태: 부합·초과·입력 부족·조회 실패
class SalaryStatus(str, Enum):
    MATCH = "부합"
    OVER = "초과"
    MISSING_INPUT = "입력 부족"  # 지원자 희망 연봉이 없음
    LOOKUP_FAILED = "처우 확인 필요 — 사내 연봉 범위 재조회"  # 상한 조회 실패


# 처우 비교 함수: 희망 연봉과 상한의 비교 결과 판정
def check_salary(expected_salary: int | None, salary_cap: int | None) -> SalaryStatus:
    # 1) 비교의 한쪽인 희망 연봉이 없으면 어떤 판정도 불가
    if expected_salary is None:
        return SalaryStatus.MISSING_INPUT

    # 2) 상한을 못 가져왔으면 부합·초과를 판정하지 않고 재조회 요청
    if salary_cap is None:
        return SalaryStatus.LOOKUP_FAILED

    # 3) 둘 다 있을 때만 비교
    if expected_salary <= salary_cap:
        return SalaryStatus.MATCH
    return SalaryStatus.OVER


# 처우 밴드 상한 조회: 직무·연차에 해당하는 연봉 상한 반환 (조회 실패 시 None)
def lookup_salary_cap(
    role: str,
    years_of_exp: float | None,
    bands: dict[str, Any],
) -> int | None:
    # 연차를 모르면 밴드를 고를 수 없으므로 조회 실패(None)로 취급
    if years_of_exp is None:
        return None
    # 구간 규칙: min_years 이상, max_years 미만 (구간이 겹치지 않는 기준 전제)
    for band in bands["bands"]:
        if band["role"] != role:
            continue
        if band["min_years"] <= years_of_exp < band["max_years"]:
            return band["max_salary"]

    return None
