from tests.test_api import approve
import time
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hr_screener.infrastructure.entrypoints import web
from hr_screener.adapters.http.uploads import MAX_UPLOAD_BYTES, UPLOAD_BODY_LIMIT

FIXTURES = Path(__file__).parent.parent / "fixtures"
HR = {"X-API-Key": "synthetic-hr"}
VIEWER = {"X-API-Key": "synthetic-viewer"}
OTHER = {"X-API-Key": "synthetic-other"}


@pytest.fixture(params=[False, True], ids=["sync", "async"])
def client(request):
    settings = {
        "api_keys": {"team": "synthetic-hr", "other": "synthetic-other"},
        "interviewer_keys": {"team": "synthetic-viewer"},
    }
    app = (
        web.build_async_web_app(database_url="", **settings)
        if request.param
        else web.build_web_app(seed_demo=False, **settings)
    )
    with TestClient(app) as connected:
        yield connected


def upload(
    client,
    *,
    path="/v1/candidate/upload",
    headers=HR,
    data=None,
    filename="resume.pdf",
    content=None,
    mime="application/pdf",
):
    values = {
        "applicant_name": "합성 지원자",
        "target_role": "backend",
        "years_of_exp": "3",
        "expected_salary": "55000000",
    }
    values.update(data or {})
    pdf = (FIXTURES / "resume_backend.pdf").read_bytes() if content is None else content
    return client.post(
        path,
        headers=headers,
        data=values,
        files={"resume": (filename, pdf, mime)},
        follow_redirects=False,
    )


def completed(client, thread_id):
    for _ in range(200):
        response = client.get(f"/v1/candidate/{thread_id}/dossier", headers=HR)
        assert response.status_code in (200, 202)
        row = response.json()
        if row["status"] == "completed":
            return row["dossier"]
        assert row["status"] != "failed"
        time.sleep(0.01)
    raise AssertionError("Screening did not complete")


def test_direct_upload_generates_facts_and_preserves_owner_boundary(client):
    response = upload(client, filename="../../synthetic.pdf")
    assert response.status_code == 202
    thread_id = response.json()["thread_id"]
    card = completed(client, thread_id)
    assert card["facts"] and all(fact["verified"] for fact in card["facts"])
    assert card["document"]["name"] == "synthetic.pdf"
    assert card["document"]["file_id"].startswith("upload-")
    assert len(card["interview_questions"]) == 3
    assert client.get(response.json()["dossier_url"], headers=VIEWER).status_code == 404
    approve(client, thread_id, HR)
    assert client.get(response.json()["dossier_url"], headers=VIEWER).status_code == 200
    assert client.get(response.json()["dossier_url"], headers=OTHER).status_code == 404
    assert "합성 지원자" in client.get("/", headers=VIEWER).text
    assert "합성 지원자" not in client.get("/", headers=OTHER).text


def test_upload_retry_with_same_id_returns_cached_result_and_rejects_new_input(client):
    thread_id = str(uuid.uuid4())
    assert upload(client, data={"thread_id": thread_id}).status_code == 202
    completed(client, thread_id)
    again = upload(client, data={"thread_id": thread_id})
    assert again.status_code == 200 and again.json()["status"] == "completed"
    assert (
        upload(
            client, data={"thread_id": thread_id, "expected_salary": "65000000"}
        ).status_code
        == 409
    )


def test_browser_upload_redirects_to_result_and_reports_form_errors(client):
    page = client.get("/ops", headers=HR)
    assert 'enctype="multipart/form-data"' in page.text
    assert 'action="/ops/upload"' in page.text
    accepted = upload(client, path="/ops/upload")
    assert accepted.status_code == 303
    thread_id = accepted.headers["location"].rsplit("/", 1)[-1]
    completed(client, thread_id)
    assert client.get(accepted.headers["location"], headers=HR).status_code == 200
    rejected = upload(client, path="/ops/upload", content=b"not pdf")
    assert rejected.status_code == 422 and "PDF 파일을 확인" in rejected.text


