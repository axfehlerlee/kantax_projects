import json
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient

from hr_screener.application.publishing import build_notion_payload, publish_card
from hr_screener.adapters.memory.run_store import MemoryRunStore
from hr_screener.infrastructure.clients.notion_client import (
    API_VERSION,
    PROPERTY_TYPES,
    HttpNotionClient,
    create_notion_client,
)
from hr_screener.infrastructure.entrypoints import web
from tests.test_notion import completed

DATABASE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
SOURCE = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
PAGE = {
    "id": "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    "url": "https://notion.example/synthetic",
}


class NotionHTTP:
    def __init__(self):
        self.requests = []
        self.pages = []
        self.created = []
        self.fail_query = False
        self.lose_response = False
        self.schema = {
            name: {"type": kind, kind: {}} for name, kind in PROPERTY_TYPES.items()
        }
        self.schema["제목"] = {"type": "title", "title": {}}
        self.schema["서류 심사 의견"]["select"] = {
            "options": [
                {"name": name} for name in ("면접 진행 권고", "조건 확인 후 면접 진행")
            ]
        }

    def request(self, request):
        self.requests.append(request)
        assert request.headers["Notion-Version"] == API_VERSION
        if request.method == "GET" and request.url.path == f"/v1/databases/{DATABASE}":
            return httpx.Response(200, json={"data_sources": [{"id": SOURCE}]})
        if request.method == "GET" and request.url.path == f"/v1/data_sources/{SOURCE}":
            return httpx.Response(200, json={"properties": self.schema})
        if request.url.path == f"/v1/data_sources/{SOURCE}/query":
            if self.fail_query:
                return httpx.Response(503, json={"message": "synthetic-token"})
            return httpx.Response(200, json={"results": self.pages, "has_more": False})
        if request.url.path == "/v1/pages":
            self.created.append(json.loads(request.content))
            self.pages = [PAGE]
            if self.lose_response:
                raise httpx.ReadTimeout("synthetic-token", request=request)
            return httpx.Response(200, json=PAGE)
        raise AssertionError("Unexpected API request")


@pytest.fixture
def remote():
    server = NotionHTTP()
    with httpx.Client(transport=httpx.MockTransport(server.request)) as client:
        adapter = HttpNotionClient(
            "synthetic-token", database_id=DATABASE, client=client
        )
        yield server, adapter


def test_client_preserves_all_payload_sections_and_property_types(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    result = adapter.create_page(payload)
    assert result == {"page_id": PAGE["id"], "url": PAGE["url"]}
    body = server.created[0]
    assert body["parent"] == {"type": "data_source_id", "data_source_id": SOURCE}
    assert (
        body["properties"]["제목"]["title"][0]["text"]["content"]
        == card["applicant"]["name"]
    )
    assert body["properties"]["카드 버전"] == {"number": 1}
    assert body["properties"]["면접 대상"] == {"checkbox": True}
    for source, block in zip(payload["children"], body["children"]):
        text = "".join(
            item["text"]["content"] for item in block[source["type"]]["rich_text"]
        )
        assert text == source["text"]
    query = next(
        json.loads(request.content)
        for request in server.requests
        if request.url.path.endswith("/query")
    )
    assert query["filter"]["and"] == [
        {"property": "심사 ID", "rich_text": {"equals": thread_id}},
        {"property": "카드 버전", "number": {"equals": 1}},
    ]


def test_lost_response_is_reconciled_without_second_page(remote, completed):
    server, adapter = remote
    server.lose_response = True
    store, thread_id, card = completed
    assert publish_card(card, thread_id, adapter, store)["status"] == "published"
    assert len(server.created) == 1
    assert publish_card(card, thread_id, adapter, store)["status"] == "published"
    assert len(server.created) == 1


def test_existing_page_survives_local_publication_store_reset(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    server.pages = [PAGE]
    result = publish_card(card, thread_id, adapter, MemoryRunStore())
    assert result["status"] == "published" and server.created == []


def test_concurrent_adapter_creates_same_key_once(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(lambda _: adapter.create_page(payload), range(3)))
    assert len(server.created) == 1
    assert all(result["page_id"] == PAGE["id"] for result in results)


@pytest.mark.parametrize(
    "failure", ["query", "duplicate", "schema", "options", "blocks"]
)
def test_uncertain_target_or_invalid_payload_never_creates_page(
    remote, completed, failure
):
    server, adapter = remote
    store, thread_id, card = completed
    if failure == "query":
        server.fail_query = True
    elif failure == "duplicate":
        server.pages = [PAGE, PAGE]
    elif failure == "schema":
        server.schema["카드 버전"]["type"] = "rich_text"
    elif failure == "options":
        server.schema["서류 심사 의견"]["select"]["options"] = []
    if failure == "blocks":
        payload = build_notion_payload(card, thread_id)
        payload["children"] *= 101
        with pytest.raises(ValueError):
            adapter.create_page(payload)
    else:
        result = publish_card(card, thread_id, adapter, store)
        assert result["status"] == "needs_check"
        assert "synthetic-token" not in json.dumps(result)
    assert server.created == []
    assert not any(request.method == "PATCH" for request in server.requests)


def test_long_rich_text_is_split_without_omission(remote, completed):
    server, adapter = remote
    _, thread_id, card = completed
    payload = build_notion_payload(card, thread_id)
    text = "경험😀" * 900
    payload["children"] = [{"type": "paragraph", "text": text}]
    adapter.create_page(payload)
    items = server.created[0]["children"][0]["paragraph"]["rich_text"]
    assert "".join(item["text"]["content"] for item in items) == text
    assert all(
        len(item["text"]["content"].encode("utf-16-le")) <= 4_000 for item in items
    )


@pytest.mark.parametrize("use_async", [False, True])
def test_configured_notion_adapter_auto_publishes_new_web_run(remote, use_async):
    server, adapter = remote
    app = (
        web.build_async_web_app(database_url="", notion_client=adapter)
        if use_async
        else web.build_web_app(notion_client=adapter)
    )
    assert server.created == []
    with TestClient(app) as client:
        response = client.post(
            "/v1/candidate/screen",
            headers={"X-API-Key": "demo-key"},
            json={
                "thread_id": str(uuid.uuid4()),
                "application_file": "candidate_backend.json",
                "resume_file": "resume_backend.pdf",
            },
        )
        assert response.status_code == 200
        assert response.json()["dossier"]["notion_url"] == PAGE["url"]
    assert len(server.created) == 1


def test_optional_notion_configuration(monkeypatch):
    assert create_notion_client() is None
    monkeypatch.setenv("HR_SCREENER_NOTION_TOKEN", "synthetic-token")
    with pytest.raises(ValueError):
        create_notion_client()
    monkeypatch.setenv("HR_SCREENER_NOTION_DATABASE_ID", DATABASE)
    assert isinstance(create_notion_client(), HttpNotionClient)
    monkeypatch.setenv("HR_SCREENER_NOTION_DATA_SOURCE_ID", SOURCE)
    with pytest.raises(ValueError):
        create_notion_client()


@pytest.mark.parametrize("target", ["not-a-uuid", "../../pages", "https://example.com"])
def test_target_id_validation_happens_before_network(target):
    with pytest.raises(ValueError):
        HttpNotionClient("synthetic-token", database_id=target)
