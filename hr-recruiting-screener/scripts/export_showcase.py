"""Export an allowlist from the synthetic public_demo only. Run with PYTHONPATH=src."""

import json
from pathlib import Path

from fastapi.testclient import TestClient
from hr_screener.infrastructure.entrypoints.web import DEMO_CASES, build_public_demo_app


def export(client, thread):
    response = client.get(
        f"/v1/candidate/{thread}/dossier", headers={"X-API-Key": "demo-key"}
    )
    response.raise_for_status()
    d = response.json()["dossier"]
    a = d["applicant"]
    shared = d["human_review"]["status"] == "approved" and d["interview_eligible"]
    votes = []
    for group in ("tech_review", "hr_review"):
        review = d[group]
        initial = {v["participant"]: v["stance"] for v in review["initial_opinions"]}
        for v in review["opinions"]:
            who = v["participant"]
            votes.append([group, who, initial[who], v["stance"]])
    return {
        "name": a["name"],
        "years": a["years_of_exp"],
        "salary": a["expected_salary"] // 10000,
        "cap": d["salary_check"]["cap"] // 10000,
        "facts": [
            [
                f["statement"],
                (
                    f["evidence"][0]["page"]
                    if f["verified"]
                    and f.get("evidence")
                    and f["evidence"][0].get("quote")
                    else None
                ),
            ]
            for f in d["facts"]
        ],
        "votes": votes,
        "rounds": d["reconciliation"]["attempts"],
        "shared": shared,
        "questions": d["interview_questions"] if shared else [],
    }


if __name__ == "__main__":
    with TestClient(build_public_demo_app()) as client:
        cases = [export(client, thread) for _, thread, *_ in DEMO_CASES]
    assert [c["name"] for c in cases] == ["김가상", "이합의", "박필터"]
    assert [len(c["questions"]) for c in cases] == [3, 3, 0]
    assert all(len(c["votes"]) == 5 for c in cases)
    target = Path(__file__).resolve().parents[1] / "showcase" / "cases.js"
    target.write_text(
        "const cases = " + json.dumps(cases, ensure_ascii=False, indent=2) + ";\n",
        encoding="utf-8",
    )