@pytest.mark.parametrize(
    "data",
    [
        {"applicant_name": "   "},
        {"target_role": "unknown"},
        {"years_of_exp": "-1"},
        {"years_of_exp": "nan"},
        {"years_of_exp": "inf"},
        {"expected_salary": "-1"},
        {"expected_salary": "1.5"},
        {"thread_id": "not-uuid"},
    ],
)
def test_invalid_fields_are_rejected_before_evaluation(client, data):
    assert upload(client, data=data).status_code == 422


@pytest.mark.parametrize(
    "content, mime",
    [
        (b"garbage", "application/pdf"),
        (b"%PDF-1.4 invalid", "application/pdf"),
        (b"%PDF-1.4", "text/html"),
    ],
)
def test_invalid_pdf_is_not_screened(client, content, mime):
    assert upload(client, content=content, mime=mime).status_code == 422


def test_textless_pdf_fails_with_actionable_message_and_stays_hidden(client):
    thread_id = str(uuid.uuid4())
    response = upload(
        client,
        data={"thread_id": thread_id},
        content=(FIXTURES / "resume_image_only.pdf").read_bytes(),
    )
    assert response.status_code == 422 and "OCR" in response.text
    assert (
        client.get(f"/v1/candidate/{thread_id}/dossier", headers=VIEWER).status_code
        == 404
    )


def test_upload_file_size_is_bounded(client):
    content = b"%PDF-" + b"x" * MAX_UPLOAD_BYTES
    assert upload(client, content=content).status_code == 413


def test_chunked_request_without_content_length_is_bounded(client):
    def chunks():
        yield b'--synthetic\r\nContent-Disposition: form-data; name="resume"; filename="resume.pdf"\r\nContent-Type: application/pdf\r\n\r\n'
        for _ in range(22):
            yield b"x" * (1024 * 1024)
        yield b"\r\n--synthetic--\r\n"

    response = client.post(
        "/v1/candidate/upload",
        headers={**HR, "Content-Type": "multipart/form-data; boundary=synthetic"},
        content=chunks(),
    )
    assert "content-length" not in response.request.headers
    assert response.status_code == 413


@pytest.mark.parametrize("headers, expected", [({}, 401), (VIEWER, 403)])
def test_only_hr_can_submit_new_pdf(client, headers, expected):
    assert upload(client, headers=headers).status_code == expected


def test_interviewer_cannot_open_ops_start_screening_or_publish(client):
    assert client.get("/ops", headers=VIEWER).status_code == 403
    body = {
        "thread_id": str(uuid.uuid4()),
        "application_file": "candidate_backend.json",
        "resume_file": "resume_backend.pdf",
    }
    assert (
        client.post("/v1/candidate/screen", json=body, headers=VIEWER).status_code
        == 403
    )
    assert client.post("/ops/screen", data=body, headers=VIEWER).status_code == 403
    assert (
        client.post(
            f"/v1/candidate/{body['thread_id']}/publish", headers=VIEWER
        ).status_code
        == 403
    )
    assert (
        client.get(f"/ops/view/{body['thread_id']}", headers=VIEWER).status_code == 403
    )


def test_interviewer_cannot_read_rejected_candidate_via_api_or_html(client):
    thread_id = str(uuid.uuid4())
    body = {
        "thread_id": thread_id,
        "application_file": "candidate_reject.json",
        "resume_file": "resume_reject.pdf",
    }
    assert client.post("/v1/candidate/screen", headers=HR, json=body).status_code == 200
    assert (
        client.get(f"/v1/candidate/{thread_id}/dossier", headers=HR).status_code == 200
    )
    assert (
        client.get(f"/v1/candidate/{thread_id}/dossier", headers=VIEWER).status_code
        == 404
    )
    assert client.get(f"/view/{thread_id}", headers=VIEWER).status_code == 404
    assert "박필터" not in client.get("/", headers=VIEWER).text


