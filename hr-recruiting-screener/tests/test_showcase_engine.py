import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "screen", Path(__file__).resolve().parents[1] / "showcase/api/screen.py"
)
screen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen)


@pytest.mark.parametrize("sample", range(7))
def test_seven_examples(sample):
    result = screen.screen({"sample": sample})
    assert len(set(result["questions"])) == 3
    assert len(result["notes"]) == 5
    assert result["source"] == "gemini-3.8-flash"
    assert result["stages"].count("document_screening") == 1
    assert result["stages"][-1] == "compose_card"


@pytest.mark.parametrize(
    "role,years,cap",
    [(0, 0, 4800), (0, 2, 6000), (0, 5, 8500), (1, 6, 5000), (2, 1, None)],
)
def test_public(role, years, cap):
    data = dict(role=role, years=years, salary=cap, skills=[0, 1])
    result = screen.screen(data)
    assert result["cap"] == cap
    assert result["source"] == "rules"
    assert len(set(result["questions"])) == 3
    assert result["rounds"] == 0
    if cap:
        over = screen.screen(dict(data, salary=cap + 1))
        assert over["rounds"] == 1
        assert "연봉" in over["questions"][-1]


@pytest.mark.parametrize(
    "bad",
    [
        {"sample": -1},
        {"sample": True},
        {"sample": 0, "name": "example"},
        {"pdf": "data"},
        {"role": 1, "years": 2, "salary": None, "skills": [1, 1]},
        {"role": 1, "years": 2, "salary": None, "skills": ["text"]},
    ],
)
def test_unexpected_fields(bad):
    with pytest.raises(ValueError):
        screen.screen(bad)
