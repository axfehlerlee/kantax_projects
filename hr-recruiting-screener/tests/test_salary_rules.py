import pytest

from hr_screener.domain.salary import SalaryStatus, check_salary


@pytest.mark.parametrize(
    "expected_salary, salary_cap, expected_status",
    [
        (65_000_000, 60_000_000, SalaryStatus.OVER),  # 상한 초과
        (60_000_000, 60_000_000, SalaryStatus.MATCH),  # 경계값: 상한과 같으면 부합
        (None, 60_000_000, SalaryStatus.MISSING_INPUT),  # 희망 연봉 없음
        (65_000_000, None, SalaryStatus.LOOKUP_FAILED),  # 상한 조회 실패
        (None, None, SalaryStatus.MISSING_INPUT),  # 둘 다 없음: 희망 연봉 우선
    ],
    ids=[
        "over_cap",
        "equal_to_cap_is_match",
        "missing_expected_salary",
        "lookup_failed",
        "both_missing_prefers_missing_input",
    ],
)
def test_check_salary(expected_salary, salary_cap, expected_status):
    assert check_salary(expected_salary, salary_cap) == expected_status