def test_viewer_cookie_login_preserves_read_only_role(client):
    response = client.post(
        "/login", data={"api_key": "synthetic-viewer"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert client.get("/").status_code == 200
    assert client.get("/ops").status_code == 403
    assert 'href="/ops"' not in client.get("/").text


@pytest.mark.parametrize(
    "header", [{"Origin": "https://other.example"}, {"Sec-Fetch-Site": "cross-site"}]
)
def test_upload_and_login_reject_cross_origin_forms(client, header):
    assert upload(client, headers={**HR, **header}).status_code == 403
    assert (
        client.post(
            "/login", data={"api_key": "synthetic-hr"}, headers=header
        ).status_code
        == 403
    )


def test_hr_and_interviewer_must_use_distinct_keys():
    with pytest.raises(ValueError):
        web.build_web_app(
            seed_demo=False,
            api_keys={"team": "same-synthetic"},
            interviewer_keys={"team": "same-synthetic"},
        )


def test_uploaded_screening_survives_app_restart_with_postgres(test_database_url):
    from tests.test_notion import FakeNotion

    notion = FakeNotion()
    settings = {
        "database_url": test_database_url,
        "api_keys": {"team": "synthetic-hr"},
        "interviewer_keys": {"team": "synthetic-viewer"},
        "notion_client": notion,
    }
    thread_id = str(uuid.uuid4())
    with TestClient(web.build_async_web_app(**settings)) as first:
        assert upload(first, data={"thread_id": thread_id}).status_code == 202
        card = completed(first, thread_id)
        assert card["notion_url"] is None
        assert (
            first.get(f"/v1/candidate/{thread_id}/dossier", headers=VIEWER).status_code
            == 404
        )
        approve(first, thread_id, HR)
        card = first.get(f"/v1/candidate/{thread_id}/dossier", headers=HR).json()[
            "dossier"
        ]
        assert card["notion_url"]
    with TestClient(web.build_async_web_app(**settings)) as restarted:
        response = restarted.get(f"/v1/candidate/{thread_id}/dossier", headers=VIEWER)
        assert response.status_code == 200
        assert response.json()["dossier"] == card
        retry = upload(restarted, data={"thread_id": thread_id})
        assert retry.status_code == 200
        assert notion.create_calls == 1


@pytest.mark.parametrize("use_async", [False, True])
@pytest.mark.parametrize("entry", ["upload", "json", "form"])
def test_slow_pdf_preparation_does_not_block_other_requests(
    monkeypatch, use_async, entry
):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from hr_screener.infrastructure.files.pdf_reader import extract_pages

    started, release = Event(), Event()

    def slow_pdf(content):
        started.set()
        assert release.wait(timeout=5)
        return extract_pages(content)

    monkeypatch.setattr(web, "create_pdf_extractor", lambda: slow_pdf)
    settings = {"api_keys": {"team": "synthetic-hr"}}
    app = (
        web.build_async_web_app(database_url="", **settings)
        if use_async
        else web.build_web_app(seed_demo=False, **settings)
    )
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as workers:
        if entry == "upload":
            pending = workers.submit(upload, client)
        else:
            values = {
                "thread_id": str(uuid.uuid4()),
                "application_file": "candidate_backend.json",
                "resume_file": "resume_backend.pdf",
            }
            pending = (
                workers.submit(
                    client.post, "/v1/candidate/screen", json=values, headers=HR
                )
                if entry == "json"
                else workers.submit(
                    client.post,
                    "/ops/screen",
                    data=values,
                    headers=HR,
                    follow_redirects=False,
                )
            )
        try:
            assert started.wait(timeout=3)
            other_request = workers.submit(client.get, "/", headers=HR)
            assert other_request.result(timeout=1).status_code == 200
        finally:
            release.set()
        result = pending.result(timeout=5)
        assert result.status_code in (200, 202, 303)
        if result.status_code == 202:
            completed(client, result.json()["thread_id"])
        elif result.status_code == 303:
            completed(client, result.headers["location"].rsplit("/", 1)[-1])
