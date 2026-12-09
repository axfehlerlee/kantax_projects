from pathlib import Path

import pytest

from hr_screener.domain.salary import SalaryStatus, check_salary, lookup_salary_cap
from hr_screener.infrastructure.config import load_json

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def bands():
    return load_json(FIXTURES / "salary_bands.json")


@pytest.fixture
def candidate():
    return load_json(FIXTURES / "candidate_backend.json")


def test_lookup_returns_cap_from_fixture(bands, candidate):
    cap = lookup_salary_cap(candidate["target_role"], candidate["years_of_exp"], bands)
    mid_band = next(b for b in bands["bands"] if b["level"] == "mid")
    assert cap == mid_band["max_salary"]


def test_unknown_role_returns_none(bands):
    assert lookup_salary_cap("data_engineer", 3.0, bands) is None


def test_missing_years_returns_none(bands):
    assert lookup_salary_cap("backend", None, bands) is None


@pytest.mark.parametrize(
    "years, expected_level",
    [
        (0, "junior"),
        (1.9, "junior"),
        (2.0, "mid"),  # 경계: 2.0은 mid
        (4.9, "mid"),
        (5.0, "senior"),  # 경계: 5.0은 senior
    ],
)
def test_year_boundaries(bands, years, expected_level):
    expected_cap = next(b for b in bands["bands"] if b["level"] == expected_level)[
        "max_salary"
    ]
    assert lookup_salary_cap("backend", years, bands) == expected_cap


def test_over_cap_case(bands, candidate):
    cap = lookup_salary_cap(candidate["target_role"], candidate["years_of_exp"], bands)
    assert check_salary(candidate["expected_salary"], cap) == SalaryStatus.OVER


def test_lookup_failure_case(bands, candidate):
    cap = lookup_salary_cap("data_engineer", candidate["years_of_exp"], bands)
    assert check_salary(candidate["expected_salary"], cap) == SalaryStatus.LOOKUP_FAILED
